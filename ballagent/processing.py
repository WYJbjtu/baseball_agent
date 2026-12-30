"""A turn-wide intersection of grants, applied to every role in a mixed run.

Only trusted tools create tables, bounded views and attachment handles. Scope is
established by acquisition and native lineage, never by searching prose for words.
"""
from . import knowledge_runtime, retrosheet
from .providers import common, research, shared, processing
from .runtime import Stop


def archive_measurement(row):
    """Recognize only the native observation produced by the season reader."""
    from .domain import Observation
    return isinstance(row,Observation) and row.source==f'mlb_statcast_{row.scope.year}.parquet'


def allowed_table(run,table):
    from .foundation_reader import logs_allowed
    version=table.get('version',{})
    if version.get('processing')!=processing():return False
    if version.get('register_identity'):
        from .foundation_names import enabled
        if not research() or not enabled(run):return False
    if table.get('source')=='Retrosheet':
        return retrosheet.available(run) and version.get('credit')==retrosheet.CREDIT
    if research():
        from .foundation_reader import analytical_sources, MART
        if table.get('source') not in ('parquet','artifacts','python','native ranking'):return False
        origins=set(version.get('source_relations',()))
        if not origins or not origins<=analytical_sources(run):return False
        if version.get('packaged_retrosheet') and not retrosheet.available(run):return False
        if version.get('retrosheet') and not logs_allowed(run):return False
        if origins & {'fielding',*MART} and not version.get('retrosheet'):return False
        if 'player_identities' in origins and not version.get('register_identity'):return False
        if 'logs' in origins and not (version.get('retrosheet') or version.get('packaged_retrosheet')):return False
        return True
    if table.get('source') not in ('parquet','artifacts','python'):return False
    if version.get('source_relations')!=['logs']:return False
    if version.get('packaged_retrosheet') and not retrosheet.available(run):return False
    if version.get('retrosheet'):return logs_allowed(run)
    return bool(version.get('packaged_retrosheet'))


def history_view(run,tables):
    """Produce one auditable context treatment from independently sealed tables."""
    if shared() and any(t.get('local_only') or not allowed_table(run,t) for t in tables.values()):
        raise Stop('history outside selected processing permission')
    rows=[{k:t[k] for k in ('years','code','columns','rows')} for t in tables.values()]
    from copy import deepcopy
    run.common_history=deepcopy(rows)
    return rows


def authorize(run,data,*,role=None):
    """Fail before provider-specific serialization, even on a DeepSeek handoff."""
    if not shared():return
    def deny():
        raise Stop('context outside selected processing permission')
    if (not run.product_meter or run.knowledge_local or run.strict_campaign or run.rag_campaign
            or run.pg_inventory or common() and (run.results or run.prior_originals or run.discoveries)):
        deny()
    if run.context.prior and run.context.prior.get('processing')!=processing():deny()
    from .continuity import authorized
    if not authorized(run,data):deny()
    if common() and (data.get('results') or data.get('native_rows') or data.get('passage_representations')):deny()
    if research():
        from .foundation_reader import analytical_sources
        if run.results and 'pitches' not in analytical_sources(run):deny()
        from .domain import Missing
        if any(not isinstance(row,Missing) and not archive_measurement(row) for row in run.results):deny()
    for doc in run.documents.values():
        if doc.records and doc.fetched_from==retrosheet.SOURCE and retrosheet.available(run):continue
        if common():deny()
        if doc.blocks:
            from . import web
            from urllib.parse import urlsplit
            if doc.fetched_from in web.PROVIDERS:
                if not web.provider_allowed(run,doc.url,doc.fetched_from):deny()
            elif not web.document_rights(urlsplit(doc.fetched_from or '').hostname,run)['process']:deny()
    for p in run.passages:
        if not knowledge_runtime.source_allowed(run,p):deny()
        if p.knowledge:
            if not knowledge_runtime.intact(p.native(),active=True):deny()
        elif common() and p.fetched_from!=retrosheet.SOURCE:deny()
        elif not p.fetched_from:deny()
    for table in run.tables.values():
        if not allowed_table(run,table):deny()
    if 'archived_analyses_not_current' in data:
        if data['archived_analyses_not_current']!=getattr(run,'common_history',()):deny()
    for ref in data.get('visual_refs',()):
        t=run.tables.get(ref)
        if not t or t.get('local_only') or t.get('source')!='python' or not t.get('png'):deny()
    for field in ('passages','retained_passages','source_passages','compare_passages'):
        for view in data.get(field,()):
            p=next((p for i,p in enumerate(run.passages) if view.get('ref')==f'p{i}'),None)
            if not p or view.get('text')!=p.text or view.get('title')!=p.title:deny()
    for view in data.get('analysis_tables',()):
        ref=view.get('ref')
        t=run.tables.get(ref)
        if not t:deny()
        if t.get('local_only'):
            # Only the opaque inventory entry may describe a restricted result.
            from .artifacts import preview
            if view!=preview(ref,t,limit=0):deny()
        elif 'rows' in view and (not isinstance(view['rows'],list) or view.get('columns')!=t['columns']):
            deny()
    inert=set()
    if role and run.workspace.entries:
        if not run.workspace.authorized(run,role,data):deny()
        inert=run.workspace.authored_trees(data)
    def check(value):
        if id(value) in inert:return
        if isinstance(value,(tuple,list)):
            for item in value:check(item)
        elif isinstance(value,dict):
            if (value.get('local_only') or value.get('local_knowledge_build') or value.get('png')
                    or common() and (value.get('register_identity') or value.get('statcast_R')
                    or value.get('statcast_competition_years_not_census') or value.get('pitches_all_null'))):
                deny()
            ref=value.get('ref')
            if isinstance(ref,str) and ref.startswith('t') and ref[1:].isdecimal():
                tab=run.tables.get(ref)
                if not tab or tab.get('local_only'):
                    if value.keys() & {'rows','columns','method','code','structured_sample','figure','labels',
                                       'location_summary','directory_labels','full_table_summary','extrema_rows'}:deny()
                # Recent tools and explicit pages can contain a filtered slice.
                # A visual selector's list of row numbers is not a table page.
                elif isinstance(rows:=value.get('rows'),list) and ('columns' in value or any(isinstance(row,list) for row in rows)):
                    from .artifacts import selected_rows
                    columns=value.get('columns')
                    start=value.get('offset',0)
                    where=value.get('where',{})
                    if (type(start)!=int or start<0 or not isinstance(columns,list) or not columns
                            or not isinstance(where,dict) or any(k not in tab['columns'] for k in [*columns,*where])
                            or rows!=selected_rows(tab,columns,where)[start:start+len(rows)]
                            or 'method' in value and value['method']!=tab['code']):deny()
            for item in value.values():check(item)
    check(data)


