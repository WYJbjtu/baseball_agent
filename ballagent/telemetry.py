"""Turn measurements only. No grants, prompts, result values or reasoning text."""
from collections import Counter
from hashlib import sha256
import json
import re
from . import model_errors, providers
from datetime import timedelta


# List price snapshot 2026-12-13 (nano-USD/token). Weekday peak is an
# estimate: public holidays and negotiated rates aren't in the local clock.
RATES={'deepseek-flash':(3,150,600),'deepseek-v4-pro':(22,660,1980)}


def deepseek_bound(model, input_bound, output_bound):
    """Peak nano-USD, assuming a cold cache and the entire completion budget."""
    _, miss, out = RATES[model]
    return 2 * (input_bound * miss + output_bound * out)


# Group by the request builder's fields, never values or user wording. Keep
# free-form keys and all fingerprints out of both wire events and the ledger.
CONTEXT_GROUPS = {
    'task': ('question','objective','user_request','current_request','requirements','reading_not_evidence',
             'outcomes','source_constraints','resolved_time_windows','request_utc','budget','steps_left'),
    'history': ('history_index','history_access','prior_choices_not_evidence','prior_support_by_entry',
                'selected_user_scope','earlier','earlier_turn','previous_scopes','resumed_user_requests',
                'conversation','archived_analyses_not_current','prior_user_scope'),
    'identity': ('entities','prior_ids','established_subject','selected_order','selection_context',
                 'club_names_not_membership','discovered_names_from_passages','ranked_subject_links'),
    'catalog': ('logical_schema','observed_logical_fields','source_catalog_not_evidence',
                'statcast_classification_not_coverage','available_sources','external_research'),
    'guidance': ('playbook_not_evidence','knowledge_guidance_not_evidence','lineup_capabilities_not_evidence',
                 'source_guide_not_evidence','baseball_vocabulary_not_evidence','shared_knowledge'),
    'methods': ('methods','analysis_methods','prior_methods_by_ref','input_methods','numeric_checks'),
    'evidence': ('artifacts','analysis_tables','analysis_inventory','requested_pages','native_rows','results',
                 'passages','evidence_lines','compare_passages','source_passages','requested_artifacts'),
    'research': ('research_contributions','research_objectives_not_evidence','other_finding_refs',
                 'reviewed_observations_not_evidence','judge_interpretations_not_evidence'),
    'feedback': ('recent_tools','format_errors','recovery','acquisition_feedback','recent_analytical_limitations',
                 'requested_context','review_delta','assessment_not_evidence'),
    'presentation': ('presentation_options_not_evidence','presentation_capabilities_not_evidence',
                     'requested_graphics','requested_visuals_minimum','attached_images_in_order','failed_selections'),
}
_CATEGORY = {name:group for group,names in CONTEXT_GROUPS.items() for name in names}


def prompt_usage(run, contract, instructions, content, schema, fmt, breakpoint):
    """UTF-8 of decoded prompt text, distinct from HTTP bytes and billed tokens.

    Count a repeat only when a complete section matches an earlier send in
    this turn. Two different previews may overlap without counting as repeats.
    """
    text = content[0]['text'] if isinstance(content,list) else content
    sizes, repeats = Counter(), Counter()
    fingerprints = set()
    def count(group, value):
        raw = value.encode()
        digest = sha256(group.encode()+b'\0'+raw).digest()
        fingerprints.add(digest)
        sizes[group] += len(raw)
        if digest in run.prompt_fingerprints:
            repeats[group] += len(raw)
    if fmt['type']=='json_schema':
        schema = json.dumps(fmt['schema'],ensure_ascii=False,separators=(',',':'))
    elif schema:
        instructions = instructions.removesuffix(schema)
    count('instructions',instructions)
    if schema:count('contract',schema)
    # Each top-level pair includes one delimiter byte. Count braces and
    # commas exactly even with escaped strings, image metadata or empty data.
    fields = json.loads(text)
    for k,v in fields.items():
        count(_CATEGORY.get(k,'state'),json.dumps({k:v},ensure_ascii=False,separators=(',',':'))[1:])
    sizes['state'] += 1 if fields else 2
    return dict(contract=contract,assessment_round=len(run.task.assessments),
                input_bytes=sum(sizes.values()),context_breakdown=dict(sizes),repeated_bytes=dict(repeats),
                prefix_bytes=sizes['instructions']+sizes['contract'] if breakpoint else 0),fingerprints


