"""Local, aggregate-only Statcast audit. Run with python -m tools.audit_foundation."""
import argparse
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
import json
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from ballagent.pg import reader
from ballagent.runtime import Run


PREFIX = 'get_statcast_data_from_csv_url'
KEY = ('game_pk', 'at_bat_number', 'pitch_number')
RETAINED = '''game_date game_pk game_type release_speed release_spin_rate pitch_type player_name
    pitcher batter events description plate_x plate_z sz_top sz_bot p_throws stand balls strikes
    zone inning launch_speed launch_angle hit_distance_sc estimated_ba_using_speedangle
    estimated_woba_using_speedangle'''.split()
PROFILE = '''release_speed release_spin_rate spin_axis plate_x plate_z sz_top pfx_x api_break_x_arm
    api_break_x_batter_in api_break_z_with_gravity arm_angle launch_speed estimated_ba_using_speedangle
    estimated_woba_using_speedangle estimated_slg_using_speedangle bat_speed swing_length miss_distance
    attack_angle attack_direction swing_path_tilt intercept_ball_minus_batter_pos_x_inches
    intercept_ball_minus_batter_pos_y_inches'''.split()
LOCATED = 'plate_x IS NOT NULL AND plate_z IS NOT NULL'


def inventory(cache):
    """Require one nonempty day per file, and rank numerically, not by filesystem mtime."""
    days = defaultdict(dict)
    columns = None
    for path in cache.glob(PREFIX + '*.parquet'):
        epoch = Decimal(path.stem.removeprefix(PREFIX))
        meta = pq.read_metadata(path)
        names = meta.schema.names
        if columns is None:
            columns = names
        if names != columns or len(names) != 119 or not all(n.isidentifier() for n in names):
            raise ValueError('unexpected cache field layout')
        if meta.num_row_groups != 1 or not meta.num_rows:
            raise ValueError('expected a nonempty single row group')
        stats = meta.row_group(0).column(names.index('game_date')).statistics
        if not stats or stats.null_count != 0 or not stats.has_min_max or stats.min != stats.max:
            raise ValueError('expected exactly one game date per slice')
        day = stats.min.date()
        if epoch in days[day]:
            raise ValueError('ambiguous filename epoch')
        days[day][epoch] = str(path)
    if not days:
        raise ValueError('no cache slices')
    versions = defaultdict(dict)
    for day, files in sorted(days.items()):
        latest = max(files)
        ordinal = Counter()
        for epoch, path in sorted(files.items()):
            fetched = datetime.fromtimestamp(float(epoch), UTC).date().isoformat()
            ordinal[fetched] += 1
            cohort = f'{fetched}#{ordinal[fetched]}'
            versions[cohort][day] = path
            if epoch == latest:
                versions['latest'][day] = path
    return columns, versions


def counts(db, sql):
    result = db.execute(sql)
    # DuckDB countif returns NULL on an empty population.
    return Counter({col[0]: value or 0 for col, value in zip(result.description, result.fetchone(), strict=True)})


def profile(db):
    measured = ', '.join(f'count({c}) AS {c}' for c in PROFILE)
    totals = counts(db, f'''SELECT count(*) AS rows, count(events) AS event_rows,
        countif(type='X') AS in_play, countif(game_type='R') AS regular,
        countif(game_type='R' AND events IS NOT NULL) AS regular_events,
        countif((plate_x IS NULL) <> (plate_z IS NULL)) AS partial_xy,
        {measured} FROM latest''')
    for api, hand in [('api_break_x_arm', 'p_throws'), ('api_break_x_batter_in', 'stand')]:
        signed = f"if({hand}='R', -pfx_x, pfx_x)"
        totals.update(counts(db, f'''SELECT count(*) AS {api}_paired,
            countif({api} = {signed}) AS {api}_equal,
            countif({api} = 12 * {signed}) AS {api}_twelve,
            countif(pfx_x = 0) AS {api}_zero
            FROM latest WHERE {api} IS NOT NULL AND pfx_x IS NOT NULL AND {hand} IN ('L','R')'''))
    lost = counts(db, f'''SELECT count(*) AS rows, count(events) AS event_rows,
        countif(game_type='R') AS regular, countif(game_type='R' AND events IS NOT NULL) AS regular_events,
        countif(type='X') AS in_play, countif(events='home_run') AS home_runs,
        countif(events='walk') AS walks, countif(events='strikeout') AS strikeouts,
        count(release_speed) AS velocity, count(launch_speed) AS exit_velocity
        FROM latest WHERE NOT ({LOCATED})''')
    return totals, lost


