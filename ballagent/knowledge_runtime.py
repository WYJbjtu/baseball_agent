"""Request-scoped Retrieval Service access. Knowledge owns ranking and immutable revisions.

Context lookups do not allocate actions or publish evidence. Material retrieval
uses the same authorized search but registers native passages before assessment.
"""
from functools import lru_cache
from hashlib import sha256
from itertools import zip_longest
import json
import os
import re
import sqlite3
from urllib.parse import urlsplit
from time import monotonic
from . import knowledge as kb
from .runtime import Passage


def ready(run):
    # Historical strict campaigns remain closed. The separate metered local
    # campaign has no web or PG allocation and cannot select private RAG.
    return (not run.strict_campaign or (run.rag_campaign is not None and not run.knowledge_local
            and run.web_left==run.db_left==0)) and kb.available()

def planner_wiki_allowed(run):
    ctx=run.context
    return ready(run) and not (ctx.local_material_excluded or ctx.publisher_scope is not None or run.required_publishers or ctx.verify_prior)


def sources(run):
    if run.knowledge_local:return None
    from . import retrosheet
    return ('editorial','contract') + (('retrosheet',) if retrosheet.available(run) else ())


def constrain_request(run,question):
    # The Daily Logs adapter supplies Retrosheet itself. A nonexclusive
    # attribution must not switch it off alongside generic local passages.
    # A hard publisher/collection limit or a separate original request wins.
    deny=r"(?:\b(?:do not|don't|don’t|not|never|no|without|avoid|skip|exclude|excluding|instead of|except|rather than)\s+(?:(?:use|using|consult|from|cite|read|access|the|any|your|our|local|on)\s+)*|(?:不要|不用|不能|不可|不许|禁止|排除|不含|别|別|勿)(?:用|使用|引用|查|访问|本地)*\s*)"
    if re.search(deny+r'(?:Retrosheet|daily logs?|本地|local\b|offline\b|packaged\b)',question,re.I):
        run.context.exclude_logs=True
    from .mart_schema import FIELDS
    local=kb.local_limit(question)
    targets=list(kb._source_targets(question))
    mentions_logs=any(kb.local_target(label)=='logs' for label,_ in targets)
    other_source=kb.blocked(re.sub(r'\bRetrosheet\b','',question,flags=re.I))
    named=bool(not run.context.exclude_logs and (
               local in ('logs','fielding',*FIELDS) or (mentions_logs or re.search(r'\bRetrosheet\b',question,re.I))
               and not other_source
               and not re.search(r'\b(?:website|online|exclusively|solely|only source|original (?:web|site|report|article|document|source))\b|网站|網頁|原文',question,re.I)))
    run.context.publisher_only |= kb.exclusive_publisher(question)
    collections={kb.collection_limit(question)}
    if local=='knowledge':
        for label,exclusive in targets:
            if exclusive and kb.local_target(label)=='knowledge':
                collections.add(kb.named_collection(label))
                if re.search(r'\bmetrics? glossary$',label,re.I):collections.add('metric')
    collections.discard(None)
    if len(collections)>1:local='conflict'
    constrain_sources(run,kb.blocked(question) or mentions_logs or bool(local and local!='knowledge'),
                      next(iter(sorted(collections)),None),kb.publisher_scope(question),named_logs=named,local_source=local)


def constrain_sources(run,excluded,collection,publisher_scope,*,named_logs=False,local_source=None):
    """Intersect request-wide local evidence constraints, including on continuation."""
    ctx=run.context
    if local_source:
        ctx.local_source=local_source if ctx.local_source in (None,local_source) else 'conflict'
    if excluded:
        ctx.named_logs=bool(named_logs and not ctx.exclude_logs and (not ctx.local_material_excluded or ctx.named_logs))
    ctx.local_material_excluded |= excluded or (collection is not None and ctx.required_collection not in (None,collection))
    ctx.required_collection=ctx.required_collection or collection
    if publisher_scope is not None:
        ctx.publisher_scope=tuple(h for h in publisher_scope if ctx.publisher_scope is None or h in ctx.publisher_scope)

    if ctx.local_source and (ctx.publisher_only or ctx.local_source=='knowledge' and ctx.local_material_excluded
                             or ctx.local_source=='logs' and not ctx.named_logs):
        ctx.local_source='conflict'


def source_contract(run):
    source=run.context.local_source
    if not source:
        if any(kb.local_target(label)=='knowledge' for label,_ in kb._source_targets(run.task.question)):
            return {'local_attribution':'Local knowledge. Its records are findings, not independently visited originals.'}
        return {}
    if source=='knowledge':
        return {'exclusive_local_source':source,'access':'Use knowledge findings, not external documents or analytics.'}
    from .foundation_reader import analytical_sources
    return {'exclusive_local_source':source,'eligible_relations':sorted(analytical_sources(run)),
            'access':'Local observations. Wiki exclusion does not exclude authorized SQL. No independent publisher read.'}


def _dictionary_tables(run):
    """Definitions cannot expand a processor's access to analytical metadata."""
    from .foundation_reader import analytical_sources
    from .providers import common
    if run.knowledge_local:
        return None
    if (not run.product_meter or run.strict_campaign or run.rag_campaign or common()
            or run.context.local_material_excluded or run.context.publisher_scope is not None
            or run.required_publishers or run.context.verify_prior):
        return ()
    return tuple(sorted(analytical_sources(run)))


