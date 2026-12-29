"""Bounded conversation history. Only current, rechecked tN handles are evidence candidates."""
import re

from .artifacts import ARCHIVE_BYTES, ARCHIVE_REFS, size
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
    if not run.assessment or not (composition or getattr(run,'delivered_order',None)):return
    composition=composition or {}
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
    run.event('article_references',cited=list(cited),component_tables=sorted(bound))
    saved=(run.memory or {}).get('native_tables',{})
    if (run.passages or run.documents or run.discoveries or run.results or run.assessment.unreviewed
            or run.assessment.disputed or run.assessment.private_lines or run.restricted
            or set(run.assessment.refs)-saved.keys() or not (run.explanation or run.assessment.refs)
            or (any(e['event']=='register_identity' for e in run.events) and
                not any(t.get('version',{}).get('register_identity') for t in saved.values()))):
        return
    from . import decisions, editorial
    order=decisions.chosen_order(run,text)
    if getattr(run,'delivered_order',None) and not order and run.delivered_order['spec']['mode']!='recorded':
        return  # display-only names are not article evidence
    if order:
        # This can be a measurement-backed choice without a mounted card.
        # Keep independent pointers to its basis, never a copy of the values.
        for slot in order['slots']:
            if (ref:=slot.get('operand',{}).get('original_ref')) and ref in saved and ref not in cited:
                cited.append(ref)
        if getattr(run,'delivered_order',None):
            text=text.removeprefix(editorial.order_text(run.delivered_order)).strip()
        displayed=[r for r in displayed if 'slot' not in r]
    # References in the article name the old appendix. Never imply that
    # citation [1] in a subsequent answer denotes that same operand.
    text=re.sub(r'\[[\d, ]+\]','',text).strip()
    if len(text)>1200:text=text[:780]+' … '+text[-410:]
    # The optional existing edit can point to a decision in the middle of a
    # long article. Keep a verbatim excerpt separately from other mentions.
    choice={}
    if quote:=getattr(run,'editorial_quote',None):
        choice={'kind':quote[0],'quote':re.sub(r'\[[\d, ]+\]','',quote[1]).strip()}
    reading=run.task.understanding
    advisory=reading.model_dump(include={'delegated','assumptions'},exclude_none=True) if reading else {}
    # Only unambiguous native labels may supply an ID. A mention is still
    # not an assertion of selection, affiliation or eligibility.
    from .identity import options
    candidates=options(run,limit=None if choice else 60) if saved or choice else {}
    references=decisions.named_choices(candidates,text)
    if choice:
        matches=decisions.named_choices(candidates,choice['quote'])
        choice['identities']=dict(list(matches.items())[:24])
        if choice['kind']=='selection' and 1<=len(matches)<=24:
            choice['selected_subjects']=list(matches)
            if len(matches)==1:choice['selected_subject']=next(iter(matches))
    prior=None
    if order and run.context.focus_question and (entry:=(run.context.prior_lineup or {}).get('entry_request')):
        from .lineups import prior_order
        if {s['player'] for s in order['slots']}.intersection(p['player'] for p in prior_order(run).values()):
            prior=entry
    # Explanations can quote a name or paraphrase a prior finding without
    # importing its table. Carry disclosure dependencies through those turns
    # separately from evidence citations and from the order revision chain.
    dependencies=set()
    for packet in prior_context(run):
        if packet['native_tables']:dependencies.add(packet['analytical_focus']['request'])
        dependencies.update(packet['decision'].get('disclosure_basis',()))
    run.context.editorial_decision={
        **({'disclosure_basis':sorted(dependencies)} if dependencies else {}),
        **({'editorial_choice':choice} if choice else {}),
        **({'ordered_selection':order} if order else {}),
        **({'order_basis':prior} if prior else {}),
        'delivered_excerpt':text[:1200],
        **({'mentioned_identities':dict(list(references.items())[:12])} if references else {}),
        **({'displayed_identities':displayed[:12]} if displayed else {}),
        **({'initial_interpretation_only':advisory} if advisory else {}),
        'cited':cited,
    }
    if choice or order:
        run.event('decision_retained',decision_kind='order' if order else choice['kind'],
                  slots=len(order['slots']) if order else 0,support=cited,revision=bool(order and prior))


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


def reviewed_packet(run,packet):
    """Apply newly scoped withdrawals before any read, including offline children.

    Retain the original operand for provenance and permission checks, never as
    standalone support. Excerpts from before a retraction cannot be certified at
    column granularity.
    """
    from .contributions import closures, restrict
    tables=packet['native_tables']
    for event in run.events:
        if event['event']!='invalid_prior_columns':continue
        for ref,table in tables.items():
            if positions:=event['origins'].get(origin(packet,ref)):
                if tables is packet['native_tables']:tables=tables.copy()
                tables[ref]=restrict(table,positions)
    if tables is not packet['native_tables']:
        packet={**packet,'native_tables':tables}
        if packet['analytical_focus']['request']!=run.id:packet['decision']=None
    return packet, closures(tables)[0]


