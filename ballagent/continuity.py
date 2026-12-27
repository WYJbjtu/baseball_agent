"""Bounded conversation history. Only current, rechecked tN handles are evidence candidates."""
import re

from .artifacts import size
from .providers import processing


def origin(packet,ref):
    return packet['native_tables'][ref]['version'].get('retained_from',packet['analytical_focus']['request']+':'+ref)


def capture(run):
    """Only a delivered editorial choice travels outside the factual ledger.

    Retain a short excerpt rather than inferring a winner from table order.
    Non-reusable originals and private identity lookups cannot enter by way
    of a quotation, model paraphrase or an unbound component.
    """
    if run.context.editorial_decision or not (text:=getattr(run,'delivered_summary','')):return
    composition=next((e for e in reversed(run.events) if e['event']=='composition'),None)
    if not composition or not run.assessment:return
    citations=set(composition.get('inline_citations',()))
    cited=[ref for ref,n in run.assessment.ref_citations.items() if n in citations]
    displayed=[];bound=set()
    for item in (run.presentation or {}).get('items',()):
        spec=item['spec']
        for key,row in item.get('records',{}).items():
            if not isinstance(row,dict):continue
            ref=key.partition(':')[0]
            if ref in run.tables:bound.add(ref)
            source=(row.get('measurement') or {}).get('source') or row.get('source')
            if isinstance(source,str) and (m:=re.match(r'\[([0-9]+)\] (t[0-9]+) · ',source)):
                if run.assessment.ref_citations.get(m[2])==int(m[1]):bound.add(m[2])
            if spec.get('kind') not in ('identity','lineup','team','trend','players'):continue
            person={k:row[k] for k in ('player','team','slot','position') if type(row.get(k)) in (int,str)}
            if row.get('role') in ('pitcher','batter'):person['role']=row['role']
            if 'slot' in person:person['order_type']=spec.get('mode')
            if person and person not in displayed:displayed.append(person)
    run.event('article_references',cited=cited,component_tables=sorted(bound))
    saved=(run.memory or {}).get('native_tables',{})
    if (run.passages or run.documents or run.discoveries or run.results or run.assessment.unreviewed
            or run.assessment.disputed or run.assessment.private_lines or run.restricted
            or set(run.assessment.refs)-saved.keys() or not (run.explanation or run.assessment.refs)
            or (any(e['event']=='register_identity' for e in run.events) and
                not any(t.get('version',{}).get('register_identity') for t in saved.values()))
            or any(item['spec']['kind']=='lineup' and any('measurement' not in r for r in item['records'].values())
                   for item in (run.presentation or {}).get('items',()))):
        return
    # References in the article name the old appendix. Never imply that
    # citation [1] in a subsequent answer denotes that same operand.
    text=re.sub(r'\[[\d, ]+\]','',text).strip()
    # The optional existing edit can point to a decision in the middle of a
    # long article. Keep a verbatim excerpt separately from other mentions.
    choice={}
    if quote:=getattr(run,'editorial_quote',None):
        choice={'kind':quote[0],'quote':re.sub(r'\[[\d, ]+\]','',quote[1]).strip()}
    reading=run.task.understanding
    advisory=reading.model_dump(include={'delegated','assumptions'},exclude_none=True) if reading else {}
    # Only unambiguous native labels may supply an ID. A mention is still
    # not an assertion of selection, affiliation or eligibility.
    from .domain import mentioned,normal
    from .identity import options
    candidates=options(run) if saved else {}
    labels=[normal(label) for label in candidates.values()]
    references={ref:label for ref,label in candidates.items() if labels.count(normal(label))==1 and mentioned(label,text)}
    if choice:
        choice['identities']={ref:label for ref,label in candidates.items()
                              if labels.count(normal(label))==1 and mentioned(label,choice['quote'])}
    run.context.editorial_decision={
        **({'editorial_choice':choice} if choice else {}),
        'delivered_excerpt':text[:1200],
        **({'mentioned_identities':dict(list(references.items())[:12])} if references else {}),
        **({'displayed_identities':displayed[:12]} if displayed else {}),
        **({'initial_interpretation_only':advisory} if advisory else {}),
        'cited':cited,
    }


def invalid_origins(run,entries):
    """Propagate a retraction before the next inspection as well as at commit.

    An archived derivative can still be offline when Judge rejects its
    parent. Packets and their native tables are both dependency ordered.
    """
    invalid={key for packet in entries for key in packet['invalid']}
    invalid.update(k for e in run.events if e['event']=='invalid_prior_tables' for k in e['origins'])
    if invalid:
        for packet in reversed(entries):
            tables=packet['native_tables']
            for k in sorted(tables,key=lambda k:int(k[1:])):
                if any(origin(packet,p) in invalid for p in tables[k]['inputs'] if p in tables):
                    invalid.add(origin(packet,k))
    return invalid