def _permitted_definition(run,ref):
    if not ref.startswith('schema:'):
        return True
    tables = _dictionary_tables(run)
    return tables is None or ref.partition('@')[0].split(':')[1] in tables


def source_allowed(run,passage):
    from .providers import common
    if common():
        from . import retrosheet
        if run.knowledge_local or not run.product_meter:return False
        if not passage.knowledge and passage.fetched_from!=retrosheet.SOURCE:return False
    if passage.knowledge:
        return (_permitted_definition(run,passage.knowledge.get('ref','')) and
                (run.knowledge_local or passage.knowledge['source'] in sources(run)) and
                not run.required_publishers and not run.context.local_material_excluded and
                run.context.required_collection in (None,passage.knowledge['collection']))
    if run.context.required_collection:return False
    if run.context.local_source:
        from . import retrosheet
        if run.context.local_source!='logs' or passage.fetched_from!=retrosheet.SOURCE:return False
    selected=run.context.publisher_scope
    # Preloaded/unattributed material cannot establish a source requirement.
    if not passage.fetched_from:return selected is None and not run.required_publishers and not run.context.local_material_excluded
    if passage not in run.prior_originals and run.document_for(passage) is None:return False
    origin=urlsplit(passage.fetched_from);citation=urlsplit(passage.url)
    if run.product_meter is not None:
        from .source_http import PROVIDERS,document_rights
        from . import retrosheet
        if passage.fetched_from==retrosheet.SOURCE:
            return (passage not in run.prior_originals and retrosheet.available(run) and citation.hostname==retrosheet.HOST
                    and any(d.records and d.fetched_from==retrosheet.SOURCE and d.contains(passage) for d in run.documents.values()))
        if passage.fetched_from in PROVIDERS:
            from .web import provider_allowed
            return passage not in run.prior_originals and provider_allowed(run,passage.url,passage.fetched_from)
        if origin.hostname in run.web_closed or run.index_leads.get(passage.url,{}).get('restricted'):return False
        rights=document_rights(origin.hostname,run)
        if not rights['process'] or passage in run.prior_originals and not rights['conversation']:return False
    return (origin.scheme==citation.scheme=='https' and origin.netloc==citation.netloc==origin.hostname
            and (selected is None or origin.hostname in selected)
            and (not run.required_publishers or origin.hostname in run.required_publishers))


def _separate_period(question,part,period,observed):
    """A date in one question can be the reference point for another.

    Require a verbatim, unambiguously separate outcome and a direction the
    user supplied. No relative dates inferred from a model's search text.
    """
    from .state import request_clauses
    if not part or len(period)!=1 or question.count(part)!=1:return False
    clause=next((c for c in request_clauses(question) if part in c),None)
    if not clause or kb.season_literals(clause,None):return False
    if re.search(r'\b(?:only|exclusively|same (?:season|year)|that (?:season|year))\b|仅限|僅限|只限|同年|当年|當年|同一?[赛賽]季',question,re.I):return False
    later=bool(re.search(r'\b(?:later|afterwards?|subsequent(?:ly)?|since then|following (?:season|year))\b|后来|後來|此后|此後|之后|之後|随后|隨後|その後',part,re.I))
    earlier=bool(re.search(r'\b(?:earlier|previously|before then|prior to that|preceding (?:season|year))\b|此前|之前|更早|それ以前',part,re.I))
    anchor=next(iter(period))
    return (later and not earlier and min(observed)>anchor or
            earlier and not later and max(observed)<anchor)


def literal_scope(text,meta,*,request_wide=False,outcome=None):
    """Literal constraints on the user outcome, not a model-generated year or a similarity score."""
    if kb.blocked(text):return False
    bound=kb.day_bound(text);years=kb.season_literals(text,bound);dates=kb.date_hints(text);a=meta.get('scope',{})
    if bound:
        dates=set()
        # Check the range on its own outcome, not an independent sibling.
        if not request_wide and not kb.within_bound(a.get('date'),bound):return False
    if 'invalid date' in dates:return False
    if meta['years'] and years and not years.intersection(meta['years']):
        if not (request_wide and not dates and not bound and _separate_period(text,outcome,years,meta['years'])):return False
    if meta['years'] and dates and years=={int(d[:4]) for d in dates} and a.get('date') not in dates:return False
    games=kb.literal_ids(kb.GAME_ID,text)
    if games and a.get('game_pk') is not None and a['game_pk'] not in games:return False
    ids=kb.literal_ids(kb.PLAYER_ID,text)
    if ids and not ids.intersection(i for i,_ in meta['people']):return False
    return True


def scope_ok(text,meta):
    # An explicit game binding needs an actual game key in this finding.
    # Other outcomes of the request may independently need a general definition.
    return (literal_scope(text,meta) and (not kb.GAME_ID.search(kb.query_form(text)) or meta.get('scope',{}).get('game_pk') is not None)
            and kb.collection_limit(text) in (None,meta.get('collection')) and kb.predicate_ok(text,meta.get('scope',{})))


def outcome_scope(question,part,meta):
    return literal_scope(question,meta,request_wide=True,outcome=part) and scope_ok(part,meta)


