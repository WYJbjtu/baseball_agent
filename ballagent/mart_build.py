"""Deterministic, offline annual builds on immutable local sources."""
from contextlib import closing
from datetime import datetime, UTC
from hashlib import sha256
import json
import os
from tempfile import TemporaryDirectory
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from . import (foundation as base, foundation_fielding as defense, foundation_logs,
               foundation_names, foundation_store as raw, mart_identity, mart_schema as contract)
from .foundation_catalog import DERIVED
from .retrosheet import CREDIT


def read(path):
    return json.loads(path.read_bytes())


def hashed(value):
    return sha256(raw.encode(value)).hexdigest()


def log(**event):
    print(json.dumps(event, sort_keys=True), flush=True)


def snapshot(store, archives, register, years):
    years = list(years)
    return dict(selection={str(y): rows for y, rows in raw.selection(store, years).items()},
                register=raw.digest(register), process=base.PROCESS,
                archives={str(y):raw.digest(archives/f'{y}csvs.zip') for y in years})


def changes(previous, snap):
    plan = read(previous/'selection.json') if previous else {}
    if plan.get('defense', {}).get('inputs', {}).get('savant_defense'):
        raise ValueError('supply a separately reviewed advanced-data extension')
    if plan.get('selection', {}).keys() - snap['selection'].keys():
        raise ValueError('refusing to drop seasons from the base')
    for y, days in snap['selection'].items():
        old = read(previous/f'{y}.json') if y in plan.get('selection', {}) else {}
        pitch = hashed([base.PROCESS, days]) != old.get('partition')
        linked = (pitch or not old.get('fielding') or snap['register'] != plan.get('register')
                  or snap['archives'][y] != old['logs']['zip_sha256'])
        yield y, old, pitch, linked


def link(previous, root, report, name, y):
    filename = base.filename(name, y)
    if raw.digest(previous/filename) != report['files'][filename]:
        raise ValueError('partition changed before reuse')
    # Both edition paths are immutable. Never open a linked path for writing.
    os.link(previous/filename, root/filename)


def detailed(root, previous, snap, sources):
    store, archives, register = sources
    reports, logs, pins = {}, {}, {}
    for y, old, pitch, linked in changes(previous, snap):
        days = snap['selection'][y]
        part = hashed([base.PROCESS, days])
        log(season=y, rebuild_pitches=pitch, rebuild_links=linked)
        if pitch:
            report = base.build_year(store, root, int(y), days, part)
        else:
            for name in ('pitches', *DERIVED):
                link(previous, root, old, name, y)
            report = {k:v for k,v in old.items() if k not in (
                'partition','files','logs','fielding','identity_digest',*contract.FIELDS)}
        report['partition'] = part
        if linked:
            with TemporaryDirectory(dir=root) as tmp:
                path = Path(tmp)/base.filename('logs', y)
                foundation_logs.build_logs(int(y), root/base.filename('pitches',y),
                                           archives/f'{y}csvs.zip', register, path)
                logs[y] = raw.digest(path)
                report['logs'] = base.attach_logs(path, root, int(y), part, logs[y])
            table = defense.annual_table(root, archives, y, report)
            meta = table.schema.metadata | {b'foundation':base.FORMAT.encode(), b'relation':b'fielding',
                                            b'partition':part.encode()}
            pq.write_table(table.replace_schema_metadata(meta), root/base.filename('fielding',y), compression='zstd')
            report['fielding'] = {'rows':len(table)}
        else:
            for name in ('logs', 'fielding'):
                link(previous, root, old, name, y)
                report[name] = old[name]
            logs[y] = pq.read_metadata(root/base.filename('logs',y)).metadata[b'log_input'].decode()
        if report['logs']['zip_sha256'] != snap['archives'][y]:
            raise ValueError('archive revision changed')
        pins[y] = defense.fielding_input(report)
        report['files'] = base.file_manifest(root,y,True,['fielding'])
        reports[y] = report
    foundation_names.project(register, snap['register'], root, reports, fielding=True)
    plan = {k:snap[k] for k in ('selection','register','process')}
    plan.update(logs=True, log_inputs=logs, defense=dict(version=defense.VERSION,
                base=hashed(reports), inputs={'fielding':pins}, fielding_names=True))
    return reports, plan


