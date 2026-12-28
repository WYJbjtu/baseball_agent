"""Optional local identity directory, never a SQL relation or a roster."""
import csv
from hashlib import sha256
import io
import json
import os
from zipfile import ZipFile

from .domain import normal

CREDIT = ('Chadwick Baseball Bureau Persons Register https://github.com/chadwickbureau/register '
          '(ODC-By 1.0 https://opendatacommons.org/licenses/by/1-0/)')


def columns(register, fields):
    """Pinned Chadwick public release. Never extract archive paths to disk."""
    if register.stat().st_size>64*1024**2: raise ValueError('oversized register')
    with ZipFile(register) as z:
        names=z.namelist()
        if (len(names)>100 or len(set(names))!=len(names)
                or sum(m.file_size for m in z.infolist())>256*1024**2):
            raise ValueError('invalid register archive')
        roots={name.split('/')[0] for name in names if name.endswith('/data/people-0.csv')}
        if len(roots)!=1: raise ValueError('expected one Chadwick release')
        root=roots.pop()
        for shard in '0123456789abcdef':
            with z.open(f'{root}/data/people-{shard}.csv') as src:
                rows=csv.reader(io.TextIOWrapper(src,encoding='utf-8-sig',newline=''),strict=True)
                header=next(rows,[])
                if len(set(header))!=len(header): raise ValueError('ambiguous register header')
                indices=[header.index(k) for k in fields]
                for row in rows:
                    if len(row)!=len(header): raise ValueError('ragged register row')
                    yield tuple(row[k] for k in indices)


def project(register, pin, root, years, *, fielding=False):
    import pyarrow.parquet as pq
    from .foundation_store import digest, encode, write_atomic
    ids=set()
    for year in years:
        with pq.ParquetFile(root/f'player_seasons_{year}.parquet') as source:
            ids.update(source.read(columns=['player_id'])['player_id'].to_pylist())
        if fielding:
            with pq.ParquetFile(root/f'fielding_{year}.parquet') as source:
                ids.update(source.read(columns=['player_id'])['player_id'].drop_null().to_pylist())
    candidates={}
    for key,first,last,suffix in columns(register,('key_mlbam','name_first','name_last','name_suffix')):
        if not key or (pid:=int(key)) not in ids:continue
        name=f'{first} {last}'
        if suffix in ('Jr.','Sr.','II','III','IV'):name+=' '+suffix
        # Duplicate or damaged register identities are not usable lookup keys.
        if pid in candidates or not first or not last or not name.isprintable() or len(name)>70:
            name=None
        candidates[pid]=name
    if digest(register)!=pin: raise ValueError('register changed during build')
    names=sorted((k,v) for k,v in candidates.items() if v)
    if not 0<len(names)<=20000: raise ValueError('invalid directory size')
    data=encode(dict(credit=CREDIT,register=pin,players=names))
    if len(data)>2_000_000: raise ValueError('oversized directory')
    write_atomic(root/'directory.json',data)
    return len(ids),len(names)


def enabled(run):
    from .providers import common
    if common():return False
    from .foundation_reader import logs_allowed
    return (os.getenv('BASEBALL_FOUNDATION_NAMES')=='1' and
            (not run.context.local_material_excluded or run.context.named_logs and logs_allowed(run))
            and run.context.publisher_scope is None and not run.required_publishers and not run.context.verify_prior
            and not run.context.required_collection and not run.strict_campaign and run.rag_campaign is None)


def directory(root,run):
    if not root or not enabled(run):return {}
    from .foundation_reader import catalog, read_at
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        try:index=catalog(fd)
        except FileNotFoundError:return {}
        if not index.get('directory'):return {}
        data=read_at(fd,'directory.json',2_000_000)
        if sha256(data).hexdigest()!=index['directory']:raise ValueError('unverified directory')
        names=json.loads(data)
        if names['credit']!=CREDIT or len(names['players'])>20000:raise ValueError('invalid register directory')
        return dict(names['players'])
    finally:os.close(fd)


def lookup(names,query):
    target=normal(query)
    return {pid:name for pid,name in names.items() if target in (normal(name),str(pid))}
