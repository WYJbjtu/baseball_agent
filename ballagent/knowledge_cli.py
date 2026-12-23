"""Operator commands; no URL, SQL, pickle or remote model loader."""
import json
from pathlib import Path
from .knowledge import Knowledge,database

def parser(subs):
    p=subs.add_parser('knowledge',help='local corpus management and retrieval (no web/model calls)');p.add_argument('--db',type=Path);s=p.add_subparsers(dest='operation',required=True)
    for cmd in ('build','update','reindex'):
        t=s.add_parser(cmd,help='build from approved inputs; existing revisions survive');t.add_argument('--archive',type=Path);t.add_argument('--legacy-players',type=Path);t.add_argument('--daily-cache',type=Path)
    for cmd in ('audit','status','coverage'):s.add_parser(cmd)
    t=s.add_parser('season',help='apply reviewed Wiki season and reference updates to an existing edition');t.add_argument('year',help='YYYY, reference, or all')
    t=s.add_parser('methods',help='search the packaged analytical playbook (guidance, not evidence)');t.add_argument('query')
    t=s.add_parser('snapshots',help='list generations or inspect a saved manifest and revision set');t.add_argument('generation',type=int,nargs='?')
    t=s.add_parser('restore',help='republish a retained generation without deleting newer revisions');t.add_argument('generation',type=int)
    t=s.add_parser('inspect');t.add_argument('ref');t=s.add_parser('resolve');t.add_argument('name');t.add_argument('--year',type=int)
    t=s.add_parser('search');t.add_argument('query');t.add_argument('-k',type=int,default=5);t.add_argument('--collection');t.add_argument('--source');t.add_argument('--year',type=int);t.add_argument('--as-of');t.add_argument('--entity',type=int);t.add_argument('--club',help='tagged Wiki club code, e.g. LAD');t.add_argument('--metric');t.add_argument('--mode',choices=['structured','lexical','dense','hybrid'],default='hybrid')

def execute(a):
    import sqlite3
    from . import knowledge_build
    k=Knowledge(a.db or database());op=a.operation
    try:
        if op in ('build','update','reindex'):
            if k.path.exists() and k.status()['partitions'] and not a.archive:raise ValueError('supply the archive explicitly; refusing accidental downgrade to notes only')
            val=knowledge_build.build(k.path,a.archive,a.legacy_players,force=op=='reindex',daily=a.daily_cache)
        elif op=='season':val=knowledge_build.season(k.path,None if a.year=='all' else a.year)
        elif op=='snapshots':val=k.snapshots(a.generation)
        elif op=='restore':val=knowledge_build.restore(k.path,a.generation)
        elif op=='methods':
            from .knowledge_query import methods
            edition,hits=methods(a.query,limit=3)
            val={'edition':edition,'guidance_not_evidence':[{k:r[k] for k in ('id','title','direction','method','check','meaning')} for r in hits]}
        elif op=='coverage':val=k.coverage()
        elif op=='audit':val=knowledge_build.audit(k.path)
        elif op=='status':val=k.status()
        elif op=='resolve':val=k.resolve(a.name,a.year)
        elif op=='inspect':val=k.inspect(a.ref)
        else:
            d={};rows=k.search(a.query,a.k,diagnostics=d,**{n:getattr(a,n) for n in ['collection','source','year','as_of','entity','club','metric','mode']});val={'diagnostics':d,'hits':rows}
        print(json.dumps(val,ensure_ascii=False,indent=2))
    except (OSError,sqlite3.Error,ValueError,ImportError,KeyError,TypeError,IndexError) as exc:raise SystemExit(f'Knowledge {op} unavailable: {exc}') from None
