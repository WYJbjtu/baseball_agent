"""Original editorial notes and reproducible projections of permitted local sources.
No downloader. No product answers, transcripts or registration inputs are sources.
"""
from collections import defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from .domain import EVENTS, MEASURES, normal

DATA=Path(__file__).with_name('knowledge_assets')
REVIEW='2026-12-01'
VERSION='editorial-1'
SAVANT='https://baseballsavant.mlb.com/csv-docs'
GLOSS='https://www.mlb.com/glossary/'
SOURCES={
 'editorial':('Baseball Agent editorial notes','Original bilingual definitions and source-linked historical fact notes; not publisher quotations.','project-authored; local indexing; do not reproduce third-party articles'),
 'contract':('Baseball Agent V2','Versioned statistical contracts, supported dimensions and local approximations.','project-authored runtime definitions'),
 'archive':('Operator Statcast Parquet archive / Baseball Savant fields','Check edition: legacy projection kept only located pitches and enriched game type by schedule/gamePk; foundation editions include untracked decisions and native game type. Observations, not a census.','local derived index only; no raw-data redistribution'),
 'daily':('Baseball Savant via operator pybaseball daily cache','Game-scoped pitcher/fielding club observed on nine sampled days; cross-checked against local archive.','local-only derived observations; no raw or index redistribution'),
 'pg':('Operator PostgreSQL catalog','Guarded, read-only information_schema snapshot of the two supported public relations; no table contents.','local metadata only'),
}

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def rec(id,collection,title,text,aliases,source,url,version=VERSION,years=(),people=(),**attrs):
    return dict(id=id,collection=collection,title=title,text=text,aliases=list(aliases),source=source,url=url,version=version,
                years=sorted(set(years)),people=[list(p) for p in people],attributes=attrs)


def authored():
    for row in json.loads((DATA/'notes.json').read_text()):
        yield rec(row['id'],row['collection'],row['title'],row['text'],row['aliases'],'editorial',row['url'],
                  years=row.get('years',[]),people=row.get('people',[]),**row.get('attributes',{}))
    metric_alias={'pitch_speed':['pitch velocity','release speed','球速','投球初速'], 'pitch_spin':['spin rate','spin','转速','轉速'], 'exit_velocity':['EV','batted ball speed','击球初速','擊球初速']}
    for key,(col,label,unit) in MEASURES.items():
        yield rec('metric:'+key,'metric',label, f'{label.capitalize()} is the sum of usable {col} measurements divided by their non-null count in the requested scope ({unit}). A missed measurement is not a zero. Do not average unweighted subgroup means.',[key,col,*metric_alias[key]],'contract',SAVANT,'domain-v1',
                  formula=f'SUM({col}) / COUNT({col})',numerator=f'SUM({col})',denominator=f'COUNT({col})',unit=unit,fields=[col],roles=['pitcher','batter'],aggregation='weighted mean over measured pitch rows',calculable=True,definition='local observed measure')
    translations={'hits':'安打','home_runs':'本垒打','singles':'一垒安打','doubles':'二垒安打','triples':'三垒安打','walks':'保送','strikeouts':'三振'}
    for key,values in EVENTS.items():
        yield rec('metric:'+key,'metric',f'Observed {key.replace("_"," ")}',f'Count matching pitch rows whose events field is one of {", ".join(values)}. The sample is all matching pitch rows, not plate appearances. A pitch-type filter refers to the terminal pitch row. Not an official season total.',[key,translations[key]],'contract','dataset:ballagent/domain.py#EVENTS','domain-v1',formula='COUNT_IF(events IN codes)',codes=list(values),numerator='matching event rows',denominator=None,unit='events',aggregation='count',fields=['events'],roles=['pitcher','batter'],calculable=True,definition='local observed count')
    for sid,(title,body,policy) in SOURCES.items():yield rec('source:'+sid,'source',title,body+' Use: '+policy+'.',[sid],sid,'dataset:source-registry#'+sid)
    for col,typ,table in json.loads((DATA/'pg_catalog.json').read_text()):
        yield rec(f'field:pg:{table}:{col}','schema',f'PostgreSQL {table}.{col}',f'The verified read-only catalog reports public.{table}.{col} as {typ}. Field presence establishes neither coverage nor permission to issue arbitrary queries.',[col,table+'.'+col],'pg',f'dataset:baseball_analytics/public.{table}#{col}','catalog-'+REVIEW,table=table,field=col,type=typ)


def directory_version(partitions):
    return hashlib.sha256(json.dumps(partitions,sort_keys=True).encode()).hexdigest()