def load(db, name, paths, seen):
    # Physical types vary (including all-null columns); never let the first file force integer rounding.
    db.execute(f'CREATE OR REPLACE TEMP TABLE {name} AS SELECT * FROM read_parquet(?, union_by_name=true)',
               [paths])
    games = db.execute(f'''SELECT game_pk, count(*), count(DISTINCT (at_bat_number,pitch_number)),
        count(at_bat_number), count(pitch_number), count(DISTINCT game_date)
        FROM {name} GROUP BY game_pk''').fetchall()
    for game, n, unique, ab, pitch, dates in games:
        if game is None or game in seen or dates != 1 or not (n == unique == ab == pitch):
            raise ValueError('ambiguous game/date or pitch key; refusing a many-to-many comparison')
        seen.add(game)


def refetch(db, columns):
    """All fields, null-safe; only compare dates fetched in both cohorts."""
    fields = [c for c in columns if c not in KEY]
    changes = ', '.join(f'a.{c} IS DISTINCT FROM b.{c} AS {c}' for c in fields)
    metrics = ', '.join(f'countif(matched AND {c}) AS {c}' for c in fields)
    any_change = ' OR '.join(fields)
    projected_change = ' OR '.join(c for c in RETAINED if c not in KEY)
    result = counts(db, f'''WITH paired AS (
        SELECT a.game_pk IS NULL AS added, b.game_pk IS NULL AS removed,
               NOT (added OR removed) AS matched,
               a.plate_x IS NOT NULL AND a.plate_z IS NOT NULL AS was_located,
               b.plate_x IS NOT NULL AND b.plate_z IS NOT NULL AS now_located, {changes}
        FROM earlier a FULL JOIN (
            SELECT * FROM latest SEMI JOIN earlier USING (game_date)
        ) b USING ({','.join(KEY)})
    ) SELECT countif(added) AS added, countif(removed) AS removed, countif(matched) AS matched,
             countif(matched AND ({any_change})) AS changed,
             countif(matched AND was_located AND now_located AND ({projected_change})) AS retained_changed,
             countif(matched AND was_located AND NOT now_located) AS lost_xy,
             countif(matched AND NOT was_located AND now_located) AS gained_xy,
             {metrics} FROM paired''')
    return +result


def legacy_batch(db, low, high, archive):
    projection = ', '.join(RETAINED)
    if archive:
        db.execute(f'''CREATE OR REPLACE TEMP TABLE legacy AS SELECT {projection} FROM season
                       WHERE game_date >= ? AND game_date < ?''', [low, high])
    else:
        pg_fields = ', '.join(c + '_id' if c in ('pitcher', 'batter') else c for c in RETAINED)
        run = Run()
        with reader(run) as cur:
            run.db_call('audit_projection')
            cur.execute(f'''SELECT {pg_fields} FROM public.statcast_pitches
                            WHERE game_date >= %s AND game_date < %s''', (low, high))
            rows = cur.fetchall()
        if rows:
            batch = pa.Table.from_arrays([pa.array(values) for values in zip(*rows)], names=RETAINED)
            db.register('pg_batch', batch)
            db.execute('CREATE OR REPLACE TEMP TABLE legacy AS SELECT * FROM pg_batch')
            db.unregister('pg_batch')
        else:
            db.execute(f'CREATE OR REPLACE TEMP TABLE legacy AS SELECT {projection} FROM latest LIMIT 0')

    games = counts(db, f'''WITH raw AS (
        SELECT game_pk, countif({LOCATED}) AS kept FROM latest GROUP BY game_pk
    ), old AS (SELECT game_pk, count(*) AS n FROM legacy GROUP BY game_pk)
    SELECT count(raw.game_pk) AS raw_games, count(old.game_pk) AS old_games,
        countif(kept=0) AS entirely_unlocated, countif(kept>0 AND n IS NULL) AS located_only_games,
        countif(kept IS NULL) AS old_only_games, countif(kept<>n) AS unequal_shared_counts,
        coalesce(sum(kept),0) AS located, coalesce(sum(n),0) AS old_rows
        FROM raw FULL JOIN old USING (game_pk)''')
    # Group all 26 values, including nulls, and balance multiplicities; no row hashes or DISTINCT.
    delta = counts(db, f'''WITH combined AS (
        SELECT {projection}, true AS is_raw FROM latest
        UNION ALL SELECT {projection}, false AS is_raw FROM legacy
    ), diff AS (
        SELECT {projection}, countif(is_raw) AS copies,
               countif(is_raw AND {LOCATED}) - countif(NOT is_raw) AS net
        FROM combined GROUP BY ALL
    ) SELECT sum(greatest(net,0)) AS located_surplus, sum(greatest(-net,0)) AS old_surplus,
             countif(copies>1) AS repeated_groups, countif(copies>1 AND {LOCATED}) AS repeated_located,
             sum(greatest(copies-1,0)) AS distinct_loss FROM diff''')
    games.update(delta)
    return games