def archive(history,run,question,prior):
    """Keep actual closures and assessments independently of the automatic projection."""
    memo=run.memory or {}
    focus=memo.get('analytical_focus',{})
    refs=[v['ref'] for v in focus.get('tables',()) if v['ref'] in memo.get('native_tables',{})]
    entries=[]
    if len(refs)>ARCHIVE_REFS:
        # Do not discard a whole packet because its focus would exhaust all
        # addresses. Actual dependencies remain attached for revalidation.
        keep=set([k for k in memo['native_tables'] if k in refs][:ARCHIVE_REFS])
        refs=[k for k in refs if k in keep]
    if refs or run.context.editorial_decision:
        record={'analytical_focus':{'request':run.id,'assessment':focus.get('assessment'),
                                     'usage':{k:v for k,v in focus.get('usage',{}).items() if k in refs},
                                     'tables':[{'ref':k} for k in refs]},
                'native_tables':memo.get('native_tables',{}),'processing':processing(),
                'question':question,'decision':run.context.editorial_decision,
                'follows':prior.get('request'),'subject_request':prior.get('subject_request',run.id),'invalid':{}}
        if memo.get('research_content'):record['research_content']=memo['research_content']
        entries.append(record)
    entries.extend(history)
    invalid=invalid_origins(run,entries)
    saved=[];used=2;count=0  # enclosing list
    for packet in entries:
        packet,_=reviewed_packet(run,packet)
        refs=packet['analytical_focus']['tables']
        revoked={key:packet['invalid'].get(key,run.id) for ref in packet['native_tables']
                 if (key:=origin(packet,ref)) in invalid}
        item={**packet,'invalid':revoked}
        n=size(item)+int(bool(saved))
        if used+n>ARCHIVE_BYTES or count+len(refs)>ARCHIVE_REFS:continue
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
    index={};blocked={};i=0;dependencies=[];annotated=set()
    rejected=invalid_origins(run,run.context.history)
    for age,packet in enumerate(run.context.history,1):
        packet,quarantined=reviewed_packet(run,packet)
        allowed=reusable_tables(run,packet) if packet['processing']==processing() else {}
        for ref in quarantined:
            allowed.pop(ref,None)
            blocked[origin(packet,ref)]='withdrawn contribution or dependent calculation'
        focus=packet['analytical_focus']
        direct={view['ref'] for view in focus['tables']}
        # Retained operands already accompany exact derivatives. Provide
        # direct, permission-checked access after all ordinary focus handles.
        for ref in packet['native_tables']:
            if ref not in direct:dependencies.append((packet,age,ref,allowed))
        for view in focus['tables']:
            ref=view['ref'];key=origin(packet,ref);handle=f'h{i}';i+=1
            if key in rejected or ref in quarantined:
                blocked[key]='invalidated finding or ancestor'
            elif ref not in allowed:
                blocked[key]='source or processing permission'
            elif key not in index or (key not in annotated and 'retained_from' not in packet['native_tables'][ref]['version']):
                index[key]=(handle,packet,ref,age)
                if packet['native_tables'][ref].get('annotations'):annotated.add(key)
    for packet,age,ref,allowed in dependencies:
        if i>=ARCHIVE_REFS:break
        key=origin(packet,ref)
        handle=f'h{i}';i+=1
        if key in rejected or key in blocked:continue
        if ref not in allowed:blocked[key]='source or processing permission'
        elif key not in index:index[key]=(handle,packet,ref,age)
    return index,blocked


def admitted_decisions(run):
    """Recheck the complete basis of an editorial excerpt at projection time."""
    from .lab import reusable_tables
    ctx=run.context
    if (ctx.local_material_excluded or ctx.publisher_only or ctx.required_collection
            or ctx.verify_prior or ctx.publisher_scope is not None):return []
    allowed={}
    rejected=invalid_origins(run,ctx.history)
    for packet in reversed(ctx.history):
        packet,_=reviewed_packet(run,packet)
        if not packet.get('decision') or packet['processing']!=processing() or packet['invalid']:continue
        if (basis:=packet['decision'].get('order_basis')) and basis not in allowed:continue
        if any(k not in allowed for k in packet['decision'].get('disclosure_basis',())):continue
        if packet['native_tables'].keys()!=reusable_tables(run,packet).keys():continue
        if any(origin(packet,ref) in rejected for ref in packet['native_tables']):continue
        allowed[packet['analytical_focus']['request']]=packet
    return list(allowed.values())