def archive_records(root,manifest,counts):
    import duckdb
    from .archive import season_file
    c=duckdb.connect(':memory:');c.execute("SET threads=1");c.execute("SET memory_limit='256MB'");c.execute('SET max_temp_directory_size=\'256MB\'')
    ids=defaultdict(lambda:defaultdict(set));fields=defaultdict(list)
    from .foundation_catalog import NOTES, PITCHES
    semantics=json.loads((DATA/'fields.json').read_text())
    semantics.update({k:(v,semantics.get(k,('',[]))[1]) for k,v in NOTES.items()})
    try:
        for path in sorted(root.glob('mlb_statcast_????.parquet')):
            m=re.fullmatch(r'mlb_statcast_(\d{4})\.parquet',path.name)
            if not m or path.is_symlink() or not path.is_file() or path.stat().st_size>512*1024**2:raise ValueError('invalid archive partition')
            y=int(m[1]);v=sha(path)
            with season_file(root.absolute(),y) as (checked,_):
                manifest[path.name]={'sha256':v,'rows':checked.metadata.num_rows,'year':y}
                foundation=b'foundation' in (checked.schema_arrow.metadata or {})
                for field in checked.schema_arrow:
                    if not foundation or field.name in PITCHES:fields[(field.name,str(field.type))].append(y)
            # Scratch connection, only file argument controlled by operator; never pitch embeddings.
            c.read_parquet(str(path)).create_view('p',replace=True)
            for pid,name,year in c.execute('SELECT DISTINCT pitcher, player_name, year(game_date) FROM p').fetchall():
                if year!=y or not pid or pid<1 or not name or not name.isprintable() or len(name)>70:counts['invalid_identity']+=1;continue
                parts=name.split(', ');display=' '.join(reversed(parts)) if len(parts)==2 else name
                ids[pid][display].add(y)
            for code,lo,hi,n in c.execute('SELECT game_type,min(game_date)::DATE,max(game_date)::DATE,count(*) FROM p GROUP BY 1 ORDER BY 1').fetchall():
                if not code or not lo or lo.year!=y or hi.year!=y:counts['invalid_scope']+=1;continue
                yield rec(f'coverage:{y}:{code}','schema',f'{y} observed game_type {code}',f'{n:,} archive pitch rows are labeled {code} between {lo} and {hi} in the {y} partition. These are observed records, not a completeness claim.',[f'{y} coverage','game_type'],'archive',f'dataset:{path.name}#game_type={code}',v,[y],first_date=str(lo),last_date=str(hi),code=code,rows=n)
            rounds={'F':'Wild Card','D':'Division Series','L':'League Championship Series','W':'World Series'}
            for game,day,code,pid,name in c.execute("SELECT DISTINCT game_pk,game_date::DATE,game_type,pitcher,player_name FROM p WHERE game_type IN ('F','D','L','W') ORDER BY 1,4,5").fetchall():
                if not game or game<=0 or not day or day.year!=y or not pid or not name or len(name.split(', '))!=2:counts['invalid_participant']+=1;continue
                full=' '.join(reversed(name.split(', ')))
                yield rec(f'appearance:{game}:{pid}','history',f'{full} — {day} {rounds[code]}',f'The {y} archive records {full} (MLBAM {pid}) pitching in game {game} on {day}, classified as {rounds[code]} ({code}). This documents a pitching appearance, not a start, winning decision, team roster or final score.',[str(game),str(day),rounds[code]],'archive',f'dataset:{path.name}#game_pk={game}&pitcher={pid}',v,[y],[(pid,full)],game_pk=game,date=str(day),game_type=code,relation='pitched in game')
        version=directory_version(manifest)
        for pid,names in sorted(ids.items()):
            # Distinct source spellings with the same native ID are aliases, never merge two IDs by name.
            name=max(sorted(names),key=lambda n:max(names[n]));ys=sorted(set.union(*names.values()))
            yield rec(f'player:mlbam:{pid}','player',name,f'{name} is recorded as pitcher ID {pid} (MLBAM) in local archive seasons {", ".join(map(str,ys))}. Observed role only; no current-team or continuous career claim.',[*sorted(names),str(pid),f'MLBAM {pid}'],'archive',f'dataset:statcast-archive#pitcher={pid}',version,ys,[(pid,n) for n in sorted(names)],id_namespace='MLBAM',role='observed pitcher',name_seasons={k:sorted(v) for k,v in names.items()})
        # The mart supplies a single richer contract per qualified logical
        # field. Keep this legacy archive-only projection on older editions.
        if (root/'catalog.json').is_file() and 'mart' in json.loads((root/'catalog.json').read_bytes()):
            return
        for (name,typ),ys in sorted(fields.items()):
            label,aliases=semantics.get(name,('Observed field; additional semantics not verified.',[]))
            yield rec(f'field:parquet:{name}:{typ}','schema',f'Parquet {name}',label+f' Archive field type: {typ}. Column availability is not measurement completeness.',[name,*aliases],'archive',SAVANT+'#'+name,version,ys,field=name,type=typ,table='season Parquet')
    finally:c.close()