def snapshot(row):
    return Passage(row['title'],row['url'],0,row['text'],{'ref':row['ref'],'source':row['source'],'version':row['version'],
                  'collection':row['collection'],'years':row['years'],'people':row['people'],
                  **({'reviewed':row['reviewed']} if row.get('pack') else {}),
                  'scope':{k:v for k,v in row['attributes'].items() if k in ('award','club','league','date','relation','game_pk','game_type','identity_reference','parents','derivation','champion','opponent','mvp','effective','clubs','position','retro_id','retro_game','round','game_number','played','score','salary')},
                  'attribution':row['attributes'].get('credit','local record; not a publisher quotation')})

def intact(body,*,active=False):
    try:
        if not kb.available():return False
        ref=body['knowledge']['ref'];row=kb.Knowledge().inspect(ref.partition('@')[0] if active else ref)
        return bool(row and snapshot(row).native()==body)
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,IndexError):return False

_UNAVAILABLE=(OSError,ValueError,sqlite3.Error,ImportError,TypeError,KeyError,IndexError)


def _search(store,run,q,k,**kw):
    run.remaining()
    diag={};rows=store.search(q,k=k,diagnostics=diag,allow_sources=sources(run),
                              allow_schema=_dictionary_tables(run),**kw)
    return rows,diag


@lru_cache(maxsize=1)
def _research_index():
    """Versioned project guidance, separate from the immutable evidence DB."""
    from .knowledge_data import DATA
    raw=(DATA/'research.json').read_bytes();guide=json.loads(raw)
    rows=[]
    for family in guide['families']:
        # Rank the discovery vocabulary, not caveats like 'not a roster'.
        words=' '.join(family[k] for k in ('name','use','terms','aliases'))
        keys={t for t in kb.tokens(kb.query_form(words)) if len(t)>1}
        # The knowledge tokenizer indexes English and Han bigrams. Preserve
        # single-character, kana and Hangul aliases in a separate search field.
        extra={kb.query_form(a) for a in family['aliases'].split() if not a.isascii()}
        rows.append((keys,extra,{k:v for k,v in family.items() if k!='aliases'}))
    return guide['edition']+':'+sha256(raw).hexdigest()[:12],guide['purpose'],rows


def source_guide(text,run):
    """Bounded search-side hints. No registration as pN, grant or site filter."""
    if not run.product_meter or run.strict_campaign or run.rag_campaign or os.getenv('BASEBALL_KNOWLEDGE_ENABLED')=='0':return {}
    version,purpose,rows=_research_index()
    q=kb.query_form(text);terms={t for t in kb.tokens(q) if len(t)>1}
    ranked=sorted(((len(keys & terms)+sum(a in q for a in extra)+4*(kb.query_form(family['name']) in q),family)
                   for keys,extra,family in rows),key=lambda pair:-pair[0])
    matches=[row for score,row in ranked if score][:3]
    run.event('research_guidance',edition=version,families=[m['name'] for m in matches])
    return {'edition':version,'purpose':purpose,'matches':matches,'other_families':[row['name'] for _,row in ranked if row not in matches]}


def method_allowed(run):
    """Authored product guidance, independent of private Wiki editions and holds."""
    ctx=run.context
    return bool(run.product_meter and not (run.strict_campaign or run.rag_campaign or run.knowledge_local
                or ctx.local_material_excluded or ctx.required_collection or ctx.publisher_scope is not None
                or ctx.verify_prior or run.required_publishers or os.getenv('BASEBALL_KNOWLEDGE_ENABLED')=='0'))


def _concepts(run):
    """Search expansions from the Interpreter, never a route or a task."""
    fielding=getattr(run.task.understanding,'fielding',None)
    if fielding in ('alignment','experience'):
        return 'defensive assignments' + (' position experience' if fielding=='experience' else '')
    return ''


def _method_definitions(run, store, views, visible):
    """An alias can hide the statistic from ordinary question-based retrieval."""
    from .mart_schema import FIELDS
    permitted=_dictionary_tables(run)
    if not permitted:return []
    selected={}
    for view in views:
        tab=run.tables.get(view.get('ref'))
        if not tab or view.get('access') or tab.get('local_only'):continue
        version=tab.get('version',{})
        if version.get('withdrawn_outputs'):continue
        bindings=view.get('native_bindings') or view.get('version') or {}
        for key,meta in bindings.get('source_fields',{}).items():
            if key not in view.get('columns',()) or meta!=version.get('source_fields',{}).get(key):continue
            relation,_,field=meta.get('source','').partition('.')
            spec=FIELDS.get(relation,{}).get(field)
            if relation in permitted and spec and spec[0]=='DOUBLE':
                selected[f'schema:{relation}:{field}']=set(tab.get('years',()))
    notes=[]
    for identifier,years in list(selected.items())[:6]:
        row=store.inspect(identifier)
        if (not row or row['ref'] in visible or row['collection']!='schema' or row['source']!='contract'
                or not years.issubset(row['years']) or row['attributes']['table'] not in permitted):continue
        note=dict(ref=row['ref'],kind='schema',guidance=row['text'])
        if len(kb.canon([*notes,note]).encode())<=1200:notes.append(note)
        if len(notes)==2:break
    return notes


