"""Offline staging of private, cross-referenced Retrosheet Daily Logs.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .foundation_store import digest, write_atomic
from .retrosheet import CODES, CREDIT


# Savant reports ATH even in historical Oakland games in this archive.
_CLUB = {v: k for k, v in CODES.items()} | {'ARI': 'AZ', 'OAK': 'ATH'}
_GAME_TYPE = {'regular': 'R', 'playoff': 'R', 'wildcard': 'F', 'divisionseries': 'D',
              'lcs': 'L', 'worldseries': 'W'}
_TEXT, _N, _ID, _FLAG = pa.string(), pa.int16(), pa.int64(), pa.bool_()
_NULLABLE = {'game_pk', 'player_id', 'lineup_slot', 'lineup_order', 'pitcher_order',
             'outs', 'strikeouts', 'earned_runs', 'batters_faced'}
LOG_SCHEMA = pa.schema([pa.field(k, t, nullable=k in _NULLABLE) for k, t in [
    ('gid', _TEXT), ('game_date', pa.date32()), ('game_type', _TEXT), ('game_pk', _ID),
    ('game_number', _N), ('park_code', _TEXT), ('team', _TEXT), ('opponent', _TEXT),
    ('retro_team', _TEXT), ('retro_opponent', _TEXT), ('is_home', _FLAG),
    ('runs', _N), ('against', _N), ('retro_id', _TEXT), ('player_id', _ID),
    ('lineup_slot', _N), ('lineup_order', _N), ('is_pinch_hitter', _FLAG),
    ('is_pinch_runner', _FLAG), ('is_dh', _FLAG), ('pa', _N), ('ab', _N), ('hits', _N),
    ('home_runs', _N), ('rbi', _N), ('batting_strikeouts', _N), ('pitcher_order', _N),
    ('is_starter', _FLAG), ('outs', _N), ('strikeouts', _N), ('earned_runs', _N),
    ('batters_faced', _N),
]])


def _register_ids(register):
    """Two ID columns only; don't import names, dates or biographical records."""
    if register.suffix == '.zip':
        from .foundation_names import columns
        for retro,mlbam in columns(register,('key_retro','key_mlbam')):
            if retro and mlbam: yield retro,int(mlbam)
    else:
        with pq.ParquetFile(register) as source:
            keys = source.read(columns=['key_retro', 'key_mlbam'])
        if not pa.types.is_integer(keys['key_mlbam'].type) or not pa.types.is_string(keys['key_retro'].type):
            raise ValueError('expected native integer MLBAM and string Retro IDs')
        columns = keys.to_pydict()
        yield from zip(columns['key_retro'],columns['key_mlbam'])


def _players(register):
    pairs = {(r,m) for r,m in _register_ids(register) if r and m and m > 0}
    retro = Counter(r for r, _ in pairs)
    mlbam = Counter(m for _, m in pairs)
    return {r: m for r, m in pairs if retro[r] == mlbam[m] == 1}


def _observed(pitches):
    # Rank before filtering. A missing, tied or later first observation must not
    # promote a later arm. Check the game context across *all* observed innings.
    with duckdb.connect(config={'threads': 2}) as db:
        return db.execute('''
            WITH ranked AS (
                SELECT game_pk, game_date, game_type, home_team, away_team, pitching_team, batting_team,
                    pitcher, inning, inning_topbot, at_bat_number, pitch_number,
                    rank() OVER (PARTITION BY game_pk, inning_topbot
                    ORDER BY inning NULLS FIRST, at_bat_number NULLS FIRST, pitch_number NULLS FIRST) AS n
                FROM read_parquet(?) WHERE game_pk > 0
            )
            SELECT game_pk, min(game_date), min(game_type), min(home_team), min(away_team),
                min(pitcher) FILTER (WHERE n=1 AND inning_topbot='Top' AND at_bat_number=1),
                min(pitcher) FILTER (WHERE n=1 AND inning_topbot='Bot' AND at_bat_number>1)
            FROM ranked GROUP BY game_pk
            HAVING count(DISTINCT (game_date,game_type,home_team,away_team))=1
                AND bool_and(((inning_topbot='Top' AND pitching_team=home_team AND batting_team=away_team)
                           OR (inning_topbot='Bot' AND pitching_team=away_team AND batting_team=home_team)) IS TRUE)
                AND count(*) FILTER (WHERE n=1)=2
                AND count(DISTINCT pitcher) FILTER (WHERE n=1 AND inning=1 AND pitch_number=1 AND pitcher>0)=2
        ''', [str(pitches)]).fetchall()


