"""Local data maintenance. No acquisition, provider access or automatic activation."""
import argparse
from contextlib import closing, contextmanager
import fcntl
import os
from pathlib import Path
import re
import sys

from . import foundation, foundation_store as raw, mart_build as etl, mart_schema
from .mart_build import log, read


@contextmanager
def writer(directory):
    with (directory/'.mart.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def external(path):
    tree = Path(__file__).resolve().parents[1]
    if path.is_symlink() or path.resolve().is_relative_to(tree):
        raise ValueError('use immutable external storage without symlinks')
    return path.resolve()


def audit(root, sources):
    from .mart_check import check
    store, archives, register = sources
    seal = foundation.verify(root, store, archives=archives, register=register)
    catalog = read(root/'catalog.json')
    if 'mart' not in catalog:
        raise ValueError('expected a materialized edition')
    years = catalog['partitions']
    directory = dict(read(root/'directory.json')['players'])
    from .foundation_names import columns
    # Reconcile both directions without assuming every native ID has a match.
    from collections import defaultdict
    retro, mlbam = defaultdict(set), defaultdict(set)
    for r, p in columns(register, ('key_retro', 'key_mlbam')):
        if p and r and int(p)>0:
            retro[r].add(int(p))
            mlbam[int(p)].add(r)
    with closing(etl.database()) as db:
        for y in years:
            for name, key in mart_schema.ORDER.items():
                path = root/foundation.filename(name,y)
                db.read_parquet(str(path)).create_view('verified',replace=True)
                nulls = ' OR '.join(f'{k} IS NULL' for k in key.split(','))
                if db.sql(f'''SELECT count(*) != count(DISTINCT ({key})) OR
                            count_if(season IS DISTINCT FROM {int(y)} OR {nulls})>0 FROM verified''').fetchone()[0]:
                    raise ValueError(f'{name} key or season mismatch')
            log(year=y, verified=check(root,int(y),archives/f'{y}csvs.zip'))
        db.read_parquet(str(root/'player_identities_*.parquet')).create_view('identities')
        if db.sql('''SELECT 1 FROM identities GROUP BY identity_key HAVING
                    min(season) IS DISTINCT FROM min(first_observed_season) OR max(season) IS DISTINCT FROM max(last_observed_season)
                    OR count(DISTINCT (player_id,retro_id,first_observed_season,last_observed_season)) != 1''').fetchone():
            raise ValueError('inconsistent identity period')
        for pid, rid, label in db.sql('SELECT DISTINCT player_id,retro_id,display_name FROM identities').fetchall():
            if pid and rid:
                if retro[rid]!={pid} or mlbam[pid]!={rid}:
                    raise ValueError('non-unique identity link')
            elif ((rid and len(retro[rid])==1 and mlbam[next(iter(retro[rid]))]=={rid})
                  or (pid and len(mlbam[pid])==1 and retro[next(iter(mlbam[pid]))]=={pid})):
                raise ValueError('missing unique identity link')
            if label != directory.get(pid):
                raise ValueError('unverified name')
    return seal


def pair(root, index):
    from . import knowledge, knowledge_build, data_dictionary
    knowledge_build.audit(index)
    dictionary = data_dictionary.verify(root,index)
    manifest = knowledge.Knowledge(index).status()
    return dict(edition=(root/'READY').read_text(), dictionary=dictionary,
                knowledge=manifest['fingerprint'], index_sha256=raw.digest(index))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['inspect','build','update','verify','index','activate','rollback'])
    parser.add_argument('--data', type=Path, required=True, help='private foundation directory')
    parser.add_argument('--release', required=True, help='immutable suffix for edition and knowledge files')
    parser.add_argument('--base', type=Path, help='sealed foundation to reuse on the same filesystem')
    parser.add_argument('--years', type=foundation.seasons, help='inclusive YYYY:YYYY, defaults to base seasons')
    parser.add_argument('--store', type=Path)
    parser.add_argument('--archives', type=Path)
    parser.add_argument('--register', type=Path)
    parser.add_argument('--index', type=Path, help='optional separate immutable knowledge path')
    args = parser.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,48}',args.release):
        parser.error('invalid release suffix')
    data = external(args.data)
    root = external(data/f'edition-{args.release}')
    index = external(args.index or data/f'knowledge-{args.release}.sqlite3')
    sources = (args.store or data/'raw', args.archives or data/'retro', args.register or data/'register.zip')
    previous = external(args.base) if args.base else None
    years = args.years or (sorted(map(int,read(previous/'catalog.json')['partitions'])) if previous else [])
    with writer(data):
        if args.action in ('inspect','build','update'):
            if not years or args.action=='update' and not previous:
                parser.error('provide --base or --years for initial construction, --base for updates')
            if args.action=='inspect':
                if previous:
                    foundation.verify(previous)
                snap = etl.snapshot(*sources, years)
                for y, old, pitch, linked in etl.changes(previous,snap):
                    log(year=y, days=len(snap['selection'][y]), archive=snap['archives'][y],
                        rebuild_pitches=pitch,rebuild_links=linked,
                        rebuild_credits=linked or 'club_seasons' not in old)
                log(register=snap['register'], schema=mart_schema.SCHEMA)
                return
            seal = etl.build(root,previous,sources,years,full=args.action=='build')
            log(edition=seal)
        elif args.action=='verify':
            log(verified=audit(root,sources))
            if index.exists():
                log(**pair(root,index))
        elif args.action=='index':
            from . import knowledge_build
            foundation.verify(root)
            if not index.exists():
                knowledge_build.build(index,root)
            log(**pair(root,index))
        else:
            from .mart_release import switch
            switch(root,index,sources,args.action=='rollback')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'Maintenance failed ({type(exc).__name__}): {exc}', file=sys.stderr)
        raise SystemExit(1) from exc