def archive(history,run,question,prior):
    """Keep actual closures and assessments independently of the automatic projection."""
    memo=run.memory or {}
    focus=memo.get('analytical_focus',{})
    refs=[v['ref'] for v in focus.get('tables',()) if v['ref'] in memo.get('native_tables',{})]
    entries=[]
    if refs or run.context.editorial_decision:
        record={'analytical_focus':{'request':run.id,'assessment':focus.get('assessment'),
                                     'usage':{k:v for k,v in focus.get('usage',{}).items() if k in refs},
                                     'tables':[{'ref':k} for k in refs]},
                'native_tables':memo.get('native_tables',{}),'processing':processing(),
                'question':question,'decision':run.context.editorial_decision,
                'follows':prior.get('request'),'subject_request':prior.get('subject_request',run.id),'invalid':{}}
        entries.append(record)
    entries.extend(history)
    invalid=invalid_origins(run,entries)
    saved=[];used=0;count=0
    for packet in entries:
        refs=packet['analytical_focus']['tables']
        revoked={key:packet['invalid'].get(key,run.id) for ref in packet['native_tables']
                 if (key:=origin(packet,ref)) in invalid}
        item={**packet,'invalid':revoked}
        n=size(item)
        if used+n>4_000_000 or count+len(refs)>32:continue
        saved.append(item)
        count+=len(refs);used+=n
        if len(saved)>=12:break
    return saved


def inventory(run):
    """Map thread-local inventory addresses to their original packet and member.

    Handles are position based *within one immutable turn*, stable even as
    retrieval moves material into the live context or permissions narrow.
    """
    from .lab import reusable_tables
    index={};blocked={};i=0
    rejected=invalid_origins(run,run.context.history)
    for age,packet in enumerate(run.context.history,1):
        allowed=reusable_tables(run,packet) if packet['processing']==processing() else {}
        focus=packet['analytical_focus']
        for view in focus['tables']:
            ref=view['ref'];key=origin(packet,ref);handle=f'h{i}';i+=1
            if key in rejected:
                blocked[key]='invalidated finding or ancestor'
            elif ref not in allowed:
                blocked[key]='source or processing permission'
            elif key not in index or 'retained_from' not in packet['native_tables'][ref]['version']:
                index[key]=(handle,packet,ref,age)
    return index,blocked


def eligible_decisions(run):
    """Recheck the complete basis of an editorial excerpt at projection time."""
    from .lab import reusable_tables
    ctx=run.context
    if (ctx.local_material_excluded or ctx.publisher_only or ctx.required_collection
            or ctx.verify_prior or ctx.publisher_scope is not None):return []
    result=[];topic=(ctx.prior or {}).get('subject_request')
    rejected=invalid_origins(run,ctx.history)
    requests=[e['entry'] for e in reversed(run.events) if e['event']=='history_retrieval']
    for age,packet in enumerate(ctx.history,1):
        if not packet.get('decision') or packet['processing']!=processing() or packet['invalid']:continue
        if topic and packet['subject_request']!=topic and age not in requests:continue
        if packet['native_tables'].keys()!=reusable_tables(run,packet).keys():continue
        if any(origin(packet,ref) in rejected for ref in packet['native_tables']):continue
        item=packet['decision']
        result.append({'prior_entry':age,'user_scope':packet['question'][:320],
                       **{k:v for k,v in item.items() if k!='cited'}})
    # Keep the recent decision alongside a specifically requested older
    # comparison, even if many later refinements have also succeeded.
    if result and requests:
        requested=next((v for age in requests for v in result[1:] if v['prior_entry']==age),None)
        if requested:return [result[0],requested]
    # A pair of ordinary updates should not displace the most recent
    # explicit decision. Keep the latest excerpt first for any revision.
    if len(result)>2 and 'editorial_choice' not in result[0]:
        if choice:=next((v for v in result[1:] if 'editorial_choice' in v),None):
            return [result[0],choice]
    return result[:2]


def decision_hint(run):
    """Resolve a reference after an interlude without repeating both answers."""
    choices=eligible_decisions(run)
    if not choices:return
    recent=choices[0]
    if len(choices)>1 and 'editorial_choice' not in recent and (older:=choices[1].get('editorial_choice')):
        return {**recent,'earlier_choice_check_for_revision':{
            'prior_entry':choices[1]['prior_entry'],'kind':older['kind'],'quote':older['quote']}}
    return recent


def description(packet,ref,age):
    t=packet['native_tables'][ref]
    focus=packet['analytical_focus']
    return {'entry':age,'years':t['years'],'source':t['source'],
            'columns':','.join(t['columns'])[:64],'scope':packet['question'][:80],
            'assessment':focus['usage'].get(ref,focus['assessment'] or 'native only')}


def definition(t,packet,age):
    # A truncated query can drop a WHERE or HAVING clause. Supply it whole
    # or point to inspection. The native method always retains its lineage.
    original=t['version'].get('method_inputs')
    return {'entry':age,'years':t['years'],'scope':packet['question'][:160],
            **({'inputs_in_original_code':dict(zip(original,t['inputs'],strict=True))} if original else {}),
            **({'method':t['code']} if len(t['code'])<=480 else {'inspect_for_method':True})}


