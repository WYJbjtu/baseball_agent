"""Offline annual computation from sealed participants, defense and pinned Daily Logs archives.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.csv as csv

from . import mart_catalog as schema


def _columns(credits):
    return {src: pa.int64() for src, _ in credits.values()}


def _load(db, stack, year, archive):
    text, num = pa.string(), pa.int64()
    base = dict(gid=text, gametype=text)
    side = {**base, 'stattype': text, 'team': text}
    fields = {
        'gameinfo': {**base, 'usedh': pa.bool_(), 'suspend': text, 'box': text, 'pbp': text},
        'teamstats': {**side, **_columns(schema.TEAM_CREDITS), 'start_f10': text,
                      **{f'start_l{i}': text for i in range(1, 10)}},
        'pitching': {**side, 'id': text, **_columns(schema.PITCHING), 'wp': num, 'lp': num, 'save': num},
        'batting': {**side, 'id': text, **_columns(schema.BATTING)},
    }
    if archive.stat().st_size > 64 * 1024**2:
        raise ValueError('oversized Daily Logs ZIP')
    with ZipFile(archive) as source:
        if (len(set(source.namelist())) != len(source.infolist()) or len(source.infolist()) > 20
                or sum(m.file_size for m in source.infolist()) > 512 * 1024**2):
            raise ValueError('ambiguous or oversized Daily Logs ZIP')
        for name, types in fields.items():
            with source.open(f'{year}{name}.csv') as member:
                header = member.readline().decode('utf-8').strip().split(',')
                if len(header) != len(set(header)):
                    raise ValueError('duplicate Daily Logs columns')
                member.seek(0)
                table = csv.read_csv(member, convert_options=csv.ConvertOptions(
                    include_columns=list(types), column_types=types, null_values=[''], strings_can_be_null=True))
            token = f'_mart_{name}'
            db.register(token, table)
            stack.callback(db.unregister, token)
            where = "gametype <> 'allstar'"
            if name != 'gameinfo':
                where += " AND stattype = 'value'"
            db.execute(f'CREATE OR REPLACE TEMP TABLE _{name} AS SELECT * FROM {token} WHERE {where}')


def _require_empty(db, query, reason):
    if db.execute(query + ' LIMIT 1').fetchone():
        raise ValueError(reason)


def _check_inputs(db):
    for name, expected, orig, linked, credits in (
        ('teamstats', 'SELECT DISTINCT gid,retro_team FROM logs', 'gid, team', 'gid,retro_team', schema.TEAM_CREDITS),
        ('pitching', 'SELECT * FROM logs WHERE pitcher_order IS NOT NULL', 'gid, team, id', 'gid,retro_team,retro_id', schema.PITCHING),
        ('batting', 'SELECT * FROM logs', 'gid, team, id', 'gid,retro_team,retro_id', schema.BATTING),
        ('gameinfo', 'SELECT DISTINCT gid FROM logs', 'gid', 'gid', {}),
    ):
        # EXCEPT ALL also detects duplicates. Check omissions in both directions.
        a = f'SELECT {orig} FROM _{name}'
        b = f'SELECT {linked} FROM ({expected})'
        _require_empty(db, f'({a} EXCEPT ALL {b}) UNION ALL ({b} EXCEPT ALL {a})', f'{name} keys disagree with logs')
        if credits:
            negative = ' OR '.join(f'{k} < 0' for k in _columns(credits))
            _require_empty(db, f'SELECT 1 FROM _{name} WHERE {negative}', 'negative count')
    _require_empty(db, '''SELECT 1 FROM _pitching WHERE wp NOT IN (0,1) OR lp NOT IN (0,1) OR save NOT IN (0,1)''',
                   'invalid pitcher decision flag')
    _require_empty(db, '''SELECT 1 FROM _gameinfo WHERE box NOT IN ('y','n') OR pbp NOT IN ('y','n')''',
                   'unreviewed game availability code')
    _require_empty(db, '''SELECT 1 FROM _teamstats t LEFT JOIN logs l ON
        t.gid=l.gid AND t.team=l.retro_team AND t.start_f10=l.retro_id
        WHERE start_f10 IS NOT NULL AND l.retro_id IS NULL''', 'team DH absent from logs')


def _make(db, name, query):
    """Select by reviewed names, validating the exact set before the physical projection."""
    fields = schema.FIELDS[name]
    described = db.execute(f'DESCRIBE ({query})').fetchall()
    if len(described) != len(fields) or {col[0] for col in described} != fields.keys():
        raise ValueError(f'{name} does not match reviewed fields')
    projection = ', '.join(f'"{k}"::{spec[0]} AS "{k}"' for k, spec in fields.items())
    db.execute(f'CREATE OR REPLACE TEMP TABLE {name} AS SELECT {projection} FROM ({query})')


def _total(expr):
    # SUM alone would silently drop missing credits from affected totals.
    return f'CASE WHEN count({expr})=count(*) THEN sum({expr}) END'


def _credits(credits):
    return ', '.join(f'{_total(src)} AS "{key}"' for key, (src, _) in credits.items())


def _derived(formulas):
    return ', '.join(f'{formula} AS "{key}"' for key, (formula, *_) in formulas.items())


def _games(db):
    _make(db, 'game_summaries', '''
        SELECT year(h.game_date) AS season, h.game_type, h.gid, h.game_pk, h.game_date, h.game_number, h.park_code,
               h.team AS home_team, a.team AS away_team, h.runs AS home_runs, a.runs AS away_runs,
               h.retro_id AS home_starter_retro_id, a.retro_id AS away_starter_retro_id,
               h.player_id AS home_starter_id, a.player_id AS away_starter_id,
               g.usedh AS used_dh, strptime(g.suspend,'%Y%m%d') AS suspend_date,
               g.box='y' AS box_available, g.pbp='y' AS pbp_available
        FROM logs h JOIN logs a ON h.gid=a.gid JOIN _gameinfo g ON h.gid=g.gid
        WHERE h.is_home AND NOT a.is_home AND h.is_starter AND a.is_starter''')
    # Keep the independent batting and defensive lists. A replacement can be
    # the first actual defender after the original batter left in the top half.
    slots = ', '.join(f'start_l{i}' for i in range(1, 10))
    db.execute(f'''CREATE OR REPLACE TEMP TABLE _starters AS
        SELECT l.*, list_position([{slots}],l.retro_id) AS original_slot,
               CASE WHEN t.start_f10 IS NOT NULL THEN t.start_f10=l.retro_id
                    WHEN l.lineup_order=1 AND l.is_dh THEN NULL ELSE false END AS listed_dh,
               f.position
        FROM logs l JOIN _teamstats t ON l.gid=t.gid AND l.retro_team=t.team
        LEFT JOIN (SELECT * FROM fielding WHERE started) f ON l.gid=f.gid AND l.retro_team=f.retro_team AND l.retro_id=f.retro_id
        WHERE l.lineup_order=1 OR f.position IS NOT NULL OR t.start_f10=l.retro_id''')
    _require_empty(db, '''SELECT 1 FROM _starters
        WHERE original_slot IS DISTINCT FROM CASE WHEN lineup_order=1 THEN lineup_slot END''',
                   'team batting order disagrees with logs')
    _make(db, 'game_starting_lineups', '''
        SELECT year(game_date) AS season, game_type, gid, game_date, game_pk, team, retro_team, retro_id, player_id,
               original_slot AS lineup_slot, lineup_order, position, listed_dh AS is_dh, is_dh AS reported_dh,
               is_starter AS is_pitcher
        FROM _starters''')


def _credits_by_season(db):
    club = 'year(l.game_date) AS season, l.game_type, l.team, l.retro_team'
    person = club + ', l.retro_id, l.player_id'
    join = 'ON l.gid=s.gid AND l.retro_team=s.team AND l.retro_id=s.id'
    _make(db, 'player_batting_seasons', f'''
        WITH totals AS (
            SELECT {person}, count(*) AS games, count(l.lineup_slot) AS lineup_games, {_credits(schema.BATTING)}
            FROM logs l JOIN _batting s {join} GROUP BY ALL
        ) SELECT *, {_derived(schema.BAT_FORMULAS)} FROM totals''')
    _make(db, 'player_pitching_seasons', f'''
        WITH totals AS (
            SELECT {person}, count(*) AS games, count_if(l.is_starter) AS starts, count_if(l.pitcher_order>1) AS relief,
                   count_if(coalesce(wp=1,false)) AS wins, count_if(coalesce(lp=1,false)) AS losses, count_if(coalesce(save=1,false)) AS saves,
                   {_credits(schema.PITCHING)}
            FROM logs l JOIN _pitching s {join} GROUP BY ALL
        ) SELECT *, {_derived(schema.pitch_formulas())} FROM totals''')
    _make(db, 'club_seasons', f'''
        WITH totals AS (
            SELECT {club}, count(*) AS games, {_credits(schema.TEAM_CREDITS)}
            FROM (SELECT DISTINCT gid,game_date,game_type,team,retro_team FROM logs) l
            JOIN _teamstats s ON l.gid=s.gid AND l.retro_team=s.team GROUP BY ALL
        ) SELECT *, {_derived(schema.BAT_FORMULAS)}, {_derived(schema.pitch_formulas(True))} FROM totals''')


def _usage(db):
    defense = ', '.join(f'{_total(k)} AS {k}' for k in (*schema.DEFENSE, *schema.CATCHING))
    _make(db, 'player_fielding_seasons', f'''
        WITH usage AS (
            SELECT year(game_date) AS season, game_type, team, retro_team, retro_id, player_id, position,
                   count(*) AS games, count_if(started) AS starts, {_total('reported_start')} AS reported_starts,
                   sum(fielding_outs) AS fielding_outs, {defense}
            FROM fielding GROUP BY ALL
        ) SELECT *, fielding_outs / 3 AS innings, fielding_outs / nullif(sum(fielding_outs) OVER p,0) AS outs_share,
                 starts / nullif(sum(starts) OVER p,0) AS starts_share
          FROM usage WINDOW p AS (PARTITION BY {schema.PLAYER_KEY})''')
    _make(db, 'player_season_profiles', f'''
        WITH workload AS (
            SELECT year(l.game_date) AS season, l.game_type, l.team, l.retro_team, l.retro_id, l.player_id,
                   count(*) AS games, count(l.lineup_slot) AS lineup_games,
                   count_if(coalesce(l.lineup_order=1,false)) AS lineup_starts,
                   sum(l.pa) AS pa, count(l.pitcher_order) AS pitching_games,
                   count_if(l.is_starter) AS pitching_starts, coalesce(sum(l.outs),0) AS pitching_outs,
                   count_if(l.is_dh) AS dh_games, count_if(coalesce(s.is_dh,false)) AS dh_starts
            FROM logs l LEFT JOIN game_starting_lineups s USING (gid,retro_team,retro_id) GROUP BY ALL
        ), defense AS (
            SELECT year(game_date) AS season, game_type, team, retro_id,
                   count(DISTINCT gid) AS games, count_if(started) AS starts, sum(fielding_outs) AS outs
            FROM fielding GROUP BY ALL
        ), ranks AS (
            SELECT {schema.PLAYER_KEY},
                   list(position ORDER BY fielding_outs DESC, starts DESC, games DESC,
                        list_position(['P','C','1B','2B','3B','SS','LF','CF','RF'],position)) AS positions
            FROM player_fielding_seasons GROUP BY ALL
        )
        SELECT w.*, coalesce(d.games,0) AS fielding_games, coalesce(d.starts,0) AS fielding_starts,
               coalesce(d.outs,0) AS fielding_outs, positions[1] AS primary_position,
               CASE WHEN len(positions)>1 THEN array_to_string(positions[2:],',') END AS secondary_positions
        FROM workload w LEFT JOIN defense d USING ({schema.PLAYER_KEY})
        LEFT JOIN ranks r USING ({schema.PLAYER_KEY})''')


def tables(db, year: int, archive: Path):
    """Materialize seven annual tables on an offline connection with sealed logs and fielding bound."""
    with ExitStack() as stack:
        _load(db, stack, year, archive)
        _check_inputs(db)
        _games(db)
        _credits_by_season(db)
        _usage(db)
