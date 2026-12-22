"""Local-only, optional historical affiliation evidence. No cache fetch/refresh.
Take at most one predeclared regular-season day per archive year. Require the
same game/date/pitcher/label in BOTH the raw Savant cache and curated archive.
Top half = home club pitches; bottom = away club pitches. Not a roster tenure.
"""
from collections import defaultdict
import json
from pathlib import Path
import re
from urllib.parse import parse_qs,urlsplit
from .knowledge_data import rec,sha


def daily_records(cache,archive,manifest,rejected):
    import duckdb
    if cache.is_symlink() or not cache.is_dir() or archive is None:raise ValueError('daily inputs need trusted local cache and archive')
    wanted={str(y)+('-07-27' if y==2020 else '-04-15') for y in range(2015,2024)}; choices=defaultdict(list)
    for side in sorted(cache.glob('get_statcast_data_from_csv_url*.cache_record.json')):
        if side.is_symlink() or side.stat().st_size>12000:continue
        meta=json.loads(side.read_bytes());args=meta.get('args')
        if meta.get('func')!='get_statcast_data_from_csv_url' or not args:continue
        loc=urlsplit(args[0]);params=parse_qs(loc.query);days=params.get('game_date_gt',[])
        if loc.path!='/statcast_search/csv' or len(days)!=1 or days[0] not in wanted or days!=params.get('game_date_lt') or params.get('type')!=['details']:continue
        # Never open a path supplied by a cache sidecar.
        f=cache/(side.name.removesuffix('.cache_record.json')+'.parquet')
        if f.is_file() and not f.is_symlink() and f.stat().st_size<=32_000_000:choices[days[0]].append(f)
    db=duckdb.connect(':memory:');db.execute('SET threads=1');db.execute("SET memory_limit='192MB'")
    try:
        for day,files in sorted(choices.items()):
            year=int(day[:4]);part=archive/f'mlb_statcast_{year}.parquet';f=sorted(files)[-1]
            if not part.is_file():continue
            v=sha(f);pv=sha(part);manifest[day]={'file':f.name,'sha256':v,'partition':part.name,'partition_sha256':pv}
            db.read_parquet(str(f)).create_view('daily',replace=True);db.read_parquet(str(part)).create_view('archive',replace=True)
            rows=db.execute('''SELECT distinct d.game_pk,d.pitcher,d.player_name,CASE d.inning_topbot WHEN 'Top' THEN d.home_team WHEN 'Bot' THEN d.away_team END club
                FROM daily d SEMI JOIN (SELECT DISTINCT game_pk,pitcher,player_name FROM archive WHERE game_date::DATE=? AND game_type='R') a USING(game_pk,pitcher,player_name)
                WHERE d.game_date::DATE=? AND d.game_type='R' ORDER BY 1,2,3,4''',[day,day]).fetchall()
            clubs=defaultdict(set)
            for game,pid,name,club in rows:clubs[(game,pid,name)].add(club)
            for (game,pid,name),values in clubs.items():
                if len(values)!=1 or not pid or not name or ', ' not in name or not re.fullmatch(r'[A-Z]{2,3}',club:=next(iter(values)) or ''):rejected['invalid_game_club']+=1;continue
                full=' '.join(reversed(name.split(', ')))
                yield rec(f'club-observation:{game}:{pid}','membership',f'{full} — {club}, {day}',f'In game {game} on {day}, {full} (MLBAM {pid}) pitched for the club recorded as {club}. The fielding club follows from the half-inning and home/away codes. This establishes a game appearance, not a roster interval or current club.',[str(game),day,club,full],'daily',f'dataset:savant-daily/{day}#game_pk={game}&pitcher={pid}',v,[year],[(pid,full)],date=day,club=club,relation='pitched for club in game',game_pk=game,parents=[v,pv],derivation='same game/date/ID/name; Top=home defense, Bot=away defense')
    finally:db.close()