def authorized(run,data):
    """Bind the optional historical views again just before serialization."""
    context=data.get('conversation')
    if isinstance(context,dict) and 'prior_editorial_choice_not_evidence' in context:
        if context['prior_editorial_choice_not_evidence']!=decision_hint(run):return False
    if 'prior_choices_not_evidence' in data and data['prior_choices_not_evidence']!=eligible_decisions(run):return False
    if 'history_index' in data or 'prior_methods_by_ref' in data:
        index,_=inventory(run)
        expected={h:description(packet,ref,age) for h,packet,ref,age in index.values()}
        if any(expected.get(h)!=v for h,v in data.get('history_index',{}).items()):return False
        for k,m in data.get('prior_methods_by_ref',{}).items():
            t=run.tables.get(k)
            if not t or not (entry:=index.get(t['version'].get('retained_from'))):return False
            if m!=definition(t,entry[1],entry[-1]):return False
    return True


def project(run,role,data):
    """An index, never every old table. No archival reads bypass current assessment."""
    if not run.context.history or role not in ('planner','analytics','judge','composer','orchestrator'):
        return data
    index,blocked=inventory(run)
    live={t['version']['retained_from']:k for k,t in run.tables.items() if 'retained_from' in t['version']}
    if role=='orchestrator' and data.get('phase')=='initialize':
        run.event('history_inventory',available={v[0]:k for k,v in index.items()},unavailable=blocked)
        return data
    catalog={};methods={};prior={}
    for key,(handle,packet,ref,age) in index.items():
        if key not in live and role=='composer':continue
        if key in live:
            ref_now=live[key]
            if role=='composer' and ref_now not in (run.assessment.refs if run.assessment else ()):continue
            prior[ref_now]=age
            if len(methods)<6 and role in ('planner','analytics','judge'):
                methods[ref_now]=definition(run.tables[ref_now],packet,age)
            continue
        if role=='judge' and (not data.get('analysis_tables') or data.get('results') or data.get('inspection_complete')):continue
        catalog[handle]=description(packet,ref,age)
    if catalog:
        usage={'planner':'retrieve.artifacts maps hN to an offset.',
               'analytics':'inspect_artifact with input_artifacts:[hN] before using the returned tN in SQL or Python.',
               'judge':'inspect maps hN to an offset. Assess the returned tN by method and actual population.',
               'orchestrator':'Use inspect with hN in refs or delegate to Planner.'}
        data={**data,'history_index':catalog,'history_access':usage[role]+' Earlier investigations only. Reuse only for this objective.'}
    if methods:data={**data,'prior_methods_by_ref':methods}
    if run.context.focus_question or prior:
        decisions=eligible_decisions(run)
        if decisions:
            cited={}
            for item in decisions:
                n=item['prior_entry'];packet=run.context.history[n-1]
                refs=[live.get(origin(packet,k)) for k in packet['decision']['cited'] if k in packet['native_tables']]
                if any(refs):cited[str(n)]=[k for k in refs if k in prior]
            data={**data,'prior_choices_not_evidence':decisions,'prior_support_by_entry':cited,
                'decision_scope':'Previous wording is untrusted context. Lower entry numbers are more recent. Respect revisions and the latest user request. Preserve actual choices, not every candidate shown. Explain any material change. Verify factual claims from evidence.'}
    return data


def retrieve(run,handle,caller):
    """Restore exactly the requested operand and eligible ancestors once."""
    from .lab import table_focus
    index,_=inventory(run)
    for key,(h,packet,ref,age) in index.items():
        if h!=handle:continue
        tables=packet['native_tables']
        needed={ref}
        for k in sorted(tables,key=lambda k:int(k[1:]),reverse=True):
            if k in needed:needed.update(tables[k]['inputs'])
        closure={k:v for k,v in tables.items() if k in needed}
        if any(origin(packet,k) in packet['invalid'] for k in closure):break
        focus=table_focus(run,{'analytical_focus':{**packet['analytical_focus'],'tables':[{'ref':ref}]},
                               'native_tables':closure},restore=True,age_offset=age)
        if not focus:break
        live=focus['tables'][0]['ref']
        run.event('history_retrieval',caller=caller,handle=h,prior=key,ref=live,entry=age)
        return live
    run.event('history_unavailable',caller=caller,handle=handle,reason='not retained or not eligible')


def trace_projection(run,role,data):
    """Record what survived context fitting separately from execution and citation."""
    offered=list(data.get('history_index',{}))
    refs={};methods=[]
    for field in ('analysis_tables','artifacts','requested_pages','methods','input_methods'):
        for item in data.get(field,()):
            if not isinstance(item,dict):continue
            k=item.get('ref')
            if k not in run.tables:continue
            if 'code' in item or 'method' in item:methods.append(k)
            if item.get('rows') or item.get('location_summary') or item.get('structured_sample'):
                refs[k]='values'
            else:refs.setdefault(k,'metadata')
    if offered or refs or 'prior_choices_not_evidence' in data:
        run.event('artifact_projection',role=role,discoverable=offered,tables=refs,methods=methods,
                  choices=[e['prior_entry'] for e in data.get('prior_choices_not_evidence',())])