def database():
    return duckdb.connect(config={'threads':1, 'memory_limit':'1536MB', 'max_temp_directory_size':'0B'})


def materialize(root, y, report, name, table, pin):
    schema = contract.schema(name)
    if set(table.column_names) != set(schema.names):
        raise ValueError(f'{name} projection drift: {set(table.column_names)^set(schema.names)}')
    table = table.select(schema.names).cast(schema, safe=True)
    span = pq.read_metadata(root/base.filename('logs',y)).metadata
    meta = dict(credit=CREDIT, register=foundation_names.CREDIT, foundation=base.FORMAT,
                relation=name, partition=report['partition'], mart_input=pin,
                first=span[b'first'], last=span[b'last'])
    filename = base.filename(name,y)
    pq.write_table(table.replace_schema_metadata(meta),root/filename,compression='zstd')
    report['files'][filename] = raw.digest(root/filename)
    report[name] = dict(rows=len(table), bytes=(root/filename).stat().st_size)


def curate(root, reports, plan, previous, archives, register):
    from . import mart_sql
    old = read(previous/'selection.json').get('mart', {}).get('inputs', {}) if previous else {}
    inputs = {name:{} for name in contract.FIELDS}
    for y, identities in mart_identity.project(root, reports, archives, register):
        report = reports[y]
        report['identity_digest'] = hashed(identities)
        prior = read(previous/f'{y}.json') if previous and (previous/f'{y}.json').exists() else {}
        rebuild = []
        for name in inputs:
            pin = inputs[name][y] = contract.pin(report, name)
            if old.get(name, {}).get(y) == pin:
                link(previous, root, prior, name, y)
                filename = base.filename(name,y)
                report['files'][filename] = prior['files'][filename]
                report[name] = prior[name]
            else:
                rebuild.append(name)
        log(season=y, materializing=rebuild)
        if mart_identity.NAME in rebuild:
            name = mart_identity.NAME
            table = pa.Table.from_pylist(identities, schema=contract.schema(name))
            materialize(root,y,report,name,table,inputs[name][y])
            rebuild.remove(name)
        if rebuild:
            with closing(database()) as db:
                for name in ('logs','fielding'):
                    db.read_parquet(str(root/base.filename(name,y))).create_view(name)
                mart_sql.tables(db,int(y),archives/f'{y}csvs.zip')
                for name in rebuild:
                    table = db.sql(f'SELECT * FROM {name} ORDER BY {contract.ORDER[name]}').to_arrow_table()
                    materialize(root,y,report,name,table,inputs[name][y])
        raw.write_atomic(root/f'{y}.json',raw.encode(report))
    plan['mart'] = dict(version=contract.VERSION, schema=contract.SCHEMA, inputs=inputs)


def build(out, previous, sources, years, *, full=False):
    store, archives, register = sources
    years = list(years)
    if previous:
        base.verify(previous)
    snap = snapshot(*sources, years)
    if out.exists():
        seal = base.verify(out, store, archives=archives, register=register)
        plan = read(out/'selection.json')
        if plan.get('mart') and all(plan[k]==snap[k] for k in ('selection','process','register')):
            return seal
        raise ValueError('destination already in use by a different snapshot')
    with TemporaryDirectory(dir=out.parent, prefix='.mart-') as tmp:
        root = Path(tmp)
        reports, plan = detailed(root, previous, snap, sources)
        curate(root, reports, plan, None if full else previous, archives, register)
        plan['mart']['built_utc'] = datetime.now(UTC).isoformat()
        if snapshot(*sources, years)!=snap:
            raise ValueError('input selection changed during build')
        raw.write_atomic(root/'selection.json',raw.encode(plan))
        data = base.checked_catalog(root)
        raw.write_atomic(root/'catalog.json',data)
        raw.write_atomic(root/'READY',sha256(data).hexdigest().encode())
        seal = base.verify(root, store, archives=archives, register=register)
        if out.exists():
            raise FileExistsError(out)
        root.rename(out)
    return seal