def baseball_hints(run, caller, *, objective='', visible=(), views=()):
    """Two instructional sections plus up to two matched field definitions.

    Only project-authored notes and schema definitions are eligible. No game, player or
    historical observation can become evidence through this path.
    """
    from .knowledge_wiki import BASEBALL_VERSION
    if (caller not in ('semantic_interpreter','planner','analytics','judge','composer')
            or not method_allowed(run) or not ready(run)):return []
    reading=run.task.understanding
    # Reuse explicit research objectives for search vocabulary only. Keep
    # applicability dates anchored to the question, not a model suggestion.
    purpose=' '.join([getattr(reading,'delegated',None) or '',*(getattr(reading,'objectives',None) or [])])
    purpose=re.sub(r'\d+', ' ', purpose).strip()[:400]
    q=' '.join(dict.fromkeys(filter(None,(run.task.question,objective,_concepts(run)))))
    if purpose and len((q+' '+purpose).encode())<=2400:q+=' '+purpose
    if not q or len(q.encode())>2400:return []
    terms=kb.GAME_ID.sub(' ',kb.PLAYER_ID.sub(' ',kb.query_form(q))).strip()
    if not terms:return []
    start=monotonic()
    try:
        store=kb.Knowledge()
        st=store.path.stat()
        key=(baseball_hints,terms,sources(run),_dictionary_tables(run),st.st_dev,st.st_ino,st.st_mtime_ns)
        cache=run.context.guidance_refs
        cached=key in cache
        if cached:
            rows=[store.inspect(ref) for ref in cache[key]]
        elif len(cache)<16:
            groups=[]
            for collection in ('domain','metric'):
                hits,_=_search(store,run,terms,6,source='editorial',collection=collection,mode='structured')
                group=[r for r in hits if r.get('pack')=='reference' and r['version']==BASEBALL_VERSION]
                # With no season, favor general concepts and the latest dated
                # note. Keep its applicability explicit, including on cache hits.
                if not kb.season_literals(q,None):
                    group.sort(key=lambda r:-max(r['years'],default=9999))
                groups.append(group)
            rows=[r for pair in zip_longest(*groups) for r in pair if r]
            # Bounded lookup of explicit logical identifiers. This supplements
            # the playbook without interpreting the task or choosing a method.
            identifiers = set(re.findall(r'(?<![a-z0-9_])[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)?',terms))
            if any('.' in i or '_' in i for i in identifiers):
                definitions,_ = _search(store,run,terms,6,source='contract',collection='schema',mode='structured')
                rows[:0] = [r for r in definitions if r['id'].startswith('schema:') and r['title'] in identifiers]
            # Share only the latest query across roles. An automatic lookup
            # must not consume the request's remaining explicit read capacity.
            for other in list(cache):
                if other[0] is baseball_hints:del cache[other]
            cache[key]=tuple(r['ref'] for r in rows)
        else:return []
        if purpose:
            # Favor the highest matching strategy note alongside rules and
            # workload guidance when the Interpreter identified a decision.
            strategies=[row for row in rows if row and row['id'].startswith('strategy:')]
            if strategies and getattr(reading,'delegated',None):
                rows.remove(strategies[0])
                rows.insert(1,strategies[0])
        result=[]
        for r in rows:
            if not r or r['ref'] in visible:continue
            if r['source']=='contract' and r['collection']=='schema' and r['id'].startswith('schema:'):
                kind='schema'
            elif r['source']=='editorial' and r.get('pack')=='reference' and r['version']==BASEBALL_VERSION:
                kind=r['attributes']['kind']
            else:continue
            a=r['attributes']
            note=dict(ref=r['ref'],kind=kind,guidance=r['text'])
            if 'effective' in a:note['effective']=a['effective']
            if len(kb.canon([*result,note]).encode())<=1200:result.append(note)
            if len(result)==2:break
        if views and caller in ('analytics','judge','composer'):
            result+=_method_definitions(run,store,views,set(visible)|{v['ref'] for v in result})
    except _UNAVAILABLE:return []
    if result:
        run.event('baseball_guidance',caller=caller,refs=[v['ref'] for v in result],
                  cached=cached,ms_local=round((monotonic()-start)*1000))
    return result


def analytical_hints(q,run,caller,*,views=(),detail=False,brief=False):
    """No acquisition, evidence, transcript search or role-selected execution policy."""
    from .knowledge_query import methods
    projection={'planner':'direction','analytics':'method','judge':'check','composer':'meaning'}
    if caller not in projection or not method_allowed(run):return []
    if detail and caller not in ('planner','analytics'):raise ValueError('method detail is for research only')
    if detail and re.fullmatch(r'k[0-9]{1,3}',q):
        return hints(q,run,caller,collection='operations')
    fields=[];concepts=[] if detail else [_concepts(run)]
    for view in views:
        tab=run.tables.get(view.get('ref'))
        if tab and not tab.get('local_only') and not view.get('access'):
            fields.append(set(tab.get('version',{}).get('method_fields',())))
            if not detail:
                concepts.extend(v for v in tab.get('version',{}).get('source_relations',())
                                if v in ('fielding','savant_defense'))
    start=monotonic()
    try:
        edition,rows=methods(' '.join([*filter(None,concepts),q]),field_sets=fields,limit=3 if detail else 2)
        section='method' if detail else 'direction' if brief else projection[caller]
        result=[{'ref':'playbook:'+r['id']+':'+edition.split(':')[-1],'title':r['title'],
                 'guidance':r[section]} for r in rows]
    except _UNAVAILABLE:return []  # optional context, never a prerequisite
    run.event('analytical_guidance',caller=caller,edition=edition,section=section,
              refs=[v['ref'] for v in result],candidate_bytes=len(kb.canon(result).encode()),
              ms_local=round((monotonic()-start)*1000))
    return result


