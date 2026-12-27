"""A turn-wide intersection of grants, applied to every role in a mixed run.

Only trusted tools create tables, release views and attachment handles. Scope is
established by acquisition and native lineage, never by searching prose for words.
"""
from . import knowledge_runtime, retrosheet
from .providers import common
from .runtime import Stop


def allowed_table(run,table):
    from .foundation_reader import logs_allowed
    version=table.get('version',{})
    if version.get('processing')!='common' or version.get('register_identity'):return False
    if table.get('source')=='Retrosheet':
        return retrosheet.available(run) and version.get('credit')==retrosheet.CREDIT
    if table.get('source') not in ('parquet','artifacts','python'):return False
    if version.get('source_relations')!=['logs']:return False
    if version.get('packaged_retrosheet') and not retrosheet.available(run):return False
    if version.get('retrosheet'):return logs_allowed(run)
    return bool(version.get('packaged_retrosheet'))


def history_view(run,tables):
    """Produce one auditable context treatment from independently sealed tables."""
    if common() and any(t.get('local_only') or not allowed_table(run,t) for t in tables.values()):
        raise Stop('history outside common processing permission')
    rows=[{k:t[k] for k in ('years','code','columns','rows')} for t in tables.values()]
    from copy import deepcopy
    run.common_history=deepcopy(rows)
    return rows


def authorize(run,data):
    """Fail before provider-specific serialization, even on a DeepSeek handoff."""
    if not common():return
    def deny():
        raise Stop('context outside common processing permission')
    if (not run.product_meter or run.knowledge_local or run.strict_campaign or run.rag_campaign
            or run.pg_inventory or run.results or run.prior_originals or run.discoveries):
        deny()
    if run.context.prior and run.context.prior.get('processing')!='common':deny()
    if data.get('results') or data.get('native_rows') or data.get('passage_representations'):deny()
    for doc in run.documents.values():
        if not (doc.records and doc.fetched_from==retrosheet.SOURCE and retrosheet.available(run)):deny()
    for p in run.passages:
        if not knowledge_runtime.source_allowed(run,p):deny()
        if p.knowledge:
            if not knowledge_runtime.intact(p.native(),active=True):deny()
        elif p.fetched_from!=retrosheet.SOURCE:deny()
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
            # Judge may see only the standard opaque inventory entry so it
            # can ask for a different aggregate without seeing private cells.
            from .artifacts import preview
            if view!=preview(ref,t,limit=0):deny()
        elif 'rows' in view:
            start=view.get('offset',0)
            if (type(start)!=int or start<0 or view.get('columns')!=t['columns']
                    or view['rows']!=t['rows'][start:start+len(view['rows'])]):deny()
    def check(value):
        if isinstance(value,(tuple,list)):
            for item in value:check(item)
        elif isinstance(value,dict):
            if (value.get('local_only') or value.get('register_identity') or value.get('statcast_R')
                    or value.get('statcast_competition_years_not_census') or value.get('pitches_all_null')
                    or value.get('local_knowledge_build') or value.get('png')):
                deny()
            ref=value.get('ref')
            if isinstance(ref,str) and ref in run.tables and run.tables[ref].get('local_only'):
                if value.keys() & {'rows','columns','method','structured_sample','figure','labels'}:deny()
            for item in value.values():check(item)
    check(data)
