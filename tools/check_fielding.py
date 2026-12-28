"""Independent full-column comparison against private CSVs and the previous seal."""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import duckdb
import pyarrow.csv as csv

from ballagent import foundation


def check(base,edition,archives):
    original=foundation.verify(base,archives=archives)
    seal=foundation.verify(edition,archives=archives)
    plan=json.loads((edition/'selection.json').read_bytes())
    if original!=plan['defense']['base']:raise ValueError('wrong base')
    with duckdb.connect(config={'threads':2,'memory_limit':'512MB','max_temp_directory_size':'0B'}) as db:
        for year in plan['selection']:
            before,after=(json.loads((root/f'{year}.json').read_bytes()) for root in (base,edition))
            if not before['files'].items()<=after['files'].items():raise ValueError('base changed')
            with ZipFile(archives/f'{year}csvs.zip') as z:
                for member in ('fielding','teamstats'):
                    with z.open(year+member+'.csv') as src:
                        db.register(member,csv.read_csv(src))
            for name in ('logs','fielding'):
                db.read_parquet(str(edition/f'{name}_{year}.parquet')).create_view('served_'+name,replace=True)
            db.execute("""
            CREATE OR REPLACE TEMP VIEW expected AS
            SELECT f.gid, f.team AS retro_team, f.id AS retro_id,
                l.team, l.player_id, l.game_pk, strptime(f.date::VARCHAR,'%Y%m%d')::DATE AS game_date,
                l.game_type,
                ['P','C','1B','2B','3B','SS','LF','CF','RF'][f.d_pos] AS position,
                f.d_pos AS position_number, f.d_seq AS position_order,
                f.id=[start_f1,start_f2,start_f3,start_f4,start_f5,start_f6,start_f7,start_f8,start_f9][f.d_pos] AS started,
                f.d_gs=1 AS reported_start, f.d_ifouts AS fielding_outs, f.d_po AS putouts,
                f.d_a AS assists, f.d_e AS errors, f.d_dp AS double_plays, f.d_tp AS triple_plays,
                f.d_pb AS passed_balls, f.d_wp AS wild_pitches, f.d_sb AS stolen_bases_allowed,
                f.d_cs AS caught_stealing
            FROM fielding f LEFT JOIN teamstats t
              ON t.gid=f.gid AND t.team=f.team AND t.stattype='value'
            LEFT JOIN served_logs l ON l.gid=f.gid AND l.retro_team=f.team AND l.retro_id=f.id
            WHERE f.gametype!='allstar' AND f.stattype='value'
            """)
            for left,right in [('expected','served_fielding'),('served_fielding','expected')]:
                if db.sql(f'SELECT * FROM {left} EXCEPT ALL SELECT * FROM {right}').fetchone():
                    raise ValueError(f'{year} source differences')
            if db.sql("""
                SELECT gid,team FROM served_fielding GROUP BY gid,team,position
                HAVING count_if(started)!=1 OR count(DISTINCT retro_id)!=count(*) OR
                sum(fielding_outs)!=(SELECT sum(outs) FROM served_logs l
                    WHERE l.gid=served_fielding.gid AND l.team=served_fielding.team)
                """).fetchone():raise ValueError('starter, player or workload mismatch')
            # Compare totals with an independently keyed side table. DP and TP count
            # player participations in fielding, so they cannot be balanced this way.
            differences=db.sql("""
                SELECT count(*) FROM (
                    SELECT gid,retro_team AS team,sum(putouts) po,sum(assists) a,sum(errors) e,
                        sum(passed_balls) pb,sum(wild_pitches) wp,sum(stolen_bases_allowed) sb,sum(caught_stealing) cs
                    FROM served_fielding GROUP BY gid,retro_team
                ) f JOIN teamstats t USING(gid,team)
                WHERE stattype='value' AND (po,a,e,pb,wp,sb,cs) IS DISTINCT FROM
                    (d_po,d_a,d_e,d_pb,d_wp,d_sb,d_cs)
                """).fetchone()[0]
            row=db.sql("""
                SELECT count(*),count(distinct gid),count(distinct game_pk),count(player_id),
                    count_if(started),count_if(started!=reported_start),sum(fielding_outs),
                    count_if(fielding_outs=0),min(game_date),max(game_date)
                FROM served_fielding
                """).fetchone()
            print(year,*row,'side credit differences',differences,flush=True)
            if differences:raise ValueError(f'{year} team credit differences')
    print('verified',seal)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('base','edition','archives'):parser.add_argument(key,type=Path)
    check(**vars(parser.parse_args()))