_READ_OPERATIONS={
    'semantic_interpreter':'Understand scope. Research roles may share partial fN objects independently of presentation.',
    'orchestrator':'In continuation use action inspect with refs ["k0"].',
    'planner':'Use retrieve with method "k0".',
    'analytics':'Use tool retrieve_context with query "k0".',
    'web_research':'Use action retrieve_context with query "k0". Never send these references to search.',
    'judge':'Use inspect {"k0":0}.',
    'composer':'Use INSPECT k0:0. Substitute the desired key.',
}


def _operations_allowed(run,caller):
    return (caller in _READ_OPERATIONS and method_allowed(run)
            and os.getenv('BASEBALL_OPERATIONAL_KNOWLEDGE','1')=='1')


def operational_context(run,caller,data):
    """Extra context only after evidence and shared work have fit.

    The catalog describes possibilities. The offer list names bindings
    currently available. Both are independent of the completed article.
    """
    if not _operations_allowed(run,caller):return {}
    from . import knowledge_operations as ops
    try:
        version,_=ops.edition()
        info={'edition':version,'purpose':'Shared research objects evolve by revision. Check authored claims against native evidence.'}
        if not (data.get('inspection_complete') or data.get('requested_context') or run.finishing()):
            info['read']=_READ_OPERATIONS[caller]
            if caller!='semantic_interpreter':
                info['reference']='k0 updates and review, k1 optional field vocabulary, k2 presentation catalog'
        if caller=='composer' and not run.finishing():
            seen={v.get('ref') for v in data.get('requested_pages',())}
            pages=[] if 'k2' in seen else [ops.page('k2')]
            aliases={'field':'board','zone':'board','relationship':'chart','bars':'chart',
                     'heat':'locations','density':'locations','scatter':'locations'}
            kinds=[aliases.get(v['kind'],v['kind']) for v in run.task.visuals]
            options=data.get('presentation_options_not_evidence',{})
            kinds.extend(v.get('kind') for v in options.get('compatible_selectors',()))
            keys={kind:f'k{i}' for i,kind in enumerate(ops.COMPONENTS,3)}
            count=0
            for kind in dict.fromkeys(kinds):
                if kind in keys and keys[kind] not in seen:
                    pages.append(ops.page(keys[kind]))
                    count+=1
                    if count==2:break
            if pages:info['pages']=pages
        return {'operational_knowledge_not_evidence':info}
    except _UNAVAILABLE:
        run.event('operational_guidance_omitted',caller=caller)
        return {}


def hints(q,run,caller='analytics',*,collection=None,filters=None,diagnostics=None):
    """Non-material context. Product review/synthesis may consult methods, never new factual evidence."""
    if collection=='operations':
        if not _operations_allowed(run,caller) or filters:return []
        from .knowledge_operations import page
        try:row=page(q)
        except _UNAVAILABLE:return []
        if not row:return []
        run.event('context_retrieval',caller=caller,purpose='operations',edition=row['edition'],
                  refs=[q],status='context_candidates',reads=1)
        return [row]
    if caller=='semantic_interpreter' and (collection not in ('metric','domain') or not planner_wiki_allowed(run) or run.context.required_collection):return []
    method_only=caller in ('semantic_interpreter','judge','composer') and run.product_meter is not None and collection in ('metric','schema','domain')
    if not method_only and caller not in ('planner','analytics','web_research','orchestrator'):raise ValueError('role needs registered evidence references')
    if not ready(run):return []
    start=monotonic();result=[];cached=False;reads=0;status='no_match';diag={}
    try:
        store=kb.Knowledge();st=store.path.stat();run.remaining()
        key=(q,caller,collection,tuple(sorted((filters or {}).items())),sources(run),_dictionary_tables(run),st.st_dev,st.st_ino,st.st_mtime_ns)
        # Explicit lookups are private to their caller. A busy specialist
        # cannot consume another role's cache or its lookup capacity.
        cache=run.workspace.lane(caller).guidance
        if key in cache:
            cached=True;rows=[store.inspect(ref) for ref in cache[key]];reads=len(rows)
            if any(r is None or sources(run) is not None and r['source'] not in sources(run) for r in rows):raise ValueError('context revision unavailable')
        elif len(cache)>=16:
            rows=[];status='context lookup limit'
        else:
            rows=[]
            # Metrics and schema semantics help compile a query even when the
            # objective also names a player. Other roles need task-related context.
            groups=(collection,) if collection else ('metric','schema') if caller=='analytics' else (None,)
            for group in groups:
                mode='structured' if method_only or len(groups)>1 else 'hybrid'
                terms=q
                if group in ('metric','schema') and (method_only or caller=='analytics'):
                    # An entity-bound measurement may use an entity-independent definition.
                    terms=kb.GAME_ID.sub(' ',kb.PLAYER_ID.sub(' ',kb.query_form(q)))
                found,diag=_search(store,run,terms,1 if len(groups)>1 else 2,collection=group,mode=mode,**(filters or {}));reads+=1
                if method_only:found=[r for r in found if r['source'] in ('editorial','contract') and
                                      (group!='domain' or r['id'].startswith(('strategy:','term:'))) and
                                      (not r['years'] or group=='schema' and (r['id'].startswith('schema:') or kb.season_literals(q,None).intersection(r['years'])))]
                rows.extend(found);status=diag.get('status','no_match')
            cache[key]=tuple(r['ref'] for r in rows)
        for r in rows:
            # Older installed editions use 'supported' for the closed lookup
            # contract only. Keep the definition without misdirecting SQL users.
            text=r['text'][:600]
            if r['collection']=='metric' and r['source']=='editorial':
                text=text.removesuffix(' Definition only; not a supported V2 calculation.')
            a=r['attributes'];result.append({'ref':r['ref'],'title':r['title'],'guidance':text,
                'seasons':r['years'], **{k:a[k] for k in ('fields','formula','grain','population','denominator','limitation','calculable','credit') if k in a},
                **({'source':r['source'],'people':r['people'][:6],'excerpt':len(r['text'])>600} if filters is not None else {})})
        if result:status='context_candidates'
    except _UNAVAILABLE:status='access_limited';result=[]
    if diagnostics is not None:
        diagnostics['status']=status
        if not result and diag.get('reason'):diagnostics['reason']=diag['reason']
    run.event('context_retrieval',caller=caller,purpose='context',refs=[v['ref'] for v in result],status=status,
              reads=reads,cached=cached,ms_local=round((monotonic()-start)*1000))
    return result