def _links(pitches, games, starters):
    observed = defaultdict(list)
    for pk, *key in _observed(pitches):
        if None not in key:
            observed[tuple(key)].append(pk)
    candidates = {}
    for gid, (day, competition, home, away) in games.items():
        key = (day, competition, _CLUB.get(home, home), _CLUB.get(away, away),
               starters[gid, home], starters[gid, away])
        matches = observed.get(key, [])
        if len(matches) == 1:
            candidates[gid] = matches[0]
    counts = Counter(candidates.values())
    return {gid: pk for gid, pk in candidates.items() if counts[pk] == 1}


def _records(archive, year, name):
    with archive.open(f'{year}{name}.csv') as data:
        reader = csv.DictReader(io.TextIOWrapper(data, encoding='utf-8', newline=''), strict=True)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError('invalid Daily Logs header')
        for row in reader:
            if None in row or None in row.values():
                raise ValueError('ragged Daily Logs row')
            if row['gametype'] != 'allstar' and (name == 'gameinfo' or row['stattype'] == 'value'):
                yield row


def _context(g, year):
    home, away = g['hometeam'], g['visteam']
    day = date.fromisoformat(g['date'])
    if (day.year != year or g['season'] != str(year) or g['number'] not in ('0', '1', '2')
            or g['gid'] != home + g['date'] + g['number'] or home == away
            or not re.fullmatch('[A-Z]{6}', home + away) or not re.fullmatch('[A-Z]{3}[0-9]{2}', g['site'])
            or g['htbf'] not in ('', 'true') or g['gametype'] not in _GAME_TYPE):
        raise ValueError('invalid Daily Logs game')
    if g['htbf'] == 'true':  # Retrosheet park host bats first; Savant designates the other club home.
        home, away = away, home
    return day, _GAME_TYPE[g['gametype']], home, away


def _key(row, info):
    gid, team, player = row['gid'], row['team'], row['id']
    g = info.get(gid)
    if (not g or not re.fullmatch('[a-z-]{5}[0-9]{3}', player)
            or any(row[k] != g[k] for k in ('date', 'number', 'gametype', 'site'))
            or (team, row['opp'], row['vishome']) not in ((g['hometeam'], g['visteam'], 'h'),
                                                          (g['visteam'], g['hometeam'], 'v'))):
        raise ValueError('invalid Daily Logs participant or game context')
    return gid, team, player


def _consecutive(groups):
    return all(sorted(seq) == list(range(1, len(seq) + 1)) for seq in groups.values())


def _pitchers(archive, year, info, players):
    arms, starters = {}, {}
    orders = defaultdict(list)
    for p in _records(archive, year, 'pitching'):
        key = _key(p, info)
        gid, team, player = key
        order = int(p['p_seq'])
        if key in arms or p['p_gs'] not in ('', '1') or (order == 1) != (p['p_gs'] == '1'):
            raise ValueError('duplicate pitching line or inconsistent starter')
        orders[gid, team].append(order)
        if order == 1:
            starters[gid, team] = players.get(player)
        arms[key] = dict(pitcher_order=order, outs=int(p['p_ipouts']), strikeouts=int(p['p_k']),
                         earned_runs=int(p['p_er']), batters_faced=int(p['p_bfp']))
    if not info or len(starters) != 2 * len(info) or not _consecutive(orders):
        raise ValueError('incomplete pitching order')
    return arms, starters


