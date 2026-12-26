"""Presentation boundary for live turns. Never forward a diagnostic event."""
import re


def milestone(event):
    kind=event['event']
    if kind=='request_context':
        sources=[]
        if event.get('archive_years'):sources.append('season archive')
        if event.get('pg_state')=='reader verified':sources.append('PostgreSQL')
        if sources:return 'Checked local data coverage: '+' and '.join(sources)+'.'
    if kind=='coordinate' and event.get('phase')=='initialize' and event.get('action')=='plan':
        return 'Identified the question and its scope.'
    if kind=='reuse_table':return 'Using a prior calculation from this conversation.'
    if kind=='assessment_unavailable':return 'Independent review did not finish. Any new calculations are provisional.'
    if kind=='analysis_deferred':return 'The required source evidence is missing; dependent calculations are on hold.'
    if kind=='research_round':return 'Investigating external sources.'
    if kind=='discovery_filter':return f"Found {event['hits']} search hits; {event['eligible']} eligible for review. Headlines are not evidence."
    if kind=='web_send' and event['stage']=='provider_fetch':return 'Requesting Markdown for the selected page from DeepSeek Fetch.'
    if kind=='document_available' and event['representation'] in ('DeepSeek Search content','DeepSeek Search page content','DeepSeek Fetch Markdown'):
        return f"{event['representation']}: {event['retained_chars']:,} characters available for inspection."
    if kind=='artifact':
        return {'provider excerpt':'Selected a provider excerpt for review, not an independent original.',
                'original passage':'Selected a passage from the original for review.',
                'knowledge record':'Found a local record to check.'}.get(event.get('artifact_type'))
    if kind=='result' and 'missing' not in event:return 'Completed a scoped statistical measurement.'
    if kind=='analytics_tool' and event.get('status')=='ok':
        return {'resolve_entity':'Found directory candidates.', 'inspect_schema':'Checked the available data fields.'}.get(event.get('tool'))
    if kind=='analysis_result' and not event.get('local_only'):
        if event.get('figure'):return 'Generated a figure. Checking it against the measurements.'
        if event['source']=='python':return 'Completed an analysis in Python.'
        label={'parquet':'season archive','postgres':'PostgreSQL','artifacts':'earlier results'}.get(event['source'],'local data')
        return f'Statistical query complete · {label}.'
    if kind in ('analytical_repair','continue','tool_request'):return 'Investigating a remaining gap.'
    if kind=='acquisition_stop' and event.get('reason')=='finish_now':return 'Finishing with the work already completed.'
    if kind=='role':
        if event.get('contract') in ('OrderChoice','Reorder'):return 'Arranging the batting order.'
        if event.get('contract')=='Proofread':return 'Checking the final comparison and explanation.'
        return {'semantic_interpreter':'Understanding your question and its scope.',
                'judge':'Checking the evidence against your question.',
                'composer':'Writing the answer.', 'analytics':'Working on the statistical analysis.'}.get(event['role'])


def provisional(ref, table):
    """Tiny local-desk sample of computed values, not prose, raw rows or a publisher excerpt."""
    if table.get('local_only') or not table['rows']:return None
    fields=table['columns']
    # Never forward arbitrary text cells (including copied source content),
    # nested results, scripts, raster bytes or the entire native artifact.
    rows=[]
    for row in table['rows'][:3]:
        cells={name:value for name,value in zip(fields,row) if type(value) in (int,float)
               and re.fullmatch(r'[\w .%()-]{1,48}',name)}
        if cells:rows.append(dict(list(cells.items())[:7]))
    return {'type':'sample','ref':ref,'source':table['source'],'years':table['years'],
            'total':len(table['rows']),'rows':rows,'figure':bool(table.get('png'))}