def inspect_task(run,ref,caller,*,visual=False,offset=0):
    """Resolve request artifacts or a project guide. Never reopen the corpus at composition."""
    if not visual and not offset and re.fullmatch(r'k[0-9]{1,3}',ref):
        return next(iter(hints(ref,run,caller,collection='operations')),None)
    if not visual and re.fullmatch(r'f[0-9]{1,3}',ref):
        if item:=run.workspace.page(run,caller,ref,offset):
            run.event('reference_inspect',caller=caller,purpose='context',ref=ref,offset=offset)
            return {'ref':ref,**item}
        return None
    if caller in ('orchestrator','planner','judge') and not visual and re.fullmatch(r'h[0-9]{1,3}',ref):
        from .continuity import retrieve
        ref=retrieve(run,ref,caller)
        if not ref:return None
    if caller not in ('orchestrator','planner','analytics','web_research','judge','composer') or not re.fullmatch(r'[ptr]\d{1,3}',ref):return None
    if caller=='composer' and (not run.assessment or ref not in run.assessment.refs and ref not in run.assessment.unreviewed):return None
    if visual:
        from . import artifacts, sandbox
        from .role_settings import settings
        t=run.tables.get(ref)
        if (not run.product_meter or run.knowledge_local or not settings(caller).images or not t or
                t.get('source')!='python' or t.get('local_only') or not t.get('png') or not t.get('inputs')):return None
        # The only byte source is a sandbox raster on this request's native table.
        # Recheck on import, not just when accepting the original sandbox result.
        if any(k.startswith('t') and (k not in run.tables or run.tables[k].get('local_only')) for k in t['inputs']):return None
        from .sql_tools import ToolError
        try:png=sandbox.raster(t['png'])
        except ToolError:return None
        if png!=t['png']:return None
        meta={'ref':ref,'inputs':t['inputs'],'artifact_digest':t['digest'],**artifacts.figure(t)}
        run.event('reference_inspect',caller=caller,purpose='visual',**meta)
        return meta,png
    if ref.startswith('t'):
        from .artifacts import inspect_page
        if ref not in run.tables:return None
        run.event('reference_inspect',caller=caller,purpose='context',ref=ref,offset=offset)
        from .lab import input_restriction
        tab=run.tables[ref]
        if input_restriction(run,tab):return None
        budget=3200 if caller in ('planner','web_research','orchestrator') else 16000
        if offset and not tab.get('local_only') and len(tab['rows'])==1 and any(isinstance(v,(list,dict)) for v in tab['rows'][0]):
            return inspect_page(ref,tab,nested_offset=offset,limit=1,budget=budget)
        return inspect_page(ref,tab,offset=offset,limit=12 if caller=='planner' else 64,budget=budget)
    i=int(ref[1:]);store=run.passages if ref[0]=='p' else run.results
    if i>=len(store):return None
    row=store[i]
    if ref[0]=='p':
        from .source_http import PROVIDERS
        if row.knowledge and (not ready(run) or not _permitted_definition(run,row.knowledge.get('ref','')) or sources(run) is not None and row.knowledge['source'] not in sources(run)):return None
        if (run.product_meter or caller in ('planner','analytics','web_research') or row.fetched_from in PROVIDERS) and not source_allowed(run,row):return None
    run.event('reference_inspect',caller=caller,purpose='context',ref=ref)
    return row.native()


