"""Offline checks on a sealed edition. Aggregate output only. No model calls.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
Player crosswalk: Chadwick Baseball Bureau Persons Register (ODC-By 1.0).
"""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import duckdb

from ballagent import awareness, foundation, foundation_store, sql_tools
from ballagent.execution import Execution
from ballagent.foundation_catalog import DERIVED
from ballagent.product import Limits


def one(db, sql):
    cursor=db.execute(sql)
    return dict(zip((c[0] for c in cursor.description),cursor.fetchone(),strict=True))


def compare_cache(db,store,receipts):
    """Second parser, direct full-join against immutable pybaseball originals, not the build's casts."""
    from ballagent.foundation_catalog import NATIVE
    if any(r['format']!='parquet' for r in receipts):
        raise ValueError('cache comparison requires original Parquet inputs')
    keys=['game_pk','at_bat_number','pitch_number']
    diffs=' OR '.join(f'a."{k}" IS DISTINCT FROM b."{k}"' for k in NATIVE if k not in keys)
    n=0
    for i in range(0,len(receipts),14):
        chunk=receipts[i:i+14]
        files=[str(foundation_store.path_for(store,r)) for r in chunk]
        src=db.read_parquet(files,union_by_name=True)
        if set(src.columns)!=set(NATIVE):raise ValueError('unexpected cache layout for exact comparison')
        src.create_view('original',replace=True)
        total,bad=db.execute(f'''SELECT count(*),countif(a.game_pk IS NULL OR b.game_pk IS NULL OR {diffs})
            FROM original a FULL JOIN (SELECT * FROM pitches WHERE game_date BETWEEN ? AND ?) b
            USING({','.join(keys)})''',[chunk[0]['day'],chunk[-1]['day']]).fetchone()
        if bad or total!=sum(r['rows'] for r in chunk): raise ValueError('cache / edition mismatch')
        n+=total
    return n


