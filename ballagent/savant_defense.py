"""Stage reviewed, authorized Savant leaderboard CSVs offline. No network or serving changes."""
import argparse
import csv
from datetime import date, datetime
from hashlib import sha256
import io
import json
from pathlib import Path
import re

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field

from .foundation_store import encode, write_atomic
from .savant_catalog import SAVANT_FIELDS


_TYPES = dict(season=pa.int64(), player_id=pa.int64(), through_date=pa.date32(),
              value=pa.float64(), opportunities=pa.int64())
SAVANT_SCHEMA = pa.schema([pa.field(k, _TYPES.get(k, pa.string()), nullable=k in
                            ('value', 'opportunities', 'opportunity_unit')) for k in SAVANT_FIELDS])

# Require an explicit mapping to each reviewed header. No header guessing or
# synthetic conversions to runs. Only cumulative metrics share this table.
_RANGE = {'ALL', '1B', '2B', '3B', 'SS', 'LF', 'CF', 'RF'}
_UNITS = dict(oaa='outs', blocks_above_average='blocks', cs_above_average='caught_stealings')
_BOARDS = {
    # URL suffix, earliest supported export year, scope, metrics, optional exposure
    'oaa': ('outs_above_average', 2016, _RANGE, {'oaa'}, {'fielding_attempts'}),
    'frv': ('fielding-run-value', 2018, _RANGE | {'C'},
            {'frv', 'range_runs', 'arm_runs', 'double_play_runs', 'framing_runs',
             'blocking_runs', 'throwing_runs', 'receiving_runs'}, {'defensive_outs', 'baseball_innings'}),
    'arm': ('baserunning?type=Fld', 2016, {'ALL'}, {'arm_runs'}, {'extra_base_opportunities'}),
    'blocking': ('catcher-blocking', 2018, {'C'}, {'blocking_runs', 'blocks_above_average'},
                 {'blocking_chances'}),
    'framing': ('catcher-framing', 2018, {'C'}, {'framing_runs'}, {'takes', 'shadow_takes'}),
    **{'throwing_'+base: ('catcher-throwing', 2016, {'C'}, {'throwing_runs', 'cs_above_average'},
                          {'steal_attempts'}) for base in ('all', '2b', '3b')},
}