def verify_wire(run,role,body,openai,instructions,content,images,*,cache_key=None):
    """Check the serialized envelope against the authorized projection before reservation."""
    import json
    from .model import unique_object
    def deny():
        raise Stop('unapproved model envelope')
    packet=json.loads(body,object_pairs_hook=unique_object)
    if packet.keys() & {'tools','previous_response_id','conversation','background','attachments'}:deny()
    if openai:
        if packet['store'] is not False:deny()
        messages=packet['input']
        if cache_key is not None:
            # Check the exact approved developer block, including the lifetime.
            # The user message (including any image) is checked separately below.
            if (role!='analytics' or packet['model']!='gpt-6.2-sol' or 'instructions' in packet
                    or packet.get('prompt_cache_options')!={'mode':'explicit','ttl':'30m'}
                    or packet.get('prompt_cache_key')!=cache_key or packet.get('text')!={'format':{'type':'json_object'}}
                    or messages[:-1]!=[dict(role='developer',content=[dict(type='input_text',text=instructions,
                            prompt_cache_breakpoint={'mode':'explicit'})])]):deny()
        elif (packet.get('instructions')!=instructions or 'prompt_cache_key' in packet
              or packet.get('prompt_cache_options')!={'mode':'explicit'}
              or messages[:-1] not in ([],[dict(role='developer',content='Return only the requested JSON object.')])):
            deny()
    else:
        messages=packet['messages']
        if messages[:-1]!=[dict(role='system',content=instructions)]:deny()
    if messages[-1].keys()!={'role','content'} or messages[-1]['role']!='user':deny()
    actual=messages[-1]['content']
    expected=content
    if images and openai:
        expected=[dict(type='input_text',text=content[0]['text'])]+[
            dict(type='input_image',image_url=b['image_url']['url'],detail='auto') for b in content[1:]]
    if actual!=expected:deny()
    if images:
        if len(actual)!=1+len(images):deny()
        for block,meta in zip(actual[1:],images,strict=True):
            url=block['image_url'] if openai else block['image_url']['url']
            tab=run.tables[meta['ref']]
            if tab.get('local_only') or url!='data:image/png;base64,'+tab['png']:deny()
    data=json.loads(actual[0]['text'] if images else actual,object_pairs_hook=unique_object)
    if data.get('attached_images_in_order',[])!=images:deny()
    tables=set();methods=set()
    inert=run.workspace.authored_trees(data)
    def collect(value):
        if id(value) in inert:return
        if isinstance(value,dict):
            ref=value.get('ref')
            if isinstance(ref,str) and ref in run.tables:
                if any(isinstance(value.get(k),(list,dict)) and value[k] for k in
                       ('rows','location_summary','structured_sample','extrema_rows','full_table_summary')):
                    tables.add(ref)
                if value.get('method') or value.get('code'):methods.add(ref)
            for v in value.values():collect(v)
        elif isinstance(value,list):
            for v in value:collect(v)
    collect(data)
    methods.update(k for k,v in data.get('prior_methods_by_ref',{}).items() if v.get('method'))
    refs=sorted(tables)
    findings={v['id']:v['revision'] for v in [*data.get('research_contributions',()),*data.get('requested_pages',())]
              if 'revision' in v and 'id' in v}
    passages=[v['ref'] for field in ('passages','source_passages','compare_passages','retained_passages','requested_pages')
              for v in data.get(field,()) if v.get('ref','').startswith('p')]
    if role=='composer' and run.assessment:
        passages.extend(k for k,n in run.assessment.ref_citations.items()
                        if k.startswith('p') and any(row['citation']==n for row in data.get('evidence_lines',())))
    run.event('verified_wire',role=role,processing=processing(),tables=refs,methods=sorted(methods),
              findings=findings,passages=sorted(set(passages)),
              history=[k for k in refs if run.tables[k]['version'].get('retained_from')],
              discoverable=list(data.get('history_index',{})),
              choices=[v['prior_entry'] for v in data.get('prior_choices_not_evidence',())],
              feedback=len(data.get('recent_tools',[])),images=[m['ref'] for m in images])
