"""Bounded lookups on packaged Retrosheet Daily Logs, not a live roster service.

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""
from hashlib import sha256
import json
import os
from pathlib import Path

from . import teams
from .domain import normal
from .runtime import Document

CREDIT=('The information used here was obtained free of charge from and is copyrighted by Retrosheet. '
        'Interested parties may contact Retrosheet at "www.retrosheet.org".')
HOST='www.retrosheet.org'
SOURCE=f'https://{HOST}/downloads/csvdownloads.html'
EDITIONS={2017:'62214f03bc973c82611a0584c61f669ffa82395ce74f0590335c53308d7bb2cf',
          2023:'34a5403f67440a91df0771736191d1c6ad4482eb97fe5e3c29bd22888a431851',
          2026:'5ddde8def8f7b0751b2ff666baaa7ed857315fd36c232350b1cde31b0a85d588'}
# Only for the covered seasons; preserve the actual source's codes in results.
CODES={'LAA':'ANA','CHC':'CHN','CWS':'CHA','KC':'KCA','LAD':'LAN','NYY':'NYA','NYM':'NYN',
       'SD':'SDN','SF':'SFN','STL':'SLN','TB':'TBA','WSH':'WAS'}
# The linked edition uses Savant keys for team/opponent even for older
# Oakland games, while preserving the original codes in retro_* fields.
LOG_CLUBS={v:k for k,v in CODES.items()} | {'ARI':'AZ','OAK':'ATH'}


def available(run,*,fielding=False,curated=False):
    from .mart_schema import FIELDS
    permitted = FIELDS if curated else ('fielding' if fielding else 'logs',)
    return (run.product_meter is not None and not run.strict_campaign and run.rag_campaign is None and not run.context.exclude_logs
            and os.getenv('BASEBALL_WEB_ENABLED')=='1' and os.getenv('BASEBALL_RETROSHEET','1')=='1'
            and run.context.local_source in (None,*permitted) and not run.context.required_collection and not run.context.verify_prior and not run.required_publishers
            and not any(t in run.web_closed for t in (HOST,'retrosheet'))
            and (run.context.publisher_scope is None or HOST in run.context.publisher_scope))


def channel(run):
    if not available(run):return {}
    return {'retrosheet':{'seasons':list(EDITIONS),'scope':'Packaged Daily Logs: MLB games, participants, pitching and affiliations via appearances. No live, transaction, active roster or market status.'}}


def edition(season):
    import pyarrow as pa
    import pyarrow.parquet as pq
    data=(Path(__file__).with_name('retrosheet_data')/f'{season}.parquet').read_bytes()
    if sha256(data).hexdigest()!=EDITIONS[season]:raise ValueError('edition mismatch')
    return pq.ParquetFile(pa.BufferReader(data)).read(use_threads=False)


def select(a):
    import pyarrow as pa
    import pyarrow.compute as pc
    table=edition(a.season)
    version=table.schema.metadata[b'zip_sha256'].decode()
    if a.team:
        clubs=teams.candidates(a.team)
        code=clubs[0]['abbreviation'] if len(clubs)==1 else a.team.upper()
        if code=='ATH' and a.season<2025:code='OAK'
        table=table.filter(pc.equal(table['team'],CODES.get(code,code)))
    if a.date:table=table.filter(pc.equal(table['date'],a.date))
    if a.competition=='postseason':table=table.filter(pc.not_equal(table['competition'],'regular'))
    elif a.competition:table=table.filter(pc.equal(table['competition'],a.competition))
    if a.player:
        name=normal(a.player)
        names=[n for n in pc.unique(table['player']).to_pylist() if name in (normal(n),normal(n.split()[-1]))]
        table=table.filter(pc.or_(pc.is_in(table['player'],value_set=pa.array(names,type=pa.string())),pc.equal(table['retro_id'],name)))
    if a.record=='pitching':
        table=table.filter(pc.is_valid(table['pitcher_order'])).sort_by([(k,'ascending') for k in ('date','gid','team','pitcher_order')])
    elif a.record=='games':
        table=table.select(['gid','date','competition','team','opponent','runs','against']).group_by('gid',use_threads=False).aggregate(
            [(k,'first') for k in ('date','competition','team','opponent','runs','against')])
        table=table.rename_columns([k.removesuffix('_first') for k in table.column_names])
    elif a.record=='affiliations':
        table=table.group_by(['retro_id','player','team','competition'],use_threads=False).aggregate(
            [('date','min'),('date','max'),('gid','count_distinct'),('pitcher_order','count')])
        table=table.rename_columns(['retro_id','player','team','competition','first_game','last_game','games','pitched'])
    if len(table)>1000:return None,version
    return table.to_pylist(),version


def blocks(rows):
    # Each window item covers complete native rows, not an authored conclusion.
    groups=[];lines=[]
    for i,row in enumerate(rows):
        text=', '.join(f'{k}={v}' for k,v in row.items() if v is not None)
        if not lines or len(lines[-1])+len(text)>610:
            lines.append(f'{i+1}/{len(rows)}: '+text);groups.append([row])
        else:
            lines[-1]+=f'; {i+1}: '+text;groups[-1].append(row)
    return lines,groups


def lookup(run,a):
    if not available(run):return None,'Retrosheet outside source scope'
    if a.season not in EDITIONS:return None,'select a listed Retrosheet season'
    run.acquire()
    try:rows,version=select(a)
    except (ValueError,KeyError,OSError):return None,'Retrosheet edition unavailable'
    if rows is None:return None,'over 1000 records; narrow the team, date, player or competition'
    if not rows:return None,'no matching appearance records; check date, name and team code (not proof of absence)'
    digest=sha256(json.dumps([version,a.record,rows],sort_keys=True).encode()).hexdigest()
    key='retrosheet:'+digest
    if key not in run.documents:
        if len(run.documents)>=(144 if run.limits.profile=='local' else 16):return None,'document catalog full'
        url=f'https://{HOST}/downloads/{a.season}/{a.season}csvs.zip'
        label=f'Retrosheet {a.season} {a.record} · {len(rows)} rows ({digest[:12]}) · ZIP SHA256 {version[:12]} · historical appearances only'
        lines,groups=blocks(rows)
        run.documents[key]=Document(label,url,lines,fetched_from=SOURCE,records=groups)
    ref=list(run.documents).index(key)
    run.event('structured_read',index=ref,url=run.documents[key].url,season=a.season,record=a.record,rows=len(rows),digest=digest,zip_sha256=version)
    return ref,None


def inputs(run,passages):
    """Only the actual kept rows (and, for dependent work, only approved refs)."""
    if not available(run):return
    passages=list(passages)
    from .providers import shared, processing
    for doc in run.documents.values():
        if not doc.records:continue
        selected={p.paragraph:i for i,p in passages if p.fetched_from==SOURCE and doc.contains(p)}
        if not selected:continue
        refs=[f'p{selected[j]}' for j in sorted(selected)]
        if any(t['source']=='Retrosheet' and t['inputs']==refs for t in run.tables.values()):continue
        rows=[r for j in sorted(selected) for r in doc.records[j]]
        ref=f't{len(run.tables)}';method='Selected appearance records only: '+doc.title
        run.tables[ref]={'source':'Retrosheet','columns':list(rows[0]),'rows':[list(r.values()) for r in rows],
                         'years':[int(doc.url.split('/')[-2])],'inputs':refs,'code':method,'executed':method,
                         'digest':sha256(json.dumps([doc.url,rows]).encode()).hexdigest(),
                         'version':{'source':doc.url,'credit':CREDIT,'selection':'retained rows only; Retro IDs are not MLBAM'}}
        if shared():run.tables[ref]['version']['processing']=processing()
        run.acquired(ref,'structured research input')