def eligible_decisions(run):
    from copy import deepcopy
    ctx=run.context
    result=[];topic=(ctx.prior or {}).get('subject_request')
    requests=[e['entry'] for e in reversed(run.events) if e['event']=='history_retrieval']
    admitted={p['analytical_focus']['request'] for p in admitted_decisions(run)}
    for age,packet in enumerate(ctx.history,1):
        if packet['analytical_focus']['request'] not in admitted:continue
        if topic and packet['subject_request']!=topic and age not in requests:continue
        item=packet['decision']
        active=(ctx.prior_lineup or {}).get('entry_request')
        if 'ordered_selection' in item and active and active not in admitted and age not in requests:
            continue  # a withdrawn amendment cannot reactivate an older proposal
        result.append({'prior_entry':age,'user_scope':packet['question'][:320],
                       **{k:deepcopy(v) for k,v in item.items() if k not in ('cited','order_basis','disclosure_basis')}})
    # Keep the recent decision alongside a specifically requested older
    # comparison, even if many later refinements have also succeeded.
    if result and requests:
        requested=next((v for age in requests for v in result[1:] if v['prior_entry']==age),None)
        if requested:return [result[0],requested]
    # A pair of ordinary updates should not displace the most recent
    # explicit decision. Keep the latest excerpt first for any revision.
    explicit={'editorial_choice','ordered_selection'}
    if len(result)>2 and not explicit.intersection(result[0]):
        if choice:=next((v for v in result[1:] if explicit.intersection(v)),None):
            return [result[0],choice]
    return result[:2]


def prior_context(run):
    """Earlier choices made available to this continuation, including revisions."""
    if not run.context.history:return
    entries={i for e in run.events if e['event']=='artifact_projection' for i in e.get('choices',())}
    if run.context.focus_question:
        entries.update(v['prior_entry'] for v in eligible_decisions(run))
    for i in sorted(entries):
        yield run.context.history[i-1]


def decision_hint(run):
    """Resolve a reference after an interlude without repeating both answers."""
    choices=eligible_decisions(run)
    if not choices:return
    recent=choices[0]
    if len(choices)>1 and 'ordered_selection' not in recent and 'ordered_selection' in choices[1]:
        return {**recent,'earlier_order_check_for_revision':choices[1]['ordered_selection']}
    if len(choices)>1 and 'editorial_choice' not in recent and (older:=choices[1].get('editorial_choice')):
        return {**recent,'earlier_choice_check_for_revision':{
            'prior_entry':choices[1]['prior_entry'],'kind':older['kind'],'quote':older['quote']}}
    return recent


def decision_support(packet,history):
    """A pure reorder may still depend on the original evaluated operands."""
    by_request={p['analytical_focus']['request']:p for p in history}
    seen=set()
    while packet and packet['analytical_focus']['request'] not in seen:
        seen.add(packet['analytical_focus']['request'])
        for ref in packet['decision']['cited']:
            if ref in packet['native_tables']:yield origin(packet,ref)
        packet=by_request.get(packet['decision'].get('order_basis'))


def description(packet,ref,age,brief=False):
    t=packet['native_tables'][ref]
    focus=packet['analytical_focus']
    scope=packet['question']
    columns=t['columns']
    item={'entry':age,'years':t['years'],'source':t['source'],
          'columns':','.join(columns[:6])+(',…' if len(columns)>6 else ''),
          'scope':scope[:80]+('…' if len(scope)>80 else ''),
          'assessment':focus['usage'].get(ref,focus['assessment'] or 'native only')}
    if t.get('annotations'):item['has_annotations']=True
    if not any(v['ref']==ref for v in focus['tables']):
        item.update(dependency_only=True,assessment='input only, reassess before use')
    if not brief:
        item['rows']=len(t['rows'])
        if t.get('inputs'):item['dependencies']=len(t['inputs'])
        # Resolve similarly titled scopes without shipping every program.
        filters=t['version'].get('filters')
        if filters and size(filters)<=180:item['filters']=filters
    return item


def definition(t,packet,age,views=()):
    # A truncated query can drop a WHERE or HAVING clause. Supply it whole
    # or point to inspection. The native method always retains its lineage.
    original=t['version'].get('method_inputs')
    included=next((v['ref'] for v in views if v.get('method')==t['code']),None)
    return {'entry':age,'years':t['years'],'scope':packet['question'],
            **({'inputs_in_original_code':dict(zip(original,t['inputs'],strict=True))} if original else {}),
            **({'method_ref':included} if included else
               {'method':t['code']} if len(t['code'])<=480 else {'inspect_for_method':True})}