def check(db, root, year, logs):
    for k in ['pitches',*DERIVED]+(['logs'] if logs else []):
        db.read_parquet(str(root/foundation.filename(k,year))).create_view(k,replace=True)
    result=one(db,'''SELECT count(*) AS decisions,count(DISTINCT game_pk) AS games,
        count(*)-count(DISTINCT (game_pk,at_bat_number,pitch_number)) AS repeated_keys,
        count(*)-count(game_pk+at_bat_number+pitch_number) AS missing_keys,
        countif(plate_x IS NULL OR plate_z IS NULL) AS unlocated,
        countif(automatic) AS automatic,countif(NOT sequence_ok) AS not_contiguous,
        countif(bat_score<>if(inning_topbot='Top',away_score,home_score)) AS inconsistent_score,
        countif(outs_when_up NOT BETWEEN 0 AND 2 OR balls NOT BETWEEN 0 AND 3 OR strikes NOT BETWEEN 0 AND 2) AS count_tails,
        min(release_speed) AS min_speed,max(release_speed) AS max_speed,
        min(plate_z) AS min_z,max(plate_z) AS max_z,min(pfx_x) AS min_x_break,max(pfx_x) AS max_x_break
        FROM pitches''')
    # Check the window calculation against an explicit predecessor join. Check
    # that the terminal label sits at the end, not just somewhere in the group.
    failures=one(db,'''SELECT countif(p.previous_pitch_type IS DISTINCT FROM b.pitch_type OR
            p.previous_description IS DISTINCT FROM b.description OR p.previous_pitcher IS DISTINCT FROM b.pitcher) AS wrong_previous,
        countif(p.events IS NOT NULL AND p.pitch_number<>a.pitch_rows) AS early_event,
        countif(p.pitch_number=a.pitch_rows AND (p.events IS DISTINCT FROM a.events
                 OR p.batter<>a.batter OR p.pitcher<>a.pitcher)) AS wrong_end,
        countif(a.game_pk IS NULL) AS missing_pa
        FROM pitches p LEFT JOIN pitches b ON p.game_pk=b.game_pk AND p.at_bat_number=b.at_bat_number
          AND p.pitch_number=b.pitch_number+1
        LEFT JOIN plate_appearances a ON p.game_pk=a.game_pk AND p.at_bat_number=a.at_bat_number WHERE p.sequence_ok''')
    if any(failures.values()): raise ValueError((year,failures))
    result.update(one(db,'''SELECT count(*) AS pa_keys,countif(completed) AS completed,
        countif(pitcher_count>1) AS change_pitcher,countif(batter_count>1) AS change_batter,
        countif(event_rows=0) AS no_event FROM plate_appearances'''))
    result.update(one(db,'''SELECT sum(missing_pa_numbers) AS unused_pa_numbers,
        countif(missing_pa_numbers>0) AS games_with_gaps FROM games'''))
    result.update(one(db,'''SELECT count(*) AS role_appearances,countif(completed_pa=0) AS no_completed,
        countif(role='pitcher') AS observed_arms,countif(role='pitcher' AND observed_order=1) AS observed_first
        FROM appearances'''))
    result.update(one(db,'''SELECT count(*) AS multi_club FROM (
        SELECT player_id,role FROM player_seasons WHERE game_type='R' GROUP BY 1,2 HAVING count(DISTINCT team)>1)'''))
    result.update(one(db,'''SELECT count(*) AS dual_role_games FROM (
        SELECT game_pk,player_id FROM appearances GROUP BY 1,2 HAVING count(DISTINCT role)>1)'''))
    for relation in ('appears','players'):
        src='appearances' if relation=='appears' else 'player_seasons'
        diff=one(db,f'''WITH calc AS (SELECT game_type,team,role,sum(pitch_rows) AS pitches,sum(completed_pa) AS endings,
               sum(hits) AS h,sum(strikeouts) AS k,sum(walks) AS bb,sum(at_bats) AS ab,count(DISTINCT player_id) AS n
               FROM {src} GROUP BY 1,2,3)
            SELECT count(*) AS bad_totals FROM calc FULL JOIN team_seasons t USING(game_type,team,role)
            WHERE (pitches,endings,h,k,bb,ab,n) IS DISTINCT FROM
                  (t.pitch_rows,t.completed_pa,t.hits,t.strikeouts,t.walks,t.at_bats,t.participants)''')
        if diff['bad_totals']: raise ValueError((year,src,diff))
    if not logs: return result
    result.update(one(db,'''WITH sides AS (SELECT gid,team,game_type,game_pk,game_date,is_home,runs,against,
          sum(pa) AS pa,sum(ab) AS ab,sum(hits) AS hits,sum(batting_strikeouts) AS k,sum(batters_faced) AS bf
          FROM logs GROUP BY ALL), outcomes AS (
          SELECT game_pk,batting_team AS team,countif(completed) AS trips,sum(at_bats) AS at_bats,
                 sum(hits) AS observed_hits,sum(strikeouts) AS observed_k FROM plate_appearances GROUP BY 1,2)
        SELECT count(DISTINCT gid) AS log_games,count(DISTINCT s.game_pk) AS linked,
            count(DISTINCT s.game_date) FILTER (WHERE s.game_type='R' AND s.game_pk IS NULL) AS unlinked_regular_dates,
            countif(s.game_pk IS NOT NULL AND (g.game_pk IS NULL OR s.game_date<>g.game_date OR s.game_type<>g.game_type
                OR s.team<>if(is_home,g.home_team,g.away_team))) AS bad_side,
            countif(s.game_pk IS NOT NULL AND runs<>if(is_home,g.last_home_score,g.last_away_score)) AS score_differences,
            sum(s.pa) FILTER (WHERE trips IS NOT NULL) AS linked_log_pa,sum(trips) AS linked_observed_pa,
            sum(s.pa-trips) AS delta_pa,sum(ab-at_bats) AS delta_ab,sum(hits-observed_hits) AS delta_hits,
            sum(k-observed_k) AS delta_k,countif(s.pa<>trips) AS sides_unlike_pa
        FROM sides s LEFT JOIN games g USING(game_pk) LEFT JOIN outcomes o ON s.game_pk=o.game_pk AND s.team=o.team'''))
    result.update(one(db,'''WITH arms AS (SELECT * FROM logs WHERE pitcher_order IS NOT NULL AND game_pk IS NOT NULL),
        visits AS (SELECT * FROM appearances WHERE role='pitcher' AND game_type<>'S')
        SELECT count(*) FILTER (WHERE pitcher_order IS NOT NULL) AS credited_arms,
          countif(pitcher_order IS NULL) AS not_in_logs,countif(observed_order IS NULL) AS not_in_pitches,
          countif(pitcher_order<>observed_order) AS order_discrepancies,
          countif(is_starter AND observed_order IS DISTINCT FROM 1) AS starter_discrepancies,
          countif(strikeouts<>observed_k) AS k_discrepancies,countif(batters_faced<>completed_pa) AS bf_discrepancies
        FROM arms FULL JOIN (SELECT game_pk,team,player_id,observed_order,completed_pa,strikeouts AS observed_k FROM visits)
          USING(game_pk,team,player_id)'''))
    return result