def planner_context(request, work, initial):
    """Request-local reads. Rebind historical operands for current assessment only."""
    from . import lab, sql_tools
    run=work.run;ctx=run.context;reply={}
    run.acquisition_time()
    if spec:=request.wiki:
        if not planner_wiki_allowed(run):
            reply['wiki']='unavailable under current configuration or user source constraint'
        else:
            filters=spec.model_dump(exclude={'query','collection_quote','collection'},exclude_none=True)
            if spec.collection and not ctx.required_collection:filters['prefer_collection']=spec.collection
            diag={}
            hits=hints(spec.query,run,'planner',collection=ctx.required_collection,filters=filters,diagnostics=diag)
            reply['wiki']={'candidates_not_evidence':hits,**diag}
    if request.method:
        reply['methods_not_evidence']=analytical_hints(request.method,run,'planner',detail=True)
    if source:=request.dataset:
        years=request.years
        if source=='parquet' and not years:
            # As in the catalog, an unspecified year is only a sample. Don't
            # assume all partitions expose the same logical columns.
            years=((run.source_catalog or {}).get('archive',{}).get('listed_partition_years') or [])[-1:]
        if source=='postgres' and (run.pg_inventory or {}).get('state')!='reader verified':
            reply['dataset']='no verified PostgreSQL inventory'
        else:
            try:
                columns=lab.logical_schema(source,years if source=='parquet' else [],work)
                from .awareness import affordances
                reply['dataset']={'source':source,'pitches':columns}
                if source=='parquet':
                    from .foundation_reader import overview
                    reply['dataset']['partition_intersection' if request.years else 'sample_only']=years
                    reply['dataset'].update(overview(work,years))
                else:reply['dataset']['date_coverage']=run.pg_inventory.get('date_coverage')
                reply['dataset']['possibilities_not_evidence']=affordances(columns,reply['dataset'].get('relations',{}))
            except sql_tools.ToolError as exc:reply['dataset']=str(exc)
            except _UNAVAILABLE:reply['dataset']='unable to read selected logical metadata'
    if request.fields:
        reply['definitions_not_availability']={
            k:lab.tool(lab.Action(tool='describe_field',query=k,years=request.years),work,{})
            if '.' in k else sql_tools.DEFINITIONS.get(k,'no project definition') for k in request.fields}
    if request.artifacts:
        reply['artifacts_untrusted']={ref:inspect_task(run,ref,'planner',offset=offset) or 'unknown or unavailable'
                                      for ref,offset in request.artifacts.items()}
    if request.assessments:
        reply['assessments_not_evidence']={ref:(run.workspace.read(run,'planner',ref) if ref.startswith('f') else run.task.inspect_assessment(ref)) or 'unknown' for ref in request.assessments}
    if request.conversation:
        earlier=initial.get('earlier_turn',{}) if ctx.focus_question else {}
        # Only the selected, validated projection; never a transcript, other thread,
        # discovery hypothesis or an old web body. Tables/passages have current IDs.
        reply['selected_conversation']={k:earlier[k] for k in ('question','retained_subject','cited_subject','observations') if k in earlier}
    run.event('planner_retrieval',kinds=list(reply),refs=list(request.artifacts),assessments=request.assessments)
    return reply


def visual_selection(run,caller,refs):
    """Auto-preview only new, relevant plots. Explicit inspection may revisit one."""
    from .role_settings import settings
    if not run.product_meter or not (slots:=settings(caller).images):return []
    seen={item['ref'] for e in run.events if e['event']=='model_send' and e['role']==caller for item in e.get('images',[])}
    return [ref for ref in reversed(run.tables) if ref in refs and ref not in seen and
            run.tables[ref].get('png') and not run.tables[ref].get('local_only') and
            'retained_from' not in run.tables[ref].get('version',{})][:slots]


def passage_context(run,caller,ref,offset=0):
    # Only retained text. Keep different representations of one URL
    # separate, even if their paragraph numbers happen to coincide.
    from .workspace import accessible
    if caller not in ('judge','composer') or offset or not accessible(run,ref):return
    p=run.passages[int(ref[1:])]
    if p.knowledge and not ready(run):return
    if caller=='composer':
        # A surrounding block may itself be disputed or unassessed. Only
        # the approved citation, with the same attribution and copy limits.
        from .product_composer import evidence_lines
        if not run.assessment or ref not in run.assessment.refs:return
        citation=run.assessment.ref_citations.get(ref)
        return next((dict(row,ref=ref) for row in evidence_lines(run) if row['citation']==citation),None)
    page=dict(p.native(),ref=ref)
    if p.fetched_from and not p.knowledge:
        context=[dict(ref=f'p{i}',paragraph=q.paragraph,text=q.text)
                 for i,q in enumerate(run.passages)
                 if (q.url,q.fetched_from,q.document,q.index_published)==
                    (p.url,p.fetched_from,p.document,p.index_published)
                 and abs(q.paragraph-p.paragraph)==1 and accessible(run,f'p{i}')]
        if context:page['retained_neighbors']=context[:2]
    return page