class _Export(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    file: str = Field(pattern=r'^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}\.csv$')
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    source: str
    acquired: str
    through_date: str
    season: int = Field(ge=2016, le=2026)
    game_type: str
    position: str
    qualifier: str = Field(pattern=r'^(qualified|all|min_[0-9]{1,6})$')
    board: str
    columns: dict[str, str]
    opportunity_unit: str | None = None
    # Explicit one-based data record indexes, excluding the header. Only
    # independently reviewed non-player summaries with blank IDs are eligible.
    summary_rows: list[int] = Field(default_factory=list, max_length=10)


class _Manifest(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    version: int
    rights_reference: str
    local_import_authorized: bool
    research_and_existing_authorized: bool
    review_reference: str
    exports: list[_Export] = Field(min_length=1, max_length=256)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate manifest field')
    return obj


def _read(path, limit):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError('bad private import file')
    return path.read_bytes()


def _manifest(raw):
    manifest = _Manifest.model_validate(json.loads(raw, object_pairs_hook=_unique))
    if (manifest.version != 1 or not manifest.local_import_authorized or
            not manifest.rights_reference.strip() or not manifest.review_reference.strip()):
        raise ValueError('local rights and review required')
    scopes = set()
    hashes = set()
    for entry in manifest.exports:
        key = (entry.season, entry.board, entry.position)
        if key in scopes or entry.sha256 in hashes:
            raise ValueError('overlapping exports')
        scopes.add(key)
        hashes.add(entry.sha256)
    return manifest


def _workload(text, unit):
    if not text:
        return None
    if unit == 'baseball_innings':
        # 4.2 means fourteen outs only under explicit baseball notation.
        match = re.fullmatch(r'([0-9]{1,5})(?:\.([012]))?', text)
        if match:
            return int(match[1]) * 3 + int(match[2] or '0')
    elif re.fullmatch(r'[0-9]{1,7}', text):
        return int(text)
    raise ValueError('invalid exposure')


def _rows(entry, data):
    if entry.board not in _BOARDS or sha256(data).hexdigest() != entry.sha256:
        raise ValueError('unknown leaderboard or checksum mismatch')
    suffix, start, positions, allowed, workloads = _BOARDS[entry.board]
    day = date.fromisoformat(entry.through_date)
    acquired = datetime.fromisoformat(entry.acquired)
    if (entry.source != 'https://baseballsavant.mlb.com/leaderboard/' + suffix
            or entry.game_type != 'R' or entry.position not in positions or entry.season < start
            or day.year != entry.season or not acquired.tzinfo or acquired.date() < day):
        raise ValueError('invalid export scope, vintage or source')
    columns = entry.columns
    metrics = sorted(allowed.intersection(columns))
    exposure = entry.opportunity_unit
    if ('player_id' not in columns or not metrics or
            columns.keys() - allowed - {'player_id', 'season', 'opportunities'} or
            len(set(columns.values())) != len(columns) or
            (exposure not in workloads if 'opportunities' in columns else exposure is not None)):
        raise ValueError('unsupported metric, identity or workload mapping')
    reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
    header = reader.fieldnames
    if (not header or len(header) > 256 or len(set(header)) != len(header) or not all(header)
            or not set(columns.values()) <= set(header)):
        raise ValueError('missing or ambiguous export header')
    summaries = set(entry.summary_rows)
    players = set()
    for i, row in enumerate(reader, 1):
        if None in row or None in row.values() or i > 10000:
            raise ValueError('ragged or oversized export')
        raw_id = row[columns['player_id']]
        if not raw_id and i in summaries:
            summaries.remove(i)
            continue
        if (not re.fullmatch('[1-9][0-9]{0,8}', raw_id) or raw_id in players or
                'season' in columns and row[columns['season']] != str(entry.season)):
            raise ValueError('expected one line per MLBAM ID at the reviewed scope')
        players.add(raw_id)
        chances = _workload(row[columns['opportunities']], exposure) if exposure else None
        for metric in metrics:
            text = row[columns[metric]]
            if text and not re.fullmatch(r'[+-]?(?:[0-9]{1,6}(?:\.[0-9]+)?|\.[0-9]+)', text):
                raise ValueError('expected cumulative numeric measure or blank')
            yield dict(season=entry.season, game_type=entry.game_type, player_id=int(raw_id),
                       position=entry.position, board=entry.board, metric=metric, through_date=day,
                       qualifier=entry.qualifier, value=float(text) if text else None,
                       unit=_UNITS.get(metric, 'runs'), opportunities=chances,
                       opportunity_unit='defensive_outs' if exposure == 'baseball_innings' else exposure)
    if not players or summaries:
        raise ValueError('empty player scope or incorrect summary row list')


def _table(manifest, seal, root, year):
    rows = []
    for entry in manifest.exports:
        if entry.season == year:
            raw = _read(root / 'objects' / (entry.sha256 + '.csv'), 8_000_000)
            rows.extend(_rows(entry, raw))
            if len(rows) > 250_000:
                raise ValueError('oversized season')
    if not rows:
        raise ValueError('no reviewed exports for year')
    return pa.Table.from_pylist(rows, schema=SAVANT_SCHEMA).replace_schema_metadata(
        {b'savant_input': seal, b'savant_version': b'1'})


def _years(manifest):
    return sorted({entry.season for entry in manifest.exports})


def stage(path: Path, out: Path):
    """Seal a new private bundle. Includes original bytes and exact operator manifest."""
    raw = _read(path, 512_000)
    manifest = _manifest(raw)
    seal = sha256(raw).hexdigest().encode()
    out.mkdir(mode=0o700)
    for entry in manifest.exports:
        data = _read(path.parent / entry.file, 8_000_000)
        if sha256(data).hexdigest() != entry.sha256:
            raise ValueError('CSV checksum mismatch')
        write_atomic(out / 'objects' / (entry.sha256 + '.csv'), data)
    write_atomic(out / 'manifest.json', raw)
    for year in _years(manifest):
        table = _table(manifest, seal, out, year)
        buf = io.BytesIO()
        pq.write_table(table, buf, compression='zstd')
        write_atomic(out / f'savant_defense_{year}.parquet', buf.getvalue())
    write_atomic(out / 'READY', seal)


def _load(root):
    raw = _read(root / 'manifest.json', 512_000)
    seal = sha256(raw).hexdigest().encode()
    if _read(root / 'READY', 64) != seal:
        raise ValueError('bad Savant bundle seal')
    manifest = _manifest(raw)
    expected = {f'savant_defense_{year}.parquet' for year in _years(manifest)}
    if (root.is_symlink() or (root / 'objects').is_symlink()
            or {p.name for p in root.glob('*.parquet')} != expected):
        raise ValueError('incomplete or unexpected Savant partitions')
    return manifest, seal


def _verify(root, year, manifest, seal):
    table = _table(manifest, seal, root, year)
    stored = _read(root / f'savant_defense_{year}.parquet', 32_000_000)
    with pq.ParquetFile(pa.BufferReader(stored)) as part:
        if (part.metadata.num_rows != len(table)
                or not table.equals(part.read(use_threads=False), check_metadata=True)):
            raise ValueError('projection differs from reviewed exports')
    return table


def serving_table(root: Path, year: int) -> pa.Table:
    """Edition builder only. Local import permission alone never enables model use."""
    manifest, seal = _load(root)
    if not manifest.research_and_existing_authorized:
        raise ValueError('missing explicit model processing authorization')
    table = _verify(root, year, manifest, seal)
    return table.replace_schema_metadata(table.schema.metadata | {b'savant_processors': b'existing+research'})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    build = sub.add_parser('import')
    build.add_argument('--manifest', required=True, type=Path)
    build.add_argument('--out', required=True, type=Path)
    sub.add_parser('verify').add_argument('out', type=Path)
    args = parser.parse_args(argv)
    if args.action == 'import':
        stage(args.manifest, args.out)
    manifest, seal = _load(args.out)
    for year in _years(manifest):
        table = _verify(args.out, year, manifest, seal)
        print(encode(dict(season=year, rows=len(table), missing_values=table['value'].null_count,
                          missing_exposures=table['opportunities'].null_count,
                          input_sha256=seal.decode())).decode())


if __name__ == '__main__':
    main()