def benchmark(root,years):
    """Fresh guarded DuckDB session per query, including checked descriptor opens."""
    work=Execution(Limits().run(),root,'',{},False)
    work.run.source_catalog={'archive':awareness.archive_inventory(root)}
    for name,scope,sql in [
        ('year_pitch',[years[-1]],"SELECT pitch_type,count(*),count(pfx_x),avg(pfx_x) FROM pitches WHERE game_type='R' GROUP BY 1"),
        ('year_pa',[years[-1]],"SELECT events,count(*) FROM plate_appearances WHERE game_type='R' AND completed GROUP BY 1"),
        ('year_appearance',[years[-1]],"SELECT observed_order,count(*),avg(pitch_rows) FROM appearances WHERE role='pitcher' AND game_type='R' GROUP BY 1"),
        ('year_join',[years[-1]],"SELECT a.entry_inning,count(*) FROM pitches p JOIN appearances a ON a.game_pk=p.game_pk AND a.player_id=p.pitcher AND a.team=p.pitching_team AND a.role='pitcher' WHERE p.game_type='R' GROUP BY 1"),
        ('year_sequence',[years[-1]],"SELECT previous_description,count(*),count(pitch_type) FROM pitches WHERE sequence_ok AND pitch_number=2 AND game_type='R' AND previous_pitcher=pitcher GROUP BY 1"),
        ('year_base_out',[years[-1]],"SELECT first_outs_when_up,count(*),sum(hits),sum(at_bats) FROM plate_appearances WHERE completed AND sequence_ok AND game_type='R' AND (first_on_2b IS NOT NULL OR first_on_3b IS NOT NULL) GROUP BY 1"),
        ('three_contact',years[-3:],"SELECT year(game_date),bb_type,count(*),count(launch_speed),avg(launch_speed),count(bat_speed),avg(bat_speed) FROM pitches WHERE game_type='R' AND description='hit_into_play' GROUP BY 1,2"),
        ('panel_player',years,"SELECT season,role,sum(pitch_rows) FROM player_seasons WHERE game_type='R' GROUP BY 1,2"),
        ('panel_pitch',years,"SELECT year(game_date),count(pfx_z),avg(pfx_z) FROM pitches WHERE game_type='R' GROUP BY 1")]:
        elapsed=[]
        for _ in range(4):
            start=perf_counter()
            out,_,_=sql_tools.execute('parquet',sql,scope,{},work)
            elapsed.append(round(1000*(perf_counter()-start),2))
            if out['local_only'] or not out['rows']: raise ValueError('unusable benchmark result')
        print(json.dumps(dict(query=name,first_ms=elapsed[0],warm_median_ms=median(elapsed[1:]))),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--benchmark',action='store_true')
    parser.add_argument('--compare-cache',type=Path,help='check every selected native value against a pybaseball raw store')
    args=parser.parse_args();root=args.root.absolute()
    foundation.verify(root,args.compare_cache)
    plan=json.loads((root/'selection.json').read_bytes());years=sorted(map(int,plan['selection']))
    with duckdb.connect(config={'threads':3,'memory_limit':'2GB','max_temp_directory_size':'0B'}) as db:
        for y in years:
            result=check(db,root,y,plan['logs'])
            if args.compare_cache:
                result['matched_cache_rows']=compare_cache(db,args.compare_cache,plan['selection'][str(y)])
                if result['matched_cache_rows']!=result['decisions']:raise ValueError('different row totals')
            print(json.dumps(dict(year=y,**result)),flush=True)
    if args.benchmark: benchmark(root,years[-12:])


if __name__=='__main__': main()
