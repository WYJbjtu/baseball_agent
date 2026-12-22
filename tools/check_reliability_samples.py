"""Independent local reference reductions for the reliability development report.

Read-only: no generated SQL, product model, search, conversation or ledger.
Optional --population compares a locally captured page-assembled result (never uploaded).
"""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import correlation, mean

import pyarrow.compute as pc
from scipy.stats import rankdata, t

from ballagent import archive, pg
from ballagent.runtime import Run


def contact(total, n, speed_sum, hard):
    return dict(total=total, measured=n, mean_mph=float(speed_sum)/n, ge95=hard, percent=100*hard/n)


def archive_checks(player_id):
    unique_games=set(); speeds=[]; contact_speeds=[]; total=0
    with archive.season_file(archive.archive_root(),2022) as (f,_):
        fields=['game_date','game_type','game_pk','release_speed','batter','launch_speed']
        for batch in f.iter_batches(columns=fields,use_threads=False):
            regular=batch.filter(pc.equal(batch.column('game_type'),'R'))
            day=regular.filter(pc.equal(pc.strftime(regular.column('game_date'),format='%m-%d'),'04-15'))
            unique_games.update(day.column('game_pk').drop_null().to_pylist())
            speeds.extend(day.column('release_speed').drop_null().to_pylist())
            b=regular.filter(pc.equal(regular.column('batter'),player_id))
            total+=len(b);contact_speeds.extend(b.column('launch_speed').drop_null().to_pylist())
    return ({'games':len(unique_games),'measured':len(speeds),'mph':mean(speeds)},
            contact(total,len(contact_speeds),math.fsum(contact_speeds),sum(v>=95 for v in contact_speeds)))


def sinkers(cur):
    counts=defaultdict(int);speeds=defaultdict(list)
    with archive.season_file(archive.archive_root(),2021) as (f,_):
        for batch in f.iter_batches(columns=['game_type','pitch_type','pitcher','release_speed'],use_threads=False):
            b=batch.filter(pc.and_(pc.equal(batch.column('game_type'),'R'),pc.equal(batch.column('pitch_type'),'SI')))
            for pid,x in zip(b.column('pitcher').to_pylist(),b.column('release_speed').to_pylist()):
                counts[pid]+=1
                if x is not None:speeds[pid].append(x)
    ids=sorted(counts,key=lambda pid:(-counts[pid],pid))[:4]
    cur.execute("""SELECT pitcher_id, count(*), count(release_speed), sum(release_speed::numeric) FROM ONLY public.statcast_pitches
        WHERE game_date BETWEEN '2024-01-01' AND '2024-12-31' AND game_type='R' AND pitch_type='SI'
        AND pitcher_id=ANY(%s) GROUP BY pitcher_id""",(ids,))
    recent={pid:(n,m,float(s/m) if m else None) for pid,n,m,s in cur}
    result=[]
    for pid in ids:
        old=mean(speeds[pid]);n,m,new=recent.get(pid,(0,0,None))
        result.append(dict(id=pid,archive=[counts[pid],len(speeds[pid]),old],recent=[n,m,new],delta=new-old if m else None))
    return result


def terminal_events(cur):
    from collections import Counter
    cold=Counter()
    with archive.season_file(archive.archive_root(),2023) as (f,_):
        for batch in f.iter_batches(columns=['game_type','batter','events'],use_threads=False):
            keep=pc.and_(pc.equal(batch.column('game_type'),'R'),pc.equal(batch.column('batter'),660271))
            cold.update(batch.filter(keep).column('events').drop_null().to_pylist())
    cur.execute("""SELECT events,count(*) FROM ONLY public.statcast_pitches WHERE game_type='R' AND batter_id=660271
        AND game_date BETWEEN '2025-01-01' AND '2025-12-31' AND events IS NOT NULL GROUP BY events""")
    return {'2023':cold,'2025':dict(cur.fetchall())}