def estimate(send,utc):
    if send.get('settled') and send['model'] in providers.OPENAI:
        if 'cache_hit_tokens' not in send or 'cache_write_tokens' not in send:return None
        return providers.cost(send['model'],send['input_tokens'],send['output_tokens'],
                              send['cache_hit_tokens'],send['cache_write_tokens'])
    if not send.get('settled') or 'cache_hit_tokens' not in send or send['model'] not in RATES:return None
    hit,miss,out=RATES[send['model']]
    peak=utc.weekday()<5 and (1<=utc.hour<4 or 6<=utc.hour<10)
    cached=send['cache_hit_tokens']
    # Completion tokens already include reasoning.
    return (2 if peak else 1)*(cached*hit+(send['input_tokens']-cached)*miss+send['output_tokens']*out)


def timeline(events):
    """Wall intervals, not CPU time. Dispatch includes nested native operations;
    merge overlapping intervals before attributing the uncovered remainder.
    """
    from .progress import milestone
    first={};durations=Counter();intervals=[];native=[]
    def mark(name,event):first.setdefault(name,event['ms'])
    for e in events:
        kind=e['event'];end=e['ms'];duration=0
        if kind in ('worker_launch','worker_started','answer_token','answer_preview','assessment','composition','worker_received'):
            mark(kind,e)
        if 'progress' not in first and milestone(e):mark('progress',e)
        if (kind=='analysis_result' and not e.get('local_only') and e.get('rows') or kind=='result' and 'missing' not in e):mark('measurement',e)
        if kind=='artifact':mark('passage',e)
        if kind=='timing':
            stage=e['stage'];duration=e['elapsed_us']/1000
        elif kind=='model_end':
            stage='model_'+e['role'];duration=e['latency_ms']
        elif kind=='web_end':
            stage='web_'+e['stage'];duration=e['latency_ms']
        elif kind in ('knowledge_retrieval','context_retrieval'):
            stage=kind;duration=e['ms_local']
        else:continue
        durations[stage]+=duration
        interval=(max(0,end-duration),end)
        intervals.append(interval)
        if stage in ('postgres','parquet','artifacts','python','lookup'):native.append(interval)
    def occupied(spans):
        cursor=total=0
        for a,b in sorted(spans):
            total+=max(0,b-max(cursor,a));cursor=max(cursor,b)
        return total
    wall=max((e['ms'] for e in events),default=0)
    startup=first.get('worker_started',0)
    return {'first_ms':first,'stage_ms':{k:round(v,2) for k,v in durations.items()},
            'native_work_ms':round(sum(b-a for a,b in native),2),'native_wall_ms':round(occupied(native),2),
            'unattributed_ms':round(wall-occupied([(0,startup),*intervals]),2)}