def audit(cache, archive):
    columns, versions = inventory(cache)
    latest = versions.pop('latest')
    seen = defaultdict(set)
    print(json.dumps({'dates': len(latest), 'first': str(min(latest)), 'last': str(max(latest)),
                      'fetches': {k: len(v) for k, v in sorted(versions.items())}}), flush=True)
    run = Run()
    with reader(run) as cur:
        run.db_call('audit_span')
        cur.execute('SELECT min(game_date), max(game_date), count(*) FROM public.statcast_pitches')
        start, end, pg_rows = cur.fetchone()
    compared = 0
    combined = defaultdict(Counter)
    first = {}
    with duckdb.connect(config={'threads': 2, 'memory_limit': '1.5GB', 'max_temp_directory_size': '0B'}) as db:
        for year in sorted({d.year for d in latest}):
            season = [d for d in latest if d.year == year]
            historical = year < start.year
            if historical:
                path = archive / f'mlb_statcast_{year}.parquet'
                db.execute('CREATE OR REPLACE TEMP TABLE season AS FROM read_parquet(?)', [str(path)])
            totals, lost, previous = Counter(), Counter(), Counter()
            changes = defaultdict(Counter)
            for index in range(0, len(season), 14):
                days = season[index:index + 14]
                load(db, 'latest', [latest[d] for d in days], seen['latest'])
                summary, missing = profile(db)
                totals.update(summary)
                lost.update(missing)
                for field in PROFILE:
                    if summary[field] and field not in first:
                        day = db.execute(f'SELECT min(game_date) FROM latest WHERE {field} IS NOT NULL').fetchone()[0]
                        first[field] = str(day.date())
                low = days[0] if index else date(year, 1, 1)
                high = season[index + 14] if index + 14 < len(season) else date(year + 1, 1, 1)
                previous.update(legacy_batch(db, low, high, historical))
                for cohort, files in versions.items():
                    paths = [files[d] for d in days if d in files and files[d] != latest[d]]
                    if paths:
                        load(db, 'earlier', paths, seen[cohort])
                        changes[cohort].update(refetch(db, columns))
                        changes[cohort]['dates'] += len(paths)
            if historical:
                if db.execute('SELECT count(*) FROM season').fetchone()[0] != previous['old_rows']:
                    raise ValueError('archive rows outside expected year')
            else:
                compared += previous['old_rows']
            combined['totals'].update(totals)
            combined['unlocated'].update(lost)
            combined['archive' if historical else 'pg'].update(previous)
            for cohort, delta in changes.items():
                combined[cohort].update(delta)
            print(json.dumps(dict(year=year, dates=len(season), totals=totals, unlocated=lost,
                                  legacy=previous, refetch=changes)), flush=True)
    if compared != pg_rows or end.year != max(latest).year:
        raise ValueError('PostgreSQL span or row totals did not reconcile')
    print(json.dumps(dict(first=first, combined=combined)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=Path.home() / '.pybaseball' / 'cache')
    parser.add_argument('--archive', type=Path, required=True, help='Directory containing legacy season Parquets')
    args = parser.parse_args()
    audit(args.cache, args.archive)
