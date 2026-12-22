"""Read-only independent checks for the native Composer development notes. No model calls."""
from collections import Counter, defaultdict
import json
from math import sqrt
from statistics import correlation, mean, median

import pyarrow.compute as pc
from scipy.stats import t

from ballagent import archive


def season(year):
    fields=['pitcher','p_throws','game_type','pitch_type','release_speed','game_date','game_pk','events']
    by_player=defaultdict(list); ff=defaultdict(list); pitches=Counter(); sl=Counter()
    curves=defaultdict(lambda:defaultdict(list))
    dates=defaultdict(lambda:[set(),Counter(),0])
    with archive.season_file(archive.archive_root(),year) as (f,_):
        for batch in f.iter_batches(columns=fields,use_threads=False):
            regular=batch.filter(pc.equal(batch.column('game_type'),'R'))
            if not len(regular):continue
            pitches.update(regular.column('pitcher').to_pylist())
            if year==2023:
                for day in regular.column('game_date').unique().drop_null().to_pylist():
                    if str(day)[:10]>'2023-04-15':continue
                    group=regular.filter(pc.equal(regular.column('game_date'),day))
                    games,events,_=dates[str(day)[:10]]
                    games.update(group.column('game_pk').drop_null().to_pylist())
                    events.update(group.column('events').drop_null().to_pylist())
                    dates[str(day)[:10]][2]+=len(group)
            if year>=2018:
                data=regular.filter(pc.equal(regular.column('pitch_type'),'CU'))
                for hand,pid,mph in zip(*(data.column(k).to_pylist() for k in ['p_throws','pitcher','release_speed'])):
                    if mph is not None:curves[hand][pid].append(mph)
            for kind,destination in [('SL',by_player),('FF',ff)]:
                if kind=='FF' and year not in (2016,2023):continue
                data=regular.filter(pc.equal(regular.column('pitch_type'),kind))
                for pid,speed in zip(data.column('pitcher').to_pylist(),data.column('release_speed').to_pylist()):
                    if kind=='SL':sl[pid]+=1
                    if speed is not None:destination[pid].append(speed)
                    elif kind=='FF':destination[pid].append(None)
    values=[v for xs in by_player.values() for v in xs]
    summary={'pitches':pitches.total(),'SL':sl.total(),'measured':len(values),'mph':mean(values),'usage':sl.total()/pitches.total()}
    speeds=[v for group in curves.values() for rows in group.values() for v in rows]
    cu={'pitches':len(speeds),'mph':mean(speeds)} if speeds else {}
    if year==2023:
        cu['hand']={}
        for hand,players in curves.items():
            values=[mean(v) for v in players.values()]; individual=[v for xs in players.values() for v in xs]
            cu['hand'][hand]={'pitchers':len(players),'pitches':len(individual),'pitch_weighted':mean(individual),
                              'pitcher_weighted':mean(values),'min':min(values),'max':max(values)}
        summary['first_regular_day']=min(dates)
        summary['checks']={}
        for day in sorted({min(dates),'2023-03-28','2023-04-14'}):
            games,events,n=dates[day]
            summary['checks'][day]={'games':len(games),'pitch_rows':n,'HR':events['home_run'],'K':{k:v for k,v in events.items() if 'strikeout' in k}}
        ids=[pid for pid,v in by_player.items() if len(v)>=200]
        speed=[mean(by_player[pid]) for pid in ids];usage=[sl[pid]/pitches[pid] for pid in ids]
        r=correlation(speed,usage); df=len(ids)-2
        def paired(idx):return {'player_id':ids[idx],'speed':speed[idx],'usage':usage[idx]}
        summary['pitcher_test']={'n':len(ids),'pearson':r,'p':float(2*t.sf(abs(r)*sqrt(df/(1-r*r)),df)),
                                 'speed_mean_median':[mean(speed),median(speed)],'usage_mean_median':[mean(usage),median(usage)],
                                 'min_speed':paired(speed.index(min(speed))),'max_usage':paired(usage.index(max(usage)))}
    qualified={pid:(mean(clean),len(rows)/pitches[pid]) for pid,rows in ff.items()
               if len(clean:=[x for x in rows if x is not None])>=300}
    return summary,qualified,cu


def checks():
    if not archive.archive_root():raise SystemExit('Set BASEBALL_ARCHIVE to the trusted absolute Parquet directory.')
    seasons={year:season(year) for year in range(2016,2024)}
    start,end=seasons[2016][1],seasons[2023][1]
    ids=start.keys() & end.keys()
    changes=[(end[pid][0]-start[pid][0],end[pid][1]-start[pid][1]) for pid in ids]
    return {'sliders':{k:v for k,(v,_,_) in seasons.items() if k>=2017},
            'curves':{k:v for k,(_,_,v) in seasons.items() if v},
            'four_seam_cohort':{'n':len(ids),'speed_change':mean(x for x,_ in changes),
                                'usage_change':mean(y for _,y in changes),'faster_less_used':sum(x>0>y for x,y in changes)}}


if __name__=='__main__':
    print(json.dumps(checks(),indent=2,allow_nan=False))