def authorized(run,data):
    """Bind the optional historical views again just before serialization."""
    context=data.get('conversation')
    if isinstance(context,dict) and 'prior_editorial_choice_not_evidence' in context:
        if context['prior_editorial_choice_not_evidence']!=decision_hint(run):return False
    if 'prior_choices_not_evidence' in data and data['prior_choices_not_evidence']!=eligible_decisions(run):return False
    if previous:=data.get('presentation_options_not_evidence',{}).get('prior_proposal'):
        from .lineups import prior_choices
        if previous!=dict(slots=prior_choices(run),vs=(run.context.prior_lineup or {}).get('vs')):return False
    if (run.context.prior_lineup or {}).get('entry_request') and any(
            s.get('previous_slot') for s in data.get('selected_order',{}).get('slots',())):
        from .lineups import prior_order
        if not prior_order(run):return False
    if 'history_index' in data or 'prior_methods_by_ref' in data:
        index,_=inventory(run)
        expected={h:(packet,ref,age) for h,packet,ref,age in index.values()}
        for h,v in data.get('history_index',{}).items():
            if h not in expected or all(v!=description(*expected[h],brief=b) for b in (False,True)):return False
        for k,m in data.get('prior_methods_by_ref',{}).items():
            t=run.tables.get(k)
            if not t or not (entry:=index.get(t['version'].get('retained_from'))):return False
            if m!=definition(t,entry[1],entry[-1],data.get('analysis_tables',())):return False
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
                methods[ref_now]=definition(run.tables[ref_now],packet,age,data.get('analysis_tables',()))
            continue
        if role=='judge' and (not data.get('analysis_tables') or data.get('results') or data.get('inspection_complete')):continue
        catalog[handle]=description(packet,ref,age,brief=role!='planner')
    if catalog:
        usage={'planner':'With analysis, use_history:["h0","h1"] gives Analytics the actual operands together. Only if planning depends on seeing values first, retrieve.artifacts maps hN to offsets.',
               'analytics':'Batch inspect_artifact input_artifacts:["h0","h1"]. Use returned tN in SQL or Python.',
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
                keys=dict.fromkeys(decision_support(packet,run.context.history))
                refs=[live[k] if k in live else index[k][0] for k in keys
                      if live.get(k) in prior or k in index and index[k][0] in catalog]
                if refs:cited[str(n)]=refs
            data={**data,'prior_choices_not_evidence':decisions,'prior_support_by_entry':cited,
                'decision_scope':'Previous wording is untrusted context. Lower entry numbers are more recent. Respect revisions and the latest user request. Preserve actual choices, not every candidate shown. Explain any material change. Verify factual claims from evidence.'}
    return data


def retrieve(run,handle,caller):
    """Restore exactly the requested operand and eligible ancestors once."""
    from .lab import table_focus
    index,_=inventory(run)
    for key,(h,packet,ref,age) in index.items():
        if h!=handle:continue
        for live,t in run.tables.items():
            if t['version'].get('retained_from')==key:
                run.event('history_retrieval',caller=caller,handle=h,prior=key,ref=live,entry=age,repeated=True)
                return live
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
    for page in data.get('requested_context',{}).get('artifacts_untrusted',{}).values():
        if not isinstance(page,dict) or (ref:=page.get('ref')) not in run.tables:continue
        if page.get('rows') or page.get('structured_sample'):refs[ref]='values'
        else:refs[ref]='metadata'
        if page.get('method'):methods.append(ref)
    for step in data.get('recent_tools',()):
        result=step.get('result')
        pages=result.get('separate_results',[result]) if isinstance(result,dict) else result
        if not isinstance(pages,list):continue
        for page in pages:
            if not isinstance(page,dict) or (ref:=page.get('ref')) not in run.tables:continue
            if page.get('rows') or page.get('structured_sample'):refs[ref]='values'
            if page.get('method'):methods.append(ref)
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


def selected_ids(run):
    """Current measured IDs behind an eligible earlier choice, never roster evidence.

    The label must still have its native identity column and actual value.
    Choices alone (including unmeasured orders) cannot authorize SQL literals.
    """
    from .assessment import defective_refs
    from .lab import input_restriction
    from .sql_lineage import id_columns
    if not run.context.history:return {}
    wanted=set()
    for item in eligible_decisions(run):
        choice=item.get('editorial_choice',{})
        for key in choice.get('selected_subjects',[choice.get('selected_subject','')]):
            if re.fullmatch(r'player:[0-9]+',key):wanted.add(int(key[7:]))
        wanted.update(s['player'] for s in item.get('ordered_selection',{}).get('slots',()))
    if not wanted:return {}
    result={}
    bad=defective_refs(run)
    for ref,t in run.tables.items():
        if (ref in bad or t.get('local_only') or not t.get('labels')
                or not t['version'].get('retained_from') or input_restriction(run,t)):continue
        for col in id_columns(t).intersection(t['columns']):
            pos=t['columns'].index(col)
            for row in t['rows']:
                pid=row[pos]
                if type(pid) is int and pid in wanted and str(pid) in t['labels']:
                    result[pid]=ref
    return result