def population(cur,path):
    cur.execute("""SELECT pitcher_id, count(*), sum(release_speed::numeric), sum(release_spin_rate::numeric)
        FROM ONLY public.statcast_pitches WHERE game_type='R' AND pitch_type='FF'
        AND game_date BETWEEN '2025-01-01' AND '2025-12-31'
        AND release_speed IS NOT NULL AND release_spin_rate IS NOT NULL GROUP BY pitcher_id""")
    obs={pid:(n,float(mph/n),float(rpm/n)) for pid,n,mph,rpm in cur if n>=250}
    if path:
        table=json.loads(path.read_text())['artifacts']['t0']
        assert len(table['rows'])==len(obs)==table['total_rows']
        seen=set()
        for row in table['rows']:
            data=dict(zip(table['columns'],row,strict=True));pid=data['pitcher'];seen.add(pid)
            n,x,y=obs[pid]
            assert n==data['n_paired'] and math.isclose(x,data['mean_speed'],abs_tol=1e-9,rel_tol=0) and math.isclose(y,data['mean_spin'],abs_tol=1e-9,rel_tol=0)
        assert seen==set(obs)
    samples,x,y=zip(*obs.values());df=len(x)-2
    def test(a,b):
        r=correlation(a,b)
        return dict(coefficient=r,two_sided_p=float(2*t.sf(abs(r)*math.sqrt(df/(1-r*r)),df)))
    def extreme(op):
        pid=op(obs,key=lambda k:obs[k][1]);return [pid,*obs[pid]]
    return dict(eligible=len(x),sample_range=[min(samples),max(samples)],slowest=extreme(min),fastest=extreme(max),
                pearson=test(x,y),spearman=test(rankdata(x),rankdata(y)),compared_all_rows=bool(path))


def cohort(cur):
    cur.execute("""SELECT pitcher_id, pitch_type, count(*), count(release_speed), sum(release_speed::numeric)
        FROM ONLY public.statcast_pitches WHERE game_type='R' AND game_date BETWEEN '2024-01-01' AND '2024-12-31'
        GROUP BY pitcher_id, pitch_type""")
    profiles=defaultdict(dict)
    for pid,kind,n,m,s in cur:profiles[pid][kind]=(n,m,s)
    order=sorted((pid for pid in profiles if 'CH' in profiles[pid]),key=lambda pid:(-profiles[pid]['CH'][0],pid))[:5]
    cur.execute('SELECT player_id,player_name FROM ONLY public.player_dictionary WHERE player_id=ANY(%s)',(order,))
    names=dict(cur.fetchall())
    cur.execute("""SELECT pitcher_id,count(*),count(release_spin_rate),sum(release_spin_rate::numeric)
        FROM ONLY public.statcast_pitches WHERE game_type='R' AND game_date BETWEEN '2025-01-01' AND '2025-12-31'
        AND pitch_type='CH' AND pitcher_id=ANY(%s) GROUP BY pitcher_id""",(order,))
    spin={pid:(n,m,float(s/m)) for pid,n,m,s in cur}
    rows=[]
    for pid in order:
        p=profiles[pid];den=sum(n for n,_,_ in p.values());top=sorted(p,key=lambda k:-p[k][0])[:3]
        rows.append(dict(id=pid,name=names[pid],ch=p['CH'][0],pitches=den,
                         profile=[(k,p[k][0],100*p[k][0]/den,p[k][1],float(p[k][2]/p[k][1])) for k in top],
                         next_year_ch_total_measured_rpm=spin[pid]))
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--population',type=Path)
    path=parser.parse_args().population
    with pg.reader(Run()) as cur:
        cur.execute('SELECT player_id FROM ONLY public.player_dictionary WHERE player_name=%s',('Suzuki, Seiya',))
        [(pid,)]=cur.fetchall()
        day,cold=archive_checks(pid)
        cur.execute("""SELECT extract(year from game_date)::int, p_throws, count(*), count(launch_speed),
            sum(launch_speed::numeric),count(*) FILTER(WHERE launch_speed>=95)
            FROM ONLY public.statcast_pitches WHERE game_type='R' AND game_date BETWEEN '2024-01-01' AND '2025-12-31'
            AND batter_id=%s GROUP BY 1,2""",(pid,))
        groups={(year,side):cells for year,side,*cells in cur}
        def pooled(y):return contact(*(sum(col) for col in zip(*(v for (year,_),v in groups.items() if year==y))))
        hot=pooled(2024)
        print(json.dumps(dict(day=day,batter_id=pid,archive=cold,recent=hot,difference=hot['mean_mph']-cold['mean_mph'],
                              following_season={k:contact(*v) for (year,k),v in groups.items() if year==2025}|{'overall':pooled(2025)},
                              population=population(cur,path),cohort=cohort(cur),sinkers=sinkers(cur),
                              observed_terminal_labels=terminal_events(cur)),indent=2,ensure_ascii=False))


if __name__=='__main__':main()