def artifact_usage(events):
    """Turn-local identifiers only. Projection, serialization and reference are separate observations."""
    by_role={}; retrievals=[]; unavailable=Counter(); operations={}; available=[]; answer={}
    inspection_counts=Counter()
    local_only={}
    findings={}
    def finding(key,revision):
        if (isinstance(key,str) and re.fullmatch(r'f[0-9]{1,3}',key)
                and type(revision) is int and 1<=revision<=8):
            return findings.setdefault(f'{key}@{revision}',{})
        return {}
    identity_refs=[]
    def refs(values):
        return [v for v in values if isinstance(v,str) and re.fullmatch(r'[thpr]\d{1,3}',v)][:128]
    for e in events:
        kind=e['event']
        if kind=='history_inventory':
            available=refs(e['available'])
            unavailable.update(e['unavailable'].values())
        elif kind=='history_unavailable':
            unavailable[e['reason']]+=1
        elif kind=='history_retrieval':
            retrievals.append(dict(role=e['caller'],mapping=refs([e['handle'],e['ref']])))
            if e.get('repeated'):inspection_counts['already_loaded']+=1
        elif kind=='reference_inspect':
            inspection_counts['inspected']+=1
            if e.get('repeated'):inspection_counts['unchanged_pages']+=1
        elif kind=='decision_identity_binding':
            identity_refs.extend(refs([e['ref']]))
        elif kind=='decision_retained':
            answer['decision']={k:e[k] for k in ('decision_kind','slots','revision')}
        elif kind=='analysis_result':
            if e.get('inputs'):operations[e['ref']]=refs(e['inputs'])
            if e.get('local_only') and refs([e['ref']]):
                local_only[e['ref']]=e.get('local_reason','reason unavailable')
        elif kind in ('research_update','research_import') and 'revision' in e:
            record=finding(e.get('id',e.get('ref')),e['revision'])
            record.update(evidence=refs(e.get('refs',[])),operation=e.get('op','import'))
        elif kind=='research_projection':
            for key,revision in e['revisions'].items():
                record=finding(key,revision)
                projected=record.setdefault('projected',[])
                if e['role'] not in projected:projected.append(e['role'])
            if e.get('discoverable'):
                group=by_role.setdefault(e['role'],{})
                group['finding_index']=list(dict.fromkeys([*group.get('finding_index',()),*e['discoverable']]))[:64]
        elif kind=='research_review':
            finding(e['ref'],e['revision'])['assessment']=e['status']
        elif kind=='composition':
            for key,revision in e.get('finding_citations',{}).items():
                finding(key,revision)['citation_inserted']=True
        elif kind=='article_references':
            answer.update(citations=refs(e['cited']),components=refs(e['component_tables']))
        elif kind in ('artifact_projection','verified_wire','assessment'):
            role=e.get('role','judge')
            if role not in by_role:by_role[role]={}
            groups=by_role[role]
            if kind=='assessment':
                fields={'reviewed':e.get('table_use',{}), 'admitted':e.get('tables',[])}
            elif kind=='artifact_projection':
                fields={'projected':e['tables'],'offered':e['discoverable'],'methods':e['methods']}
            else:
                for key,revision in e.get('findings',{}).items():
                    roles=finding(key,revision).setdefault('serialized',[])
                    if role not in roles:roles.append(role)
                fields={'serialized_values':e.get('tables',[]),'serialized_history':e.get('history',[]),
                        'serialized_methods':e.get('methods',[]),'serialized_passages':e.get('passages',[]),
                        'serialized_index':e.get('discoverable',[]),'images':e.get('images',[])}
            for field,values in fields.items():
                if ids:=refs(values):
                    groups[field]=list(dict.fromkeys(groups.get(field,[])+ids))[:128]
            if e.get('choices'):
                groups['prior_entries']=sorted(set(groups.get('prior_entries',[])+e['choices']))[:12]
    result=dict(available=available,unavailable=dict(unavailable),retrieved=retrievals[:32],
                inputs=operations,local_only=local_only,findings=findings,identity_operands=list(dict.fromkeys(identity_refs)),
                roles={r:v for r,v in by_role.items() if v},**inspection_counts,**answer)
    return {k:v for k,v in result.items() if v}


