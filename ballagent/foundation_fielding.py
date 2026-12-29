"""Extend a verified private edition from its original Daily Logs ZIPs, offline.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq

from . import foundation, foundation_logs as logs, foundation_store as raw
from .foundation_catalog import FIELDING_TOTALS, POSITIONS, RELATIONS
from .retrosheet import CREDIT

VERSION = 'fielding-1'
CREDITS = 'd_ifouts d_po d_a d_e d_dp d_tp d_pb d_wp d_sb d_cs'.split()
KEYS = RELATIONS['fielding'][:8]
SCHEMA = pa.schema([
    *(logs.LOG_SCHEMA.field(k) for k in KEYS),
    pa.field('position',pa.string(),False),
    pa.field('position_number',pa.int16(),False),
    pa.field('position_order',pa.int16(),False),
    pa.field('started',pa.bool_(),False),
    pa.field('reported_start',pa.bool_(),True),
    *(pa.field(k,pa.int16(),True) for k in FIELDING_TOTALS)
])


def _number(value):
    if value == '':return None
    if not value.isascii() or not value.isdecimal() or int(value)>32767:
        raise ValueError('invalid fielding credit')
    return int(value)


def project(archive,year,participants):
    """Use only the sealed logs bridge. No inference from a batting slot or first play."""
    if (len(archive.namelist())!=len(set(archive.namelist())) or len(archive.namelist())>20
            or sum(m.file_size for m in archive.infolist())>512*1024**2):
        raise ValueError('invalid Daily Logs archive')
    info={g['gid']:g for g in logs._records(archive,year,'gameinfo')}
    games={gid:logs._context(g,year) for gid,g in info.items()}
    bridge={}
    pitching=Counter()
    for r in participants.select([*KEYS,'outs','is_starter']).to_pylist():
        key=r['gid'],r['retro_team'],r['retro_id']
        if key in bridge or games[key[0]][:2]!=(r['game_date'],r['game_type']):
            raise ValueError('ambiguous participant')
        pitching[key[:2]]+=r['outs'] or 0
        bridge[key]=r
    starters={}
    for t in logs._records(archive,year,'teamstats'):
        side=t['gid'],t['team']
        ids=[t[f'start_f{i}'] for i in range(1,10)]
        if side in starters or len(set(ids))!=9 or any((*side,p) not in bridge for p in ids):
            raise ValueError('invalid team starting assignments')
        starters[side]=ids
    if set(starters)!=set(pitching) or len(starters)!=2*len(info):
        raise ValueError('missing team fielding records')

    seen=set()
    orders=defaultdict(list)
    outs=Counter()
    rows=[]
    for f in logs._records(archive,year,'fielding'):
        key=logs._key(f,info)
        side=key[:2]
        pos,seq=_number(f['d_pos']),_number(f['d_seq'])
        if key not in bridge or pos not in range(1,10) or (*key,pos) in seen:
            raise ValueError('unknown or duplicate fielding assignment')
        seen.add((*key,pos))
        orders[key].append(seq)
        started=starters[side][pos-1]==key[-1]
        gs=_number(f['d_gs'])
        credits=[_number(f[k]) for k in CREDITS]
        if (gs not in (0,1,None) or not seq or credits[0] is None
                or pos!=2 and any(v is not None for v in credits[6:])):
            raise ValueError('unreviewed workload or catcher credit')
        link=bridge[key]
        if pos==1 and (credits[0]!=link['outs'] or started!=link['is_starter']):
            raise ValueError('pitcher credit mismatch')
        outs[side,pos]+=credits[0]
        rows.append({**{k:link[k] for k in KEYS},'position':POSITIONS[pos-1],
                     'position_number':pos,'position_order':seq,'started':started,
                     'reported_start':None if gs is None else bool(gs),
                     **dict(zip(FIELDING_TOTALS,credits,strict=True))})
    if (not rows or not logs._consecutive(orders)
            or any((*side,p,i) not in seen or outs[side,i]!=pitching[side]
                   for side,ids in starters.items() for i,p in enumerate(ids,1))
            or any((*key,1) not in seen for key,r in bridge.items() if r['outs'] is not None)):
        raise ValueError('incomplete positions or inconsistent defensive outs')
    return pa.Table.from_pylist(rows,schema=SCHEMA)


def fielding_input(manifest):
    return sha256(raw.encode([VERSION,manifest['logs'],manifest['partition']])).hexdigest()


def annual_table(dest,archives,year,report):
    path=archives/f'{year}csvs.zip'
    with ZipFile(path) as archive:
        participants=pq.read_table(dest/f'logs_{year}.parquet')
        data=project(archive,int(year),participants)
    if raw.digest(path)!=report['logs']['zip_sha256']:raise ValueError('changed source')
    return data.replace_schema_metadata({
        'credit':CREDIT,'source':f'https://www.retrosheet.org/downloads/{year}/{year}csvs.zip',
        'first':participants.schema.metadata[b'first'],'last':participants.schema.metadata[b'last'],
        'version':VERSION,'fielding_input':fielding_input(report),
        'zip_sha256':report['logs']['zip_sha256'],'register_sha256':report['logs']['register_sha256']})


def extend(base,archives,out,*,savant=None,register=None):
    """Copy the seven immutable inputs without relinking or decoding pitch rows."""
    if out.exists() or out.is_symlink():raise FileExistsError(out)
    base_seal=foundation.verify(base,archives=archives,register=register)
    plan=json.loads((base/'selection.json').read_bytes())
    if not plan['logs'] or 'defense' in plan:raise ValueError('expected a linked base edition')
    inputs={'fielding':{}}
    if savant:
        from .savant_defense import serving_table
        advanced={p.stem.split('_')[-1] for p in savant.glob('savant_defense_*.parquet')}
        if not advanced or not advanced<=plan['selection'].keys():raise ValueError('invalid Savant years')
        inputs['savant_defense']={}
    with TemporaryDirectory(dir=out.parent,prefix='.fielding-') as d:
        dest=Path(d)
        if register and not plan.get('register'):raise ValueError('no sealed base directory')
        if not register and plan.get('register'):shutil.copyfile(base/'directory.json',dest/'directory.json')
        for year in plan['selection']:
            report=json.loads((base/f'{year}.json').read_bytes())
            for name in report['files']:shutil.copyfile(base/name,dest/name)
            records={'fielding':annual_table(dest,archives,year,report)}
            if savant and year in advanced:records['savant_defense']=serving_table(savant,int(year))
            for name,table in records.items():
                meta=table.schema.metadata
                pin=meta[b'fielding_input' if name=='fielding' else b'savant_input'].decode()
                inputs[name][year]=pin
                filename=foundation.filename(name,year)
                stamp={b'partition':report['partition'].encode(),b'relation':name.encode(),
                       b'foundation':foundation.FORMAT.encode()}
                pq.write_table(table.replace_schema_metadata(meta|stamp),dest/filename,compression='zstd')
                report['files'][filename]=raw.digest(dest/filename)
                report[name]={'rows':len(table)}
            raw.write_atomic(dest/f'{year}.json',raw.encode(report))
        if register:
            from .foundation_names import project as project_names
            project_names(register,plan['register'],dest,plan['selection'],fielding=True)
        plan['defense']=dict(version=VERSION,base=base_seal,inputs=inputs,fielding_names=bool(register))
        raw.write_atomic(dest/'selection.json',raw.encode(plan))
        data=foundation.checked_catalog(dest)
        raw.write_atomic(dest/'catalog.json',data)
        raw.write_atomic(dest/'READY',sha256(data).hexdigest().encode())
        seal=foundation.verify(dest,archives=archives)
        if out.exists():raise FileExistsError(out)
        dest.rename(out)
        return seal


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ('base','archives','out','savant'):
        parser.add_argument('--'+arg,type=Path,required=arg!='savant')
    parser.add_argument('--register',type=Path,help='include defenders outside the pitch directory using the same pinned register')
    print(extend(**vars(parser.parse_args())))