def inspection(run,caller,requests):
    """One additional bounded page/visual view; cannot acquire or admit evidence."""
    pages=[];visuals=[]
    for ref,offset in requests.items():
        if ref.startswith('p'):
            page=passage_context(run,caller,ref,offset)
            if page:run.event('reference_inspect',caller=caller,purpose='context',ref=ref)
        else:
            page=inspect_task(run,ref,caller,offset=offset)
        if not page or page.get('access'):continue
        if (caller=='judge' and 'method' in page and
                (table:=run.tables.get(page['ref'])) and table['source'] in ('parquet','artifacts')
                and table.get('executed') and table['executed']!=page['method']):
            # DuckDB's command references registered relations. Never expose
            # server-side bindings or inline private operands from other engines.
            if len(table['executed'].encode())<=24000:
                page['executed_sql_including_runtime_checks']=table['executed']
            else:page['compiled_command_omitted']=True
        pages.append(page)
        if page.get('figure'):visuals.append(page['ref'])
    receipt={'requested_pages':pages,'visual_refs':visuals,'inspection_complete':True}
    if len(pages)<len(requests):
        receipt['page_unavailable']='One or more requested references are unavailable under the current scope. Use only supplied evidence.'
    return receipt


def gather(spec,run,question,subject=None,*,caller='planner',refs_out=None):
    if not ready(run):return 'local knowledge not configured'
    constrain_request(run,question)
    if run.required_publishers or run.context.local_material_excluded:return 'local material cannot satisfy requested source scope'
    obligations=[r.quote for r in run.task.requirements if not r.kinds or 'p' in r.kinds] or [question]
    if all(run.task.temporal_for(part) & {'current_state','unresolved'} for part in obligations):
        return 'local material cannot establish the requested time scope'
    if subject is not None and spec.entity not in (None,subject['player_id']):return 'requested entity conflicts with measured branch'
    if caller not in ('planner','web_research','orchestrator'):raise ValueError('material acquisition requires an assigned investigation')
    # The quote may name a preference. Only a positive directive in the full
    # user request (above), not a substring supplied by the role, installs a lock.
    if spec.collection_quote and (not spec.collection or spec.collection_quote not in question or kb.named_collection(spec.collection_quote)!=spec.collection):
        return 'unanchored collection restriction'
    run.acquire();start=monotonic();diag={};kw=spec.model_dump(exclude={'query','collection','collection_quote'},exclude_none=True)
    if run.context.required_collection:kw['collection']=run.context.required_collection
    elif spec.collection:kw['prefer_collection']=spec.collection
    if subject is not None:kw['entity']=subject['player_id']
    try:
        years=kb.season_literals(spec.query,kb.day_bound(spec.query))
        # A fixed first three results can discard a sibling fact before
        # review. Fit several seasons, leagues and named award categories
        # inside the existing eight-record request ceiling.
        awards=kb.award_types(spec.query)
        size=max(3,2*max(1,len(years))*max(1,len(awards)))
        store=kb.Knowledge();rows,diag=_search(store,run,spec.query,min(8,size),**kw)
        if awards and kb.leagues(spec.query):
            # Keep matching records ahead of generic matches on league
            # abbreviations. Don't spend later assignments' slots on them.
            matching=[r for r in rows if r['attributes'].get('award') in awards]
            if matching:rows=matching
        # Lexical fit is not an entailment test. The existing Judge may inspect
        # a bounded lead's *actual* text, including for a novel paraphrase.
        for lead in diag.get('leads',[]):
            if len(rows)>=3:break
            if lead['reason'].startswith('matched identifiers only') or (not rows and lead['reason'].startswith('undated record')):
                row=store.inspect(lead['ref'])
                if row and (sources(run) is None or row['source'] in sources(run)):rows.append(row|{'match':'related_lead'})
    except _UNAVAILABLE:rows=[];diag.update(status='access_limited',reason='knowledge lookup unavailable or invalid scope')
    # Cross-season comparisons can use more of the existing turn allowance.
    budget=8-sum(p.knowledge is not None for p in run.passages)
    candidates=[snapshot(r) for r in rows]
    from .awareness import eligible
    qualified=[p for p in candidates if source_allowed(run,p) and scope_ok(spec.query,p.knowledge)
               and any(outcome_scope(question,part,p.knowledge) and
                       (not run.task.temporal_for(part) or eligible(run,part,p)) for part in obligations)]
    if candidates and not qualified:diag['reason']='record outside requested evidence scope'
    added=[];match={r['ref']:r['match'] for r in rows}
    for p in qualified:
        if p not in run.passages:
            if budget<=0:continue
            budget-=1
        run.retain([p]);added.append(p)
    selected={f'p{run.passages.index(p)}':match[p.knowledge['ref']] for p in added}
    if refs_out is not None:refs_out.extend(selected)
    run.context.retrieval_fit.update(selected)
    for p in added:run.context.corpus_editions.setdefault(p.knowledge['ref'],diag['corpus_fingerprint'])
    if qualified and not added:diag['reason']='knowledge passage capacity reached'
    run.event('knowledge_retrieval',caller=caller,purpose='evidence',corpus_fingerprint=diag.get('corpus_fingerprint'),status=diag.get('status','no_match'),matches=selected,
              refs=[p.knowledge['ref'] for p in added],passages=list(selected),subject=(subject or {}).get('player_id'),
              query_hash=sha256(spec.query.encode()).hexdigest(),filters=kw,
              leads=[v['ref'] for v in diag.get('leads',[])],paths=diag.get('paths',{}),ms_local=round((monotonic()-start)*1000),reason=diag['reason'])
    return None if added else diag['reason']