def summary(run):
    sends=[];counts=Counter();status=reason=None;context_bytes={}
    for e in run.events:
        kind=e['event'];counts[kind]+=1
        if kind=='prompt_context':context_bytes[e['role']]=e['size']
        if kind=='model_send':
            p=e.get('parameters',{})
            sends.append({'provider':e.get('provider','deepseek'),'pricing_version':providers.VERSION,'role':e['role'],'model':e['model'],'ms':e['ms'],'max_output':e['max_output'],
                          'thinking':p.get('thinking',{}).get('type'),'effort':p.get('reasoning_effort',p.get('reasoning',{}).get('effort')),
                          'context_bytes':context_bytes.get(e['role']),'recovery':bool(e.get('recovery'))})
            if 'contract' in e:
                sends[-1].update(operation=e['contract'],wire_bytes=e['bytes'],
                    **{k:e[k] for k in ('contract','assessment_round','input_bytes','context_breakdown',
                                         'repeated_bytes','prefix_bytes') if k in e})
        elif sends and kind=='model_operation' and sends[-1]['role']==e['role']:
            sends[-1]['operation']=e['operation']
        elif sends and kind=='native_search':
            sends[-1]['server_searches']=e['searches']
        elif sends and kind=='schema_error' and sends[-1]['role']==e['role']:
            # Pydantic issue categories, not input values, arbitrary property
            # names, raw messages or provider reasoning.
            sends[-1]['issues']=[v['type'] for v in e['issues'][:4]]
        elif sends and kind in ('model_usage','model_end','model_completion','model_settled'):
            if kind=='model_settled':sends[-1]['settled']=True
            for k in ('input_tokens','ordinary_input_tokens','output_tokens','reasoning_tokens','cache_hit_tokens','latency_ms',
                      'response_model','cache_write_tokens','finish_reason','final_characters','reasoning_only'):
                if k in e:sends[-1][k]=e[k]
        elif sends and (failure:=model_errors.diagnostic(e)):
            category=failure.pop('kind')
            sends[-1].update(failure=category if kind=='transport_error' else e.get('code',kind),
                             failure_kind=category, **failure)
        elif sends and kind in ('model_refusal','model_interrupted','phase_deadline'):
            sends[-1]['failure']=kind
        elif kind=='objective_terminal':
            from .visual_delivery import terminal
            result=terminal(run)
            status,reason=result['status'],result['reason']
        elif kind=='final' and e.get('reason') in ('cancelled','deadline','worker_error','worker_unavailable'):
            reason=e['reason']
    # A streamed draft / model output can precede loss of the worker.
    # The parent's final packet determines the actual delivery path.
    final=next((e.get('method') for e in reversed(run.events) if e['event']=='final'),None)
    completed=bool(counts['composition']) and final in ('composer','composer guidance','composer checkpoint')
    diagnostics={}
    if usage:=artifact_usage(run.events):diagnostics['artifacts']=usage
    for e in run.events:
        if e['event']=='assessment':
            diagnostics['table_dispositions']=dict(Counter(e.get('table_use',{}).values()))
            diagnostics['admitted']=len(e.get('tables',()))+len(e.get('accepted',()))+len(e.get('cited',()))
        if e['event']=='worker_lost':diagnostics['worker_exit']=e.get('exit_code')
    for send in sends:
        send['estimated_nano_usd']=estimate(send,run.requested_at+timedelta(milliseconds=send['ms']))
    return {'outcome':status,'stop':reason,'latency_ms':max((e['ms'] for e in run.events),default=0),
            'timeline':timeline(run.events),'parallel_waves':counts['ready_wave'],
            'native_reuse':counts['analysis_reuse'],'metadata_reuse':counts['metadata_reuse'],
            'tool_stalls':sum(e['event']=='analytics_tool' and bool(e.get('stalled')) for e in run.events),
            'interrupted_sends':counts['model_interrupted'],
            'composed':completed,'delivery_method':final,'composition_generated':bool(counts['composition']),
            'sql_interruptions':counts['sql_interrupted'],'review_corrections':counts['review_correction'],
            'capacity_stops':counts['model_capacity_stop'],'assessment_count':counts['assessment'],**diagnostics,
            'replans':max(0,counts['plan']-1),'research_rounds':counts['research_round'],
            'research_stops':[e['reason'] for e in run.events if e['event']=='research_stop' and e.get('reason') in ('research_limit','no_progress','acquisition_deadline')],
            'sql_executions':counts['sql_execution'],'python_executions':counts['python_execution'],
            'search_hits':sum(e['hits'] for e in run.events if e['event']=='discovery_filter'),
            'eligible_hits':sum(e['eligible'] for e in run.events if e['event']=='discovery_filter'),
            'web_failures':counts['web_stop']+counts['read_stop'],'model_errors':sum(not s.get('settled') for s in sends),
            'finding_updates':sum(e['event']=='research_update' and 'revision' in e for e in run.events),
            'finding_rejections':sum(e['event']=='research_update' and 'error' in e for e in run.events),
            'finding_reviews':counts['research_review'],'finding_projection_omissions':counts['research_projection_omitted'],
            'review_skips':counts['research_review_skipped'],'unregistered_results':counts['result_unregistered'],
            'omitted_inspections':counts['inspection_omitted'],'reduced_inspections':counts['inspection_reduced'],
            'selection_failures':counts['order_selection_unavailable'],'binding_corrections':counts['order_binding_issue'],
            'schema_errors':counts['schema_error'],'assessment_unavailable':counts['assessment_unavailable'],
            'phase_deadlines':counts['phase_deadline'],
            'assistance_requests':counts['tool_request'],'assistance_delegations':counts['assistance_delegated'],
            'editorial_checks':counts['editorial_check']+counts['editorial_redraft'],
            'editorial_redrafts':counts['editorial_redraft'],
            'generation_recoveries':counts['generation_recovery'],'model_sends':sends,
            'estimated_model_nano_usd':sum(s['estimated_nano_usd'] or 0 for s in sends),
            'unpriced_sends':sum(s['estimated_nano_usd'] is None for s in sends)}
