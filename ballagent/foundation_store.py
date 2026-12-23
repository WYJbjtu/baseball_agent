"""Offline only: immutable one-day inputs and versioned provenance, never a network client."""
from datetime import date, datetime, UTC
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit
import csv
import io
import json
import os
import re

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .foundation_catalog import TEXT, INTEGERS, REALS

SCHEMA = pa.schema([('game_date', pa.date32()), *((k, pa.string()) for k in TEXT),
                    *((k, pa.int64()) for k in INTEGERS), *((k, pa.float64()) for k in REALS)])
REQUIRED = {'game_date','game_pk','at_bat_number','pitch_number','game_type','pitcher','batter',
            'player_name','inning','inning_topbot','home_team','away_team','events','description'}
CACHE = 'get_statcast_data_from_csv_url'
SOURCE = 'https://baseballsavant.mlb.com/statcast_search/csv'


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',',':'), allow_nan=False).encode()


def digest(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def csv_table(data):
    # No NA inference. Keep original bytes, even duplicate header spellings. Savant has
    # historically repeated pitcher / fielder_2; only identical copies can collapse.
    reader = csv.reader(io.TextIOWrapper(io.BytesIO(data), encoding='utf-8-sig', newline=''), strict=True)
    header = next(reader, [])
    if not 1 <= len(header) <= 512 or not all(header): raise ValueError('invalid CSV header')
    columns = [[] for _ in header]
    for row in reader:
        if len(row) != len(header): raise ValueError('ragged CSV')
        for col, cell in zip(columns, row): col.append(cell if cell else None)
    unique = {}
    for key, col in zip(header, columns):
        if key in unique and unique[key] != col: raise ValueError('conflicting duplicate header')
        unique[key] = col
    return pa.table({k:pa.array(v, type=pa.string()) for k,v in unique.items()})


def read_source(data, kind):
    if kind == 'csv': return csv_table(data)
    if kind != 'parquet': raise ValueError('unknown input format')
    with pq.ParquetFile(pa.BufferReader(data)) as p:
        if p.metadata.num_rows > 30000 or len(p.schema_arrow)>512: raise ValueError('not a daily input')
        return p.read(use_threads=False)


def check_day(table, day):
    if not REQUIRED.issubset(table.column_names) or len(set(table.column_names))!=len(table.column_names):
        raise ValueError('missing or ambiguous required columns')
    dates = pc.cast(table['game_date'], pa.date32())
    if not 0 < len(table) <= 30000 or dates.null_count or pc.unique(dates).to_pylist() != [date.fromisoformat(day)]:
        raise ValueError('expected nonempty single-day observations matching source scope')


def normalized(table):
    columns = []
    for field in SCHEMA:
        if field.name not in table.column_names:
            columns.append(pa.nulls(len(table), type=field.type))
            continue
        col = table[field.name]
        if pa.types.is_integer(field.type) and pa.types.is_string(col.type):
            # CSV can render IDs as e.g. 123456.0. Never round non-integral identifiers.
            col = pc.replace_substring_regex(col, pattern=r'\.0+$', replacement='')
        values=pc.cast(col,field.type,safe=True)
        if pa.types.is_floating(field.type) and pc.all(pc.is_finite(values)).as_py() is False:
            raise ValueError(f'nonfinite measurement: {field.name}; retained in raw')
        columns.append(values)
    return pa.Table.from_arrays(columns, schema=SCHEMA)


def path_for(store, receipt):
    name = receipt['sha256']+'.'+receipt['format']
    if not re.fullmatch(r'[a-f0-9]{64}\.(csv|parquet)',name): raise ValueError('invalid raw ID')
    return store/'objects'/name


def load(store, receipt):
    data = path_for(store, receipt).read_bytes()
    if sha256(data).hexdigest() != receipt['sha256']: raise ValueError('raw checksum mismatch')
    table = read_source(data, receipt['format'])
    check_day(table, receipt['day'])
    if len(table) != receipt['rows']: raise ValueError('receipt row count mismatch')
    return normalized(table)


def retain(store, path, day, acquired, query=None):
    if acquired.tzinfo is None: raise ValueError('acquisition time needs an explicit UTC offset')
    day = date.fromisoformat(day).isoformat()
    if path.is_symlink() or not path.is_file() or path.stat().st_size>64_000_000: raise ValueError('invalid daily file')
    data = path.read_bytes()
    kind = 'parquet' if query else 'csv'
    table = read_source(data,kind)
    check_day(table,day)
    layout = encode([(f.name,str(f.type)) for f in table.schema])
    schema_id = sha256(layout).hexdigest()
    stamp = acquired.astimezone(UTC).isoformat(timespec='microseconds')
    receipt = dict(version=1, day=day, format=kind, source=SOURCE, query=query,
                   capture='pybaseball cache epoch' if query else 'operator full daily CSV',
                   acquired_utc=stamp, sha256=sha256(data).hexdigest(), schema=schema_id,
                   rows=len(table), bytes=len(data))
    dest = path_for(store,receipt)
    if not dest.exists(): write_atomic(dest,data)
    elif digest(dest) != receipt['sha256']: raise ValueError('existing raw object mismatch')
    layout_path = store/'schemas'/(schema_id+'.json')
    if not layout_path.exists(): write_atomic(layout_path, layout)
    # Commit marker last; an interruption cannot turn a partial object into a selected day.
    raw = encode(receipt)
    write_atomic(store/'receipts'/day/(sha256(raw).hexdigest()+'.json'), raw)
    return receipt


def recover(store, cache, start, end):
    if start>end: raise ValueError('inverted date range')
    count=0
    for path in sorted(cache.glob(CACHE+'*.parquet')):
        match=re.fullmatch(CACHE+r'(\d+(?:\.\d+)?)',path.stem)
        if not match: continue
        meta=json.loads(path.with_suffix('.cache_record.json').read_bytes())
        if meta['func']!=CACHE or meta['kwargs'] or len(meta['args'])!=1: continue
        url=urlsplit(meta['args'][0]); params=parse_qs(url.query)
        if url.scheme or url.netloc or url.path!='/statcast_search/csv': continue
        # Only the old full-league daily detail query, never a team/player/filter cache.
        if len(params.get('game_date_gt',[]))!=1: continue
        day=params['game_date_gt'][0]
        if not start<=date.fromisoformat(day)<=end: continue
        expected=dict(all='true', hfGT='R|PO|S|=',player_type='pitcher',game_date_gt=day,game_date_lt=day,
                      min_pitches='0',min_results='0',group_by='name',sort_col='pitches',
                      player_event_sort='h_launch_speed',sort_order='desc',min_abs='0',type='details')
        if params!={k:[v] for k,v in expected.items()}: continue
        retain(store,path,day,datetime.fromtimestamp(float(match[1]),UTC),url.query)
        count+=1
    if not count: raise ValueError('no eligible daily league caches in selected interval')
    return count


def selection(store, years, as_of=None):
    if as_of and as_of.tzinfo is None: raise ValueError('as-of must have a UTC offset')
    chosen={y:{} for y in years}
    for path in sorted((store/'receipts').glob('????-??-??/*.json')):
        day=path.parent.name; year=date.fromisoformat(day).year
        if year not in chosen: continue
        data=path.read_bytes(); r=json.loads(data)
        if (path.stem!=sha256(data).hexdigest() or r['day']!=day or r['version']!=1 or r['source']!=SOURCE
                or not re.fullmatch('[a-f0-9]{64}',r['schema']) or digest(store/'schemas'/(r['schema']+'.json'))!=r['schema']):
            raise ValueError('invalid receipt or schema')
        if as_of and datetime.fromisoformat(r['acquired_utc'])>as_of: continue
        last=chosen[year].get(day)
        if last and last['acquired_utc']==r['acquired_utc'] and last['sha256']!=r['sha256']:
            raise ValueError('conflicting revisions at same acquisition time')
        if not last or last['acquired_utc']<r['acquired_utc']:
            chosen[year][day]=r
    if not chosen or not all(chosen.values()): raise ValueError('no inputs for one or more requested years')
    return {y:list(days.values()) for y,days in chosen.items()}