def _project(archive, year, players, pitches):
    info, games = {}, {}
    for g in _records(archive, year, 'gameinfo'):
        gid = g['gid']
        if gid in games:
            raise ValueError('duplicate game')
        games[gid] = _context(g, year)
        info[gid] = g
    arms, starters = _pitchers(archive, year, info, players)
    links = _links(pitches, games, starters)
    rows, seen = [], set()
    lineups = defaultdict(list)
    scores = Counter()
    for b in _records(archive, year, 'batting'):
        key = _key(b, info)
        gid, team, player = key
        g, opponent = info[gid], b['opp']
        day, competition, home, _ = games[gid]
        slot, seq = (int(b[k]) if b[k] else None for k in ('b_lp', 'b_seq'))
        if (key in seen or (slot is None) != (seq is None) or (slot is not None and not 1 <= slot <= 9)
                or any(b[k] not in ('', '1') for k in ('ph', 'pr', 'dh'))):
            raise ValueError('duplicate or invalid batting line')
        seen.add(key)
        if slot is not None:
            lineups[gid, team, slot].append(seq)
        scores[gid, team] += int(b['b_r'])
        raw_home = team == g['hometeam']
        pitching = arms.pop(key, {})
        rows.append(dict(gid=gid, game_date=day, game_type=competition, game_pk=links.get(gid),
                         game_number=int(g['number']), park_code=g['site'], team=_CLUB.get(team, team),
                         opponent=_CLUB.get(opponent, opponent), retro_team=team, retro_opponent=opponent,
                         is_home=team == home, runs=int(g['hruns' if raw_home else 'vruns']),
                         against=int(g['vruns' if raw_home else 'hruns']), retro_id=player,
                         player_id=players.get(player), lineup_slot=slot, lineup_order=seq,
                         is_pinch_hitter=b['ph'] == '1', is_pinch_runner=b['pr'] == '1', is_dh=b['dh'] == '1',
                         pa=int(b['b_pa']), ab=int(b['b_ab']), hits=int(b['b_h']), home_runs=int(b['b_hr']),
                         rbi=int(b['b_rbi']), batting_strikeouts=int(b['b_k']),
                         is_starter=pitching.get('pitcher_order') == 1, **pitching))
    if arms or len(lineups) != 18 * len(games) or not _consecutive(lineups):
        raise ValueError('incomplete participant or lineup sequence')
    if any(scores[r['gid'], r['retro_team']] != r['runs'] for r in rows):
        raise ValueError('game result disagrees with batting runs')
    table = pa.Table.from_pylist(rows, schema=LOG_SCHEMA)
    if any((pc.min(col).as_py() or 0) < 0 for col in table.columns if col.type == _N):
        raise ValueError('negative count')
    doubleheaders = {gid for gid, g in info.items() if g['number'] != '0'}
    return table, dict(games=len(games), linked_games=len(links), unmatched_games=len(games)-len(links),
                       doubleheader_games=len(doubleheaders), linked_doubleheader_games=len(doubleheaders & links.keys()),
                       missing_starter_ids=sum(v is None for v in starters.values()), rows=len(rows),
                       unmapped_rows=table['player_id'].null_count)


def build_logs(year: int, pitches: Path, zip_path: Path, register: Path, out: Path) -> dict:
    """Stage one season from immutable local inputs; return aggregate validation counts and pins."""
    if not 2015 <= year <= 2026 or zip_path.stat().st_size > 64 * 1024**2:
        raise ValueError('unsupported season or oversized archive')
    pins = dict(zip_sha256=digest(zip_path), register_sha256=digest(register), pitch_file_sha256=digest(pitches))
    with ZipFile(zip_path) as archive:
        if (len(set(archive.namelist())) != len(archive.infolist()) or len(archive.infolist()) > 20
                or sum(m.file_size for m in archive.infolist()) > 512 * 1024**2):
            raise ValueError('ambiguous or oversized archive')
        table, stats = _project(archive, year, _players(register), pitches)
    source = f'https://www.retrosheet.org/downloads/{year}/{year}csvs.zip'
    from .foundation_names import CREDIT as REGISTER_CREDIT
    table = table.replace_schema_metadata(dict(credit=CREDIT, source=source, year=str(year),
        register=REGISTER_CREDIT, **pins))
    data = io.BytesIO()
    pq.write_table(table, data, compression='zstd')
    write_atomic(out, data.getvalue())
    return dict(year=year, **stats, **pins)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pitches', type=Path, required=True, help='staged mlb_statcast_YYYY.parquet directory')
    parser.add_argument('--archives', type=Path, required=True, help='local YYYYcsvs.zip directory')
    parser.add_argument('--register', type=Path, required=True, help='operator-selected Chadwick register ZIP or cached Parquet')
    parser.add_argument('--out', type=Path, required=True, help='private logs staging directory')
    parser.add_argument('--year', type=int, choices=range(2015, 2027), help='default: all 2015–2026 seasons')
    args = parser.parse_args(argv)
    for year in [args.year] if args.year else range(2015, 2027):
        stats = build_logs(year, args.pitches / f'mlb_statcast_{year}.parquet',
                           args.archives / f'{year}csvs.zip', args.register, args.out / f'logs_{year}.parquet')
        print(json.dumps(stats, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
