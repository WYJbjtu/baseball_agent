"""Offline reconciliation of annual materialized facts with the original Daily Logs.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import duckdb
import pyarrow.csv as csv


def _sums(expressions):
    """A missing operand makes the whole total unknown, even with other measured rows."""
    return ','.join(f'if(bool_or(({x}) IS NULL),NULL,sum({x}))' for x in expressions.split())


# Independent of the production SQL and column catalog. Use the detailed bridge
# for MLBAM, MLB game IDs and normalized clubs. Check native keys on both sides.
TABLES = ('player_identities', 'player_seasons', 'logs', 'fielding', 'game_summaries', 'game_starting_lineups', 'club_seasons',
          'player_season_profiles', 'player_batting_seasons', 'player_pitching_seasons',
          'player_fielding_seasons')
PERSON = 'season,game_type,team,retro_team,player_id,retro_id'
BAT = '''pa,ab,hits,singles,doubles,triples,home_runs,runs,rbi,walks,intentional_walks,
         hbp,sf,sh,steals,caught_stealing,total_bases'''
RAW_BAT = _sums('''b_pa b_ab b_h b_h-b_hr-b_t-b_d b_d b_t b_hr b_r b_rbi b_w b_iw
                   b_hbp b_sf b_sh b_sb b_cs b_h+b_d+2*b_t+3*b_hr''')
ARM = 'outs,batters_faced,hits_allowed,home_runs_allowed,walks_allowed,runs_allowed,earned_runs'
RAW_ARM = _sums('p_ipouts p_bfp p_h p_hr p_w p_r p_er')
BATTING_RATES = dict(avg='hits/nullif(ab,0)', slg='total_bases/nullif(ab,0)',
                     obp='(hits+walks+hbp)/nullif(ab+walks+hbp+sf,0)', ops='obp+slg')
PITCHING_RATES = dict(innings='outs/3', era='earned_runs*27/nullif(outs,0)',
                      whip='(walks_allowed+hits_allowed)*3/nullif(outs,0)',
                      bb_per_9='walks_allowed*27/nullif(outs,0)',
                      hr_per_9='home_runs_allowed*27/nullif(outs,0)')


def _load(db, root, year, archive):
    for table in TABLES:
        db.read_parquet(str(root / f'{table}_{year}.parquet')).create_view(table)
    with ZipFile(archive) as z:
        if (len(z.infolist()) > 20 or len(z.infolist()) != len(set(z.namelist()))
                or sum(f.file_size for f in z.infolist()) > 512 * 1024**2):
            raise ValueError('invalid archive')
        for name in ('allplayers', 'batting', 'pitching', 'fielding', 'gameinfo', 'teamstats'):
            with z.open(f'{year}{name}.csv') as source:
                data = csv.read_csv(source, convert_options=csv.ConvertOptions(null_values=[''], strings_can_be_null=True))
            db.register('source_csv', data)
            where = "gametype <> 'allstar'"
            if name == 'allplayers':
                where = "TRUE"
            elif name != 'gameinfo':
                where += " AND stattype = 'value'"
            db.execute(f'CREATE TEMP TABLE raw_{name} AS SELECT * FROM source_csv WHERE {where}')
    db.execute('''
        CREATE TEMP VIEW participants AS
        SELECT year(game_date) AS season,* FROM logs;
        CREATE TEMP VIEW sides AS
        SELECT DISTINCT season,gid,game_type,team,retro_team,game_pk,game_date,is_home,runs,against
        FROM participants;
        CREATE TEMP VIEW teams AS
        SELECT s.season,s.team AS normalized,s.game_type,t.*
        FROM raw_teamstats t JOIN sides s ON t.gid=s.gid AND t.team=s.retro_team
    ''')


def _reject(db, label, sql):
    if db.sql(sql).fetchone() is not None:
        raise ValueError(f'mart discrepancy in {label}')


def _compare(db, table, columns, independent):
    # EXCEPT ALL in both directions also detects duplicate and missing rows.
    _reject(db, table, f'''
        WITH actual AS (SELECT {columns} FROM {table}), expected AS ({independent})
        (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
        UNION ALL (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual)
        LIMIT 1
    ''')


def _rates(db, table, formulas):
    tests = [f'({field} IS NULL) != (({expr}) IS NULL) OR '
             f'NOT isfinite({field}) OR abs({field}-({expr}))>1e-10'
             for field, expr in formulas.items()]
    _reject(db, f'{table} rates', f"SELECT 1 FROM {table} WHERE " + ' OR '.join(tests))


def _participants(db, year):
    _reject(db, 'competition and game links', f'''
        SELECT 1 FROM sides s FULL JOIN raw_gameinfo i USING(gid)
        WHERE (s.season,s.game_date,s.game_type) IS DISTINCT FROM
            ({year},strptime(i.date::VARCHAR,'%Y%m%d')::DATE,
             CASE i.gametype WHEN 'regular' THEN 'R' WHEN 'playoff' THEN 'R'
                 WHEN 'wildcard' THEN 'F' WHEN 'divisionseries' THEN 'D'
                 WHEN 'lcs' THEN 'L' WHEN 'worldseries' THEN 'W' END)
    ''')
    _reject(db, 'walks or PA conservation', '''
        SELECT 1 FROM raw_batting
        WHERE b_iw>b_w OR b_pa<>b_ab+b_w+b_hbp+b_sf+b_sh+b_xi
    ''')
    _compare(db, 'logs', '''
        gid,retro_team,retro_id,pa,ab,hits,home_runs,rbi,batting_strikeouts,
        lineup_slot,lineup_order,is_dh,pitcher_order,outs,batters_faced,strikeouts,earned_runs
    ''', '''
        SELECT gid,team,id,b_pa,b_ab,b_h,b_hr,b_rbi,b_k,b_lp,b_seq,dh IS NOT NULL,
            p_seq,p_ipouts,p_bfp,p_k,p_er
        FROM raw_batting FULL JOIN raw_pitching USING(gid,team,id)
    ''')
    _compare(db, 'fielding', '''
        gid,retro_team,retro_id,position_number,position_order,started,reported_start,
        fielding_outs,putouts,assists,errors,double_plays,triple_plays,passed_balls,
        wild_pitches,stolen_bases_allowed,caught_stealing
    ''', '''
        SELECT gid,team,id,d_pos,d_seq,
            id=[start_f1,start_f2,start_f3,start_f4,start_f5,start_f6,start_f7,start_f8,start_f9][d_pos],
            d_gs=1,d_ifouts,f.d_po,f.d_a,f.d_e,f.d_dp,f.d_tp,f.d_pb,f.d_wp,f.d_sb,f.d_cs
        FROM raw_fielding f LEFT JOIN raw_teamstats USING(gid,team)
    ''')
    _reject(db, 'fielding participant bridge', '''
        SELECT 1 FROM fielding f LEFT JOIN logs l USING(gid,retro_team,retro_id)
        WHERE (f.game_date,f.game_type,f.game_pk,f.team,f.player_id) IS DISTINCT FROM
              (l.game_date,l.game_type,l.game_pk,l.team,l.player_id)
    ''')


def _credits(db):
    _compare(db, 'player_batting_seasons', f'{PERSON},games,lineup_games,strikeouts,{BAT}', f'''
        SELECT p.season,p.game_type,p.team,p.retro_team,p.player_id,p.retro_id,
               count(distinct b.gid),count(b_lp),{_sums('b_k')},{RAW_BAT}
        FROM raw_batting b JOIN participants p ON (b.gid,b.team,b.id)=(p.gid,p.retro_team,p.retro_id)
        GROUP BY ALL
    ''')
    _compare(db, 'player_pitching_seasons', f'{PERSON},games,starts,relief,wins,losses,saves,strikeouts,{ARM}', f'''
        SELECT p.season,p.game_type,p.team,p.retro_team,p.player_id,p.retro_id,
               count(distinct r.gid),count_if(p_seq=1),count_if(p_seq>1),
               count(*) FILTER(wp=1),count(*) FILTER(lp=1),count(*) FILTER(save=1),{_sums('p_k')},{RAW_ARM}
        FROM raw_pitching r JOIN participants p ON (r.gid,r.team,r.id)=(p.gid,p.retro_team,p.retro_id)
        GROUP BY ALL
    ''')
    # Team earned runs and double/triple plays have distinct scoring rules.
    # Compare with club credits instead of adding individual player credits.
    _compare(db, 'club_seasons', f'''
        season,game_type,team,retro_team,games,wins,losses,ties,strikeouts,{BAT},pitching_strikeouts,
        {ARM},putouts,assists,errors,double_plays,triple_plays
    ''', f'''
        SELECT season,game_type,normalized,team,count(distinct gid),{_sums('win loss tie b_k')},
               {RAW_BAT},{_sums('p_k')},{RAW_ARM},{_sums('d_po d_a d_e d_dp d_tp')}
        FROM teams GROUP BY ALL
    ''')
    for table in ('player_batting_seasons', 'club_seasons'):
        _rates(db, table, BATTING_RATES)
    for table, strikeouts in (('player_pitching_seasons', 'strikeouts'), ('club_seasons', 'pitching_strikeouts')):
        _rates(db, table, dict(PITCHING_RATES, k_per_9=f'{strikeouts}*27/nullif(outs,0)'))
    _compare(db, 'player_fielding_seasons', f'''
        {PERSON},position,games,starts,reported_starts,fielding_outs,putouts,assists,errors,
        double_plays,triple_plays,passed_balls,wild_pitches,stolen_bases_allowed,caught_stealing
    ''', f'''
        SELECT year(game_date),game_type,team,retro_team,player_id,retro_id,
            ['P','C','1B','2B','3B','SS','LF','CF','RF'][position_number],
            count(distinct gid),count_if(started),
            {_sums('reported_start fielding_outs putouts assists errors double_plays triple_plays')},
            {_sums('passed_balls wild_pitches stolen_bases_allowed caught_stealing')}
        FROM fielding GROUP BY ALL
    ''')
    db.execute('''
        CREATE TEMP VIEW with_totals AS
        SELECT *,sum(fielding_outs) OVER participant AS all_outs,sum(starts) OVER participant AS all_starts
        FROM player_fielding_seasons WINDOW participant AS (PARTITION BY season,game_type,retro_team,retro_id)
    ''')
    _rates(db, 'with_totals', dict(innings='fielding_outs/3', outs_share='fielding_outs/nullif(all_outs,0)',
                                   starts_share='starts/nullif(all_starts,0)'))


def _identities(db, year):
    _compare(db, 'player_identities', 'season,identity_key,player_id', f'''
        SELECT {year}, CASE WHEN player_id IS NULL THEN 'r:'||retro_id ELSE 'm:'||player_id END, player_id
        FROM logs UNION SELECT season,'m:'||player_id,player_id FROM player_seasons
    ''')
    _reject(db, 'participant identity', '''
        SELECT 1 FROM logs LEFT JOIN player_identities i USING(retro_id)
        WHERE logs.player_id IS DISTINCT FROM i.player_id OR i.identity_key IS NULL
    ''')
    _reject(db, 'duplicate native identity', '''
        SELECT retro_id FROM player_identities WHERE retro_id IS NOT NULL
        GROUP BY retro_id HAVING count(*)<>1
    ''')
    _reject(db, 'handedness', '''
        WITH native AS (
            SELECT id,
                CASE WHEN count(bat)=count(*) AND min(bat)=max(bat) AND min(bat) IN ('R','L','B')
                     THEN min(bat) END AS bats,
                CASE WHEN count(throw)=count(*) AND min(throw)=max(throw) AND min(throw) IN ('R','L','B')
                     THEN min(throw) END AS throws
            FROM raw_allplayers GROUP BY id
        )
        SELECT 1 FROM player_identities i LEFT JOIN native n ON n.id=i.retro_id
        WHERE (i.bats,i.throws) IS DISTINCT FROM (n.bats,n.throws)
    ''')


def _games(db):
    _compare(db, 'game_summaries', '''
        season,gid,game_date,game_type,game_pk,game_number,park_code,home_team,away_team,
        home_runs,away_runs,home_starter_retro_id,away_starter_retro_id,home_starter_id,away_starter_id,
        used_dh,suspend_date,box_available,pbp_available
    ''', '''
        SELECT g.season,g.gid,h.game_date,h.game_type,h.game_pk,g.number,g.site,h.team,a.team,
            CASE WHEN g.htbf THEN g.vruns ELSE g.hruns END,CASE WHEN g.htbf THEN g.hruns ELSE g.vruns END,
            hp.id,ap.id,h.player_id,a.player_id,g.usedh,strptime(g.suspend::VARCHAR,'%Y%m%d')::DATE,
            g.box='y',g.pbp='y'
        FROM raw_gameinfo g
        LEFT JOIN raw_pitching hp ON hp.gid=g.gid AND hp.p_seq=1
            AND hp.team=CASE WHEN g.htbf THEN g.visteam ELSE g.hometeam END
        LEFT JOIN raw_pitching ap ON ap.gid=g.gid AND ap.p_seq=1
            AND ap.team=CASE WHEN g.htbf THEN g.hometeam ELSE g.visteam END
        LEFT JOIN logs h ON (h.gid,h.retro_team,h.retro_id)=(g.gid,hp.team,hp.id)
        LEFT JOIN logs a ON (a.gid,a.retro_team,a.retro_id)=(g.gid,ap.team,ap.id)
    ''')
    _reject(db, 'game sides', '''
        SELECT 1 FROM sides s LEFT JOIN game_summaries g USING(gid)
        WHERE (s.game_pk,s.team,s.runs,s.against) IS DISTINCT FROM
            (g.game_pk,if(is_home,home_team,away_team),if(is_home,home_runs,away_runs),if(is_home,away_runs,home_runs))
    ''')
    _compare(db, 'game_starting_lineups', '''
        season,game_type,gid,game_date,game_pk,team,retro_team,retro_id,player_id,
        lineup_slot,lineup_order,position,is_dh,reported_dh,is_pitcher
    ''', '''
        WITH positions AS (
            SELECT gid,team,start_f10,
                [start_l1,start_l2,start_l3,start_l4,start_l5,start_l6,start_l7,start_l8,start_l9] AS batters,
                [start_f1,start_f2,start_f3,start_f4,start_f5,start_f6,start_f7,start_f8,start_f9] AS defense
            FROM raw_teamstats
        )
        SELECT p.season,p.game_type,p.gid,p.game_date,p.game_pk,p.team,p.retro_team,p.retro_id,p.player_id,
            list_position(batters,p.retro_id),p.lineup_order,
            ['P','C','1B','2B','3B','SS','LF','CF','RF'][list_position(defense,p.retro_id)],
            CASE WHEN start_f10 IS NULL AND p.is_dh AND p.lineup_order=1 THEN NULL
                 ELSE start_f10 IS NOT DISTINCT FROM p.retro_id END,
            p.is_dh,p.pitcher_order IS NOT DISTINCT FROM 1
        FROM participants p JOIN positions t ON p.gid=t.gid AND p.retro_team=t.team
        WHERE p.lineup_order=1 OR p.retro_id IN defense OR p.retro_id=start_f10
    ''')
    _reject(db, 'batting slot and role', '''
        SELECT 1 FROM game_starting_lineups s LEFT JOIN logs l USING(gid,retro_team,retro_id)
        WHERE s.lineup_slot IS DISTINCT FROM if(l.lineup_order=1,l.lineup_slot,NULL)
           OR s.is_pitcher IS DISTINCT FROM coalesce(s.position='P',false)
    ''')


def _profiles(db):
    _compare(db, 'player_season_profiles', f'''
        {PERSON},games,lineup_games,lineup_starts,pa,pitching_games,pitching_starts,pitching_outs,
        dh_games,dh_starts,fielding_games,fielding_starts,fielding_outs
    ''', '''
        WITH defense AS (
            SELECT gid,retro_team,retro_id,bool_or(started) AS start_flag,sum(fielding_outs) AS workload
            FROM fielding GROUP BY ALL
        )
        SELECT l.season,l.game_type,l.team,l.retro_team,l.player_id,l.retro_id,
            count(distinct l.gid),count(l.lineup_slot),count(*) FILTER (l.lineup_order=1),sum(l.pa),
            count(l.pitcher_order),count_if(l.is_starter),coalesce(sum(l.outs),0),count_if(l.is_dh),
            count(*) FILTER (l.retro_id=t.start_f10),count(d.workload),
            count(*) FILTER (d.start_flag),coalesce(sum(d.workload),0)
        FROM participants l LEFT JOIN defense d USING(gid,retro_team,retro_id)
        JOIN raw_teamstats t ON t.gid=l.gid AND t.team=l.retro_team GROUP BY ALL
    ''')
    _reject(db, 'position ranking', '''
        WITH usage AS (
            SELECT season,game_type,retro_team,retro_id,
               list(position ORDER BY fielding_outs DESC,starts DESC,games DESC,
                    list_position(['P','C','1B','2B','3B','SS','LF','CF','RF'],position)) AS ranked
            FROM player_fielding_seasons GROUP BY ALL
        )
        SELECT 1 FROM player_season_profiles LEFT JOIN usage USING(season,game_type,retro_team,retro_id)
        WHERE (primary_position,secondary_positions) IS DISTINCT FROM
            (ranked[1],nullif(array_to_string(ranked[2:],','),''))
    ''')


def _joins(db):
    # A left join at the player grain should preserve all batting credits,
    # including zero-PA games and people without a matched MLBAM identifier.
    _reject(db, 'combined player and club totals', '''
        WITH defense AS (
            SELECT season,game_type,retro_team,retro_id,sum(fielding_outs) AS workload
            FROM player_fielding_seasons GROUP BY ALL
        ), joined AS (
            SELECT season,game_type,retro_team,sum(b.pa) AS pa,sum(b.ab) AS ab,
                sum(b.hits) AS hits,sum(b.runs) AS runs,sum(p.outs) AS outs,
                sum(p.batters_faced) AS bf,sum(p.runs_allowed) AS runs_allowed,
                sum(d.workload) AS workload,sum(p.starts) AS starts
            FROM player_season_profiles
            LEFT JOIN player_batting_seasons b USING(season,game_type,retro_team,retro_id)
            LEFT JOIN player_pitching_seasons p USING(season,game_type,retro_team,retro_id)
            LEFT JOIN defense d USING(season,game_type,retro_team,retro_id)
            GROUP BY ALL
        )
        SELECT 1 FROM joined j FULL JOIN club_seasons c USING(season,game_type,retro_team)
        WHERE (j.pa,j.ab,j.hits,j.runs,j.outs,j.bf,j.runs_allowed,j.workload,j.starts) IS DISTINCT FROM
              (c.pa,c.ab,c.hits,c.runs,c.outs,c.batters_faced,c.runs_allowed,c.outs*9,c.games)
    ''')


def check(root: Path, year: int, archive: Path):
    """Recompute annual measures from independently read source members and detailed keys."""
    year = int(year)
    with duckdb.connect(config={'threads': 2, 'memory_limit': '512MB', 'max_temp_directory_size': '0B'}) as db:
        _load(db, root, year, archive)
        _participants(db, year)
        _identities(db, year)
        _games(db)
        _credits(db)
        _profiles(db)
        _joins(db)
        return db.sql('''
            SELECT count(*) AS games,count(*) FILTER(game_pk IS NULL) AS unmatched_games,
                (SELECT count(*) FROM (SELECT 1 FROM fielding GROUP BY gid,retro_team,retro_id
                    HAVING count(*)>1)) AS multi_position,
                (SELECT count(*) FROM (SELECT 1 FROM player_season_profiles GROUP BY game_type,retro_id
                    HAVING count(DISTINCT team)>1)) AS multi_team,
                (SELECT count(*) FROM game_starting_lineups WHERE is_pitcher AND is_dh) AS pitcher_dh,
                (SELECT count(*) FROM game_starting_lineups WHERE is_dh IS NULL) AS unresolved_dh
            FROM game_summaries
        ''').to_arrow_table().to_pylist()[0]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('edition', type=Path)
    parser.add_argument('archives', type=Path)
    parser.add_argument('--year', type=int)
    args = parser.parse_args()
    years = [args.year] if args.year else json.loads((args.edition / 'catalog.json').read_bytes())['partitions']
    for y in years:
        report = check(args.edition, int(y), args.archives / f'{y}csvs.zip')
        print(json.dumps(dict(year=int(y), **report), sort_keys=True), flush=True)
