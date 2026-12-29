"""Build the native assessment and appendix independently of Composer's interpretation."""
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from .assessment import check_local_identities, citation_targets, defects as assessed_defects, review_notes, table_dispositions
from .domain import CitedSubject, EVENTS, MEASURES, Missing, Observation, Result, Scope, Verdict, mentioned, normal
from .runtime import Run
from .stores import MemoryService
from .state import key as label_key


def describe(s: Scope) -> str:
    period = 'regular season' if s.competition == 'regular' else 'postseason'
    parts = [f'{s.player} ({s.role})', f'{s.year} {period}', s.pitch or 'all pitch types']
    if s.batter_side:
        parts.append('batter standing '+s.batter_side)
    if s.pitcher_hand:
        parts.append('pitcher throwing '+s.pitcher_hand)
    if s.start or s.end:
        parts.append(f'{s.start or str(s.year)+"-01-01"} through {s.end or str(s.year)+"-12-31"}')
    return ', '.join(parts)


def render(result: Result) -> str:
    s = result.scope
    _, label, unit = MEASURES.get(s.metric, ('events',s.metric.replace('_',' '),'events'))
    if isinstance(result, Missing):
        return f'{describe(s)} — {label}: {result.reason}.'
    if s.metric=='pitch_rows':
        line=f'{describe(s)} — {result.samples:,} observed pitch rows (Statcast {result.source}, MLBAM {result.player_id}).'
        if result.breakdown:line+=f' {len(result.breakdown)} observed groups (including small samples); means rounded to two decimals.'
        for cell in result.breakdown:
            label=', '.join(f'{k}={v if v is not None else "unclassified"}' for k,v in cell.items() if k not in ('rows','usage_pct') and not isinstance(v,list))
            measures='; '.join(f'{k}: {v if v is not None else "withheld" if n==1 else "unmeasured"} (n={n})' for k,val in cell.items() if isinstance(val,list) for v,n in [val])
            line+=f'\n  {label or "Overall"}: {cell["rows"]} rows ({cell["usage_pct"]}%); {measures}'
        return line
    if s.metric in EVENTS:
        return (f'{describe(s)} — {label}: {result.value:,} observed in {result.samples:,} matching Statcast rows '
                f'({result.source}, MLBAM {result.player_id}); not a verified official total.')
    rank=result.ranking
    prefix=(f'Archive rank {rank["position"]} of {rank["eligible"]} ({rank["direction"]} first; ≥{rank["minimum"]} measured records'
            + (f'; {rank["tied"]} tied at this value' if rank['tied']>1 else '')+'): ') if rank else ''
    return (f'{prefix}{describe(s)} — {label}: {result.value:,.2f} {unit} '
            f'({result.samples:,} measured records; Statcast {result.source}, MLBAM {result.player_id}).')


def finish(run, answer, reason, method):
    if run.product_meter is not None:
        limit = next((e['reason'] for e in reversed(run.events) if e['event']=='composition_limited'), reason)
        notice = {
            'cloud spending protection':'This demo has reached its operator spending limit.',
            'research_limit':'The configured Web Research round limit was reached; no further sources were requested.',
            'no_progress':'Further work stopped because consecutive rounds produced no new evidence or leads.',
            'finalization reserve':'There was not enough request capacity for the next model call.',
            'provider access paused':'The provider signaled an access restriction. Live sends are paused; contact the operator.',
            'model_http_error':'The provider returned an HTTP error. Unknown usage remains charged at its reserved bound.',
            'model_transport_failure':'The model connection failed or timed out. No automatic transport retry was made.',
            'model_schema_mismatch':'The model did not return a usable role decision.',
            'duplicate order':'The batting order is available, but its explanation could not be reconciled with the selection.',
            'unrecognized_model_message':'The provider returned an unrecognized role message; the turn was stopped.',
            'model_refusal':'The provider declined this request.',
            'deadline':'The request reached its time limit.',
            'resource_limit':'The remaining allowance was reserved for delivering what could be verified.',
        }.get(run.task.terminal if limit=='assessed' else limit)
        if (method=='assessed fallback' or method=='native fallback' and any(
                e['event']=='composition_limited' for e in run.events)) and not notice:
            notice='The written analysis could not be completed. Only the saved evidence is available.'
        if notice and not (method in ('composer','composer guidance') and limit=='assessed'):
            answer += '\n'+notice
    from .credits import for_answer
    credits=for_answer(run,answer)
    if credits:
        body,marker,appendix=answer.partition('\n\nEvidence:\n')
        answer=body+'\n\n'+'\n'.join(credits.values())+marker+appendix
    run.event('final', reason=reason, method=method, data_credits=list(credits))
    return answer


def operand_pair(results, pair, eligible):
    if (len(set(pair)) == 2 and all(i in eligible and isinstance(results[i],Observation) for i in pair)
            and results[pair[0]].scope.metric == results[pair[1]].scope.metric):
        return tuple(pair)
    return ()


def extreme(results, pair, direction):
    if not pair or not direction or results[pair[0]].value == results[pair[1]].value:
        return None
    return (max if direction=='higher' else min)(pair,key=lambda i:results[i].value)


def comparison_line(results, pair, focus, direction):
    if not pair:
        return 'A difference is not established from the available observations.'
    a,b = (results[i] for i in pair)
    unit = MEASURES.get(a.scope.metric, ('','','observed events'))[2]
    line = f'Difference ({describe(a.scope)} minus {describe(b.scope)}): {a.value-b.value:+,.2f} {unit}.'
    if a.value == b.value:
        return line + ' The recorded values are tied.'
    if focus is not None:
        line += f' {direction.capitalize()} observation: {describe(results[focus].scope)}.'
    return line


@dataclass
class Assessed:
    lines: list[str]
    gaps: list[str]
    refs: list[str]
    disputed: list[int]
    conflict_lines: tuple[int,...] = ()
    basis_lines: tuple[int,...] = ()
    table_lines: tuple[tuple[str,int],...] = ()  # stable 1-based display citation per table
    unreviewed: tuple[str,...] = ()  # native outputs, NOT admitted findings
    private_lines: dict[int,str] = field(default_factory=dict,repr=False)  # inference only; never a display fallback
    ref_citations: dict[str,int] = field(default_factory=dict)  # admitted evidence only, 1-based


def simple_measurement(run):
    """Only a single, explicitly final, plain native aggregate needs no synthesis review."""
    if (not run.product_meter or run.finishing() or run.workspace.entries or run.assessment or run.results or run.passages or run.selection
            or run.context.focus_question or run.external_prerequisite or run.task.originals
            or len(run.task.requirements)!=1 or len(run.tables)!=1 or run.task.overflow):return False
    req=run.task.requirements[0]
    ref,t=next(iter(run.tables.items()))
    return (not req.relations and req.temporal<={'historical'} and not req.kinds & {'p','d'} and
            run.analysis_focus==(ref,) and t.get('version',{}).get('plain_aggregate') and not t.get('local_only')
            and len(t['rows'])==1 and all(type(v) in (int,float) for v in t['rows'][0])
            and any(v>0 for v in t['rows'][0]))


def native_material(run,*,provisional):
    """Present executed values without creating a verdict or reviving rejected evidence."""
    from .artifacts import display,preview
    if (run.assessment or run.task.assessments or run.selection or run.external_prerequisite or run.required_publishers
            or run.context.publisher_scope is not None or run.context.required_collection
            or run.context.local_material_excluded or run.task.originals):return False
    if provisional and (run.context.verify_prior or any(req.kinds & {'p','d'} or req.relations or
            req.temporal-{'historical'} for req in run.task.requirements)):return False
    usable={e['ref'] for e in run.events if e['event']=='analysis_result' and not e.get('local_only') and e.get('rows')}
    if provisional:
        # No reviewer to verify a derivation, status, or named relationship.
        # Keep fresh, stand-alone descriptive readings, not unreviewed scripts.
        usable={k for k in usable if (t:=run.tables.get(k)) and t.get('source') in ('postgres','parquet') and not t['inputs']
                and not t.get('version',{}).get('review_calculation')
                and any(type(value) in (int,float) for row in t['rows'] for value in row)}
    parents={p for k in usable if k in run.tables for p in run.tables[k]['inputs']}
    selected=usable.intersection(run.analysis_focus) or usable-parents
    refs=[];lines=[];table_lines=[]
    for k,t in run.tables.items():
        if k not in selected or t.get('local_only') or not t['rows'] or 'retained_from' in t.get('version',{}):continue
        refs.append(k);table_lines.append((k,len(lines)+1))
        lines.append(display(k,t,min(4000,12000//len(selected))))
    if not run.origins and not run.rank_links:
        for i,row in enumerate(run.results):
            if isinstance(row,Observation) and i not in run.retired_dependents and i not in run.invalid_origins:
                refs.append(f'r{i}');lines.append(render(row))
    if not refs:return False
    notice=('Provisional calculation — independent scope and method review did not complete.' if provisional else
            'Native measurement — executed directly, without a separate interpretation review.')
    lines[0]=notice+'\n'+lines[0]
    run.assessment=Assessed(lines,run.task.gaps if provisional else [],[],[],basis_lines=tuple(range(len(lines))),
                            table_lines=tuple(table_lines),unreviewed=tuple(refs))
    if not provisional:
        # Keep the actual relation for subsequent inspection/re-use, not an
        # assessment, inferred conclusion, or a substitute identity claim.
        k=refs[0];t=run.tables[k]
        focus=preview(k,t,limit=1)|{'citation':1,'version':{'subjects':t['version'].get('subjects',[])}}
        run.memory={'question':run.task.question,'observations':[],'native_tables':{k:t},
                    'analytical_focus':{'request':run.id,'assessment':None,'tables':[focus]}}
    run.event('native_delivery',refs=refs,provisional=provisional)
    return True


def assess(question: str, results: list[Result], verdict: Verdict, run: Run, passages=(), web_gap=None, origins=None, followups=(), selection=None, *, dependency=None) -> Assessed:
    origins = origins or {}
    dependency=run.external_prerequisite or dependency
    run.task.question=question
    labels={f'o{i}':part for i,part in enumerate(run.outcomes)}
    findings={}
    for label,ptrs in verdict.findings.items():
        part=labels.get(label,label)
        if run.task.add(part,'judge'):
            canonical=next(r.quote for r in run.task.requirements if label_key(r.quote)==label_key(part))
            findings.setdefault(canonical,[]).extend(f'{ref[0]}{int(ref[1:])}' for ref in ptrs)
    prior_scoped={ref:t.get('version',{}).get('withdrawn_outputs') for ref,t in run.tables.items()}
    notes=review_notes(run,verdict,labels,passages) if run.product_meter else []
    bad=set();defects={}
    excluded={(labels[n['outcome']],n['ref']) for n in notes if n['status'] in ('irrelevant','provisional')}
    # These notes narrow an association, never *create* one. The corresponding
    # finding still passes every admission, source, time and dependency check.
    contextual={}
    for n in notes:
        if n['status']=='incomplete' and n.get('ref'):
            contextual.setdefault(labels[n['outcome']],set()).add(n['ref'])

    def direct_refs(part):
        return set(findings.get(part,()))-contextual.get(part,set())
    prior=run.task.assessments[-1] if run.task.assessments else {}
    provisional=run.assessment.unreviewed if run.assessment else ()
    # Verdicts are deltas. Recheck retained refs under today's constraints; a
    # deliberate correction (including a withdrawal), conflict or new binding wins.
    if run.product_meter is not None:
        if 'disputed' not in verdict.model_fields_set and prior.get('conflicts'):
            verdict=verdict.model_copy(update={'disputed':[int(p[1:]) for p in prior['conflicts']]})
        bad,scoped=assessed_defects(run,notes,disputed={f'p{i}' for i in verdict.disputed})
        # A later assessment can invalidate a retained measurement or any
        # derivative of it. Tell the conversation owner even on a failed turn.
        if columns:={origin:run.tables[ref]['version']['withdrawn_outputs'] for ref in scoped
                     if prior_scoped[ref]!=run.tables[ref]['version']['withdrawn_outputs']
                     and (origin:=run.tables[ref]['version'].get('retained_from'))}:
            run.event('invalid_prior_columns',origins=columns)
        if invalid:=[origin for ref in sorted(bad-scoped)
                     if (origin:=run.tables.get(ref,{}).get('version',{}).get('retained_from'))]:
            run.event('invalid_prior_tables',origins=invalid)
        # A correction can arrive with the defect report. Keep it distinct
        # from a mixed finding which still depends on a rejected operand.
        corrections={}
        for note in getattr(verdict,'notes',()):
            if note.status!='supported' or note.outcome not in labels or note.ref not in run.tables:continue
            part=labels[note.outcome]
            refs=findings.get(part,())
            if (note.ref in refs and not bad.intersection(refs)
                    and note.ref not in prior.get('requirements',{}).get(note.outcome,{}).get('refs',())):
                corrections.setdefault(part,set()).add(note.ref)
        for label,part in labels.items():
            req=next(r for r in run.task.requirements if r.quote==part)
            if label in verdict.withdraw:
                findings.setdefault(part,[])  # only explicitly supplied replacement refs survive
            else:
                conflicts=[p for p in prior.get('requirements',{}).get(label,{}).get('disputed',()) if int(p[1:]) in verdict.disputed]
                if req.refs or conflicts:findings[part]=list(dict.fromkeys([*req.refs,*conflicts,*findings.get(part,[])]))
        # Include newly discovered verbatim outcomes, not just pre-existing oN
        # labels. A new association cannot rehabilitate a defective artifact.
        for part,ptrs in findings.items():
            findings[part]=[p for p in ptrs if p not in bad and (part,p) not in excluded]
            if bad.intersection(ptrs):
                changed=corrections.get(part,set()).intersection(direct_refs(part))
                if changed and bad.intersection(ptrs)<=run.tables.keys():
                    run.event('finding_replacement',removed=sorted(bad.intersection(ptrs)),reviewed=sorted(changed))
                else:
                    defects[part]='artifact or its input was defective or disputed'
    # Recheck *this user outcome* against the local revision, even on a
    # reassessment or conversation reuse. A pN attached to a measurement can
    # establish its subject in a different year, but only via its actual row edge.
    from . import awareness, knowledge_runtime as kr
    kr.constrain_request(run,question)
    for label,basis in verdict.temporal.items():
        part=labels.get(label,label)
        if part in findings:
            # The opening role's relative-season interpretation is a proposal,
            # not a second, conjunctive user constraint. Preserve fresh-source,
            # directory and resumed obligations; revise the same calendar slot.
            req=next((r for r in run.task.requirements if r.quote==part),None)
            if (run.product_meter and req and not req.source and req.origin in ('coordinator','semantic') and basis=='historical'
                    and req.temporal and req.temporal<={'current_utc_year','previous_year'}):
                from .knowledge import season_literals,day_bound
                seasons=season_literals(part,day_bound(part))
                measured={y for ref in findings[part] for y in run.tables.get(ref,{}).get('years',[])}
                relative={run.requested_at.year-int(b=='previous_year') for b in req.temporal}
                if seasons and seasons<=measured and relative.isdisjoint(seasons) and max(seasons)<run.requested_at.year:
                    run.event('time_revision',requirement=label,prior=sorted(req.temporal),basis=basis)
                    req.temporal.clear()
            run.task.add(part,'judge',temporal=basis)
    temporal_rejections=set();withheld={};scope_problems={};rejected_tables=set()
    eligible={i for i,p in enumerate(passages) if p.knowledge and kr.ready(run) and kr.source_allowed(run,p) and
              (run.knowledge_local or p.knowledge['source'] in kr.sources(run)) and kr.intact(p.native())}
    allowed_local=set()
    for part,ptrs in findings.items():
        for ref in ptrs:
            if ref.startswith('p') and (i:=int(ref[1:])) in eligible and kr.outcome_scope(question,part,passages[i].knowledge) and awareness.eligible(run,part,passages[i]):allowed_local.add(i)
    for part,ptrs in findings.items():
        # Only an admissible directory in THIS finding establishes the person's
        # latest represented pitcher season. An arbitrary historical row cannot.
        directories=[passages[i] for ref in ptrs if ref[0]=='p' and (i:=int(ref[1:])) in allowed_local and i not in verdict.disputed
                     and i not in run.research_links and passages[i].knowledge['collection']=='player' and kr.scope_ok(part,passages[i].knowledge)]
        def admissible(ref):
            if dependency and label_key(part)==label_key(dependency):
                # Only a source-authorized passage can establish an external
                # dependency. Not performance, a preloaded string or local note.
                i=int(ref[1:])
                if (ref[0]!='p' or i>=len(passages) or passages[i].knowledge or not passages[i].fetched_from
                        or not kr.source_allowed(run,passages[i])):return False
            if ref[0]=='t':
                t=run.tables.get(ref);bases=run.task.temporal_for(part)
                if not t or t.get('local_only') or not t['rows'] or bases & {'unresolved','current_state','latest_entity_season'}:return False
                if (run.context.named_logs and 'retrosheet' in part.casefold()
                        and t['source']!='Retrosheet' and not t.get('version',{}).get('retrosheet')
                        and not t.get('version',{}).get('packaged_retrosheet')):
                    withheld[ref]='named Retrosheet outcome needs Daily Logs lineage'
                    return False
                year=run.requested_at.year;years=t['years']
                if 'current_utc_year' in bases and year not in years or 'previous_year' in bases and year-1 not in years:return False
                if 'latest_archive' in bases and not set(years).intersection((run.source_catalog['archive']['listed_partition_years'] or [])[-1:]):return False
                return True
            store=results if ref[0]=='r' else passages;i=int(ref[1:])
            if i>=len(store):return True  # existing nonexistent-pointer check below
            artifact=store[i];time_ok=awareness.eligible(run,part,artifact,directories)
            if ref[0]=='p':
                from .source_http import PROVIDERS,PAGE_TEXT
                from .retrosheet import SOURCE
                required=run.task.reading_for(part)
                if 'p' in required and (artifact.fetched_from in PROVIDERS or artifact.fetched_from==SOURCE or run.product_meter and artifact.knowledge):
                    withheld[ref]='independent original required';return False
                if 'd' in required and (artifact.knowledge or not artifact.fetched_from or artifact.fetched_from==SOURCE or
                                         artifact.fetched_from in PROVIDERS and artifact.fetched_from not in PAGE_TEXT):
                    withheld[ref]='document body required';return False
                if not time_ok:withheld[ref]='outside requested time scope'
            if ref[0]=='p' and artifact.knowledge:
                if i in allowed_local and any(k<len(results) and isinstance(results[k],Observation) and
                    f'r{k}' in ptrs and i in parents and artifact.identity(results[k].scope.player)==results[k].player_id
                    and awareness.eligible(run,part,results[k],directories) for k,parents in origins.items()):return True
                if time_ok:return i in allowed_local and kr.outcome_scope(question,part,artifact.knowledge)
            if not time_ok:temporal_rejections.add(part)
            return time_ok
        findings[part]=[r for r in ptrs if admissible(r)]
        if run.product_meter and len(findings[part])!=len(ptrs):
            rejected=set(ptrs)-set(findings[part])
            rejected_tables.update(rejected & run.tables.keys())
            scope_problems[part]=next((withheld[r] for r in rejected if r in withheld),'reference outside permitted source, identity or time scope')
    problems=defects | scope_problems | check_local_identities(findings,passages)
    source_targets=citation_targets(verdict,labels,run.task)
    if run.product_meter:
        # A delta concerning another outcome need not repeat a previously
        # checked source association. Revalidate it below, never its old status.
        for label,part in labels.items():
            if (part in source_targets and label not in verdict.withdraw and label not in verdict.source_coverage
                    and part in prior.get('citation_targets',{})):
                source_targets[part]=prior['citation_targets'][part]
    # A model-proposed citation shortcut cannot pay an independent factual requirement.
    for label,targets in verdict.source_coverage.items():
        # Self-attribution adds no evidence, but doesn't retract the Judge's
        # independent pN finding either. Never borrow a different outcome's refs.
        if targets != [label] and (part:=labels.get(label)) in findings and part not in source_targets:
            findings[part]=[]; problems[part]='citation coverage is not independent factual support'
    # A coverage instruction cannot introduce an independent citation.
    for part,targets in source_targets.items():
        attached={ref for t in targets for ref in findings.get(t,[]) if ref[0]=='p'}
        findings[part]=[ref for ref in findings.get(part,[]) if ref in attached]
    # Write-once requirement IDs and original user text are the only authority
    # for attaching findings. Unknown model labels cannot admit arbitrary data.
    refs = list(dict.fromkeys(ref for part in findings.values() for ref in part))
    cited = [int(ref[1:]) for ref in refs if ref.startswith('p') and int(ref[1:])<len(passages) and int(ref[1:]) not in verdict.disputed]
    disputed = [i for i in dict.fromkeys(verdict.disputed) if 0 <= i < len(passages) and f'p{i}' not in bad
                and (not passages[i].knowledge or i in eligible and kr.scope_ok(question,passages[i].knowledge))
                and (f'p{i}' in refs or awareness.eligible(run,question,passages[i]))]
    cited=[i for i in cited if kr.source_allowed(run,passages[i])]
    disputed=[i for i in disputed if kr.source_allowed(run,passages[i])]
    # Context can inform a discussion without proving who the subject is.
    identifying={i for i in cited if any(f'p{i}' in direct_refs(part) for part in findings)}
    # An explicit subject correction is a correction to a *name/passage pair*,
    # not just its spelling. Previously acquired numbers remain native records,
    # but cannot certify a now-withdrawn or unsupported binding.
    if 'referent' in verdict.model_fields_set:
        subject=verdict.referent
        valid=subject and subject.passage in identifying and mentioned(subject.name,passages[subject.passage].text) and (not passages[subject.passage].knowledge or passages[subject.passage].identity(subject.name))
        for i,parents in origins.items():
            if not valid or subject.passage not in parents or normal(subject.name)!=normal(results[i].scope.player):run.invalid_origins.add(i)
    # Even an omitted/null semantic referent cannot turn two different MLBAM
    # people into one. Cross-check typed participants in each cited local
    # record against the actual observations, including an early independent
    # lookup made before the source was assessed.
    conflicting=set()
    for i,row in enumerate(results):
        if not isinstance(row,Observation):continue
        for j in cited:
            p=passages[j]
            if not p.knowledge:continue
            ids={pid for pid,n in p.knowledge['people'] if normal(n)==normal(row.scope.player)}
            jointly=any(f'r{i}' in ptrs and f'p{j}' in ptrs for ptrs in findings.values())
            if ids and ids!={row.player_id} or jointly and p.knowledge['people'] and row.player_id not in {pid for pid,n in p.knowledge['people']}:
                conflicting.add(i)
    typed=verdict.referent or (None if not run.established_subject else CitedSubject(name=run.established_subject[0],passage=run.established_subject[1]))
    if typed and typed.passage in cited and (pid:=passages[typed.passage].identity(typed.name)):
        for i,row in enumerate(results):
            if isinstance(row,Observation) and normal(row.scope.player)==normal(typed.name) and row.player_id!=pid:run.invalid_origins.add(i)
    for i,parents in origins.items():
        if i<len(results) and isinstance(results[i],Observation) and any(p<len(passages) and passages[p].knowledge and passages[p].identity(results[i].scope.player)!=results[i].player_id for p in parents):run.invalid_origins.add(i)
    # A previously assessed local subject can already be the native input to a
    # measured row. If this Judge still cites that passage and endorses the row,
    # do not require it to serialize the same edge again on a measurement-only
    # outcome. Never infer an edge from a matching name or a retrieved lead.
    linked=set()
    if typed and run.established_subject==(typed.name,typed.passage) and typed.passage in identifying:
        pid=passages[typed.passage].identity(typed.name)
        linked={i for i,parents in origins.items() if parents==[typed.passage] and i<len(results)
                and isinstance(row:=results[i],Observation) and row.player_id==pid and normal(row.scope.player)==normal(typed.name)}
    measurement_parts={r.quote for r in run.task.requirements if r.kinds=={'r'}}
    def has_basis(part,i):
        return (i in linked and part in measurement_parts or
                any(f'p{p}' in direct_refs(part) for p in origins[i] if p in identifying))
    indices = [i for ref in refs if ref.startswith('r') and (i:=int(ref[1:])) < len(results) and i not in run.invalid_origins and i not in conflicting
               and (i not in origins or any(ref in ptrs and has_basis(part,i) for part,ptrs in findings.items()))]
    indices=[i for i in indices if i not in run.rank_links or run.rank_links[i] in indices]
    initial = [i for i in range(len(results)) if i not in followups]
    staged = bool(set(followups)-set(run.rank_links)) and len({results[i].scope.player for i in initial}) > 1
    comparison = focus = None
    calculation_pair=();relation_gap=None;group_selection=False
    held = []
    if selection:
        pair = selection['operands']
        # Scope/relationship approval is the Judge's job. Never ask it to
        # re-emit the identity. A scoped historical fact needs less than a rank.
        unchanged_branch=(run.assessed_branch==(tuple(pair),selection['direction'],selection['subject']) and 'verified_pick' not in verdict.model_fields_set)
        if (not selection.get('rejected') and selection['subject'] is not None and (verdict.verified_pick or unchanged_branch) and all(i in indices for i in pair)
                and verdict.select in (None,selection['direction'])):
            focus = selection['subject']
            calculation_pair=pair;comparison = comparison_line(results,pair,focus,selection['direction'])
        elif not selection.get('invalid_operands') and (binding_pair:=operand_pair(results,pair,indices)) and results[binding_pair[0]].value==results[binding_pair[1]].value:
            calculation_pair=binding_pair;comparison=comparison_line(results,binding_pair,None,None)+' There is no unique winner; the requested selection is not verified.'
        else:
            relation_gap='selection not verified'
            comparison = 'The requested selection is not verified. Any linked measurement is for the named candidate only, not an established winner.'
        prerequisites = initial if selection.get('invalid_operands') else pair
        direct = {*prerequisites,*(() if selection.get('rejected') else selection['lookups']),*verdict.independent_extras}
        held = [i for i in indices if i not in direct]
    elif run.group_refs and not staged:
        # A group consists of independently measured cells. A bad subtraction
        # pointer cannot turn all of its admitted members into conditional rows.
        group=run.group_refs[0] if len(run.group_refs)==1 else []
        pair=operand_pair(results,verdict.difference or [],indices)
        if pair:
            calculation_pair=pair;focus=extreme(results,pair,verdict.select);comparison=comparison_line(results,pair,focus,verdict.select)
        elif verdict.select and group and set(group)<=set(indices):
            val=(max if verdict.select=='higher' else min)(results[i].value for i in group)
            chosen=[i for i in group if results[i].value==val]
            group_selection=bool(chosen)
            comparison=('Highest' if verdict.select=='higher' else 'Lowest')+' observed group: '+ '; '.join(describe(results[i].scope) for i in chosen)+'.'
    elif staged or verdict.difference is None or verdict.difference or verdict.select:
        # Plain comparisons still use assessed operand pointers. An unbound
        # later lookup never acquires a conditional relationship retroactively.
        pair = operand_pair(results,verdict.difference or [],[i for i in indices if not staged or i in initial])
        calculation_pair=pair;focus = extreme(results,pair,verdict.select)
        comparison = comparison_line(results,pair,focus,verdict.select)
        direct = {*verdict.independent_extras,*(pair or (initial if len(initial)<=2 else []))}
        held = [i for i in indices if i not in direct]
    held.extend(i for i in indices if i in run.retired_dependents and i not in verdict.independent_extras and i not in held)
    indices = [i for i in indices if i not in held]
    cited=[i for i in cited if i not in run.research_links or run.research_links[i]==focus]
    indices=[i for i in indices if i not in origins or set(origins[i]).intersection(cited)]
    rejected_ptrs=set()
    for part,ptrs in findings.items():
        rejected={f'r{i}' for i in indices if f'r{i}' in ptrs and i in origins and not has_basis(part,i)}
        if rejected:
            findings[part]=[p for p in ptrs if p not in rejected];rejected_ptrs.add(part)
    indices=[i for i in indices if any(f'r{i}' in ptrs for ptrs in findings.values())]
    accepted_refs = {*(f'r{i}' for i in indices),*(f'p{i}' for i in cited)}
    tables=[ref for ref in refs if ref in run.tables]
    accepted_refs.update(tables)
    measured_refs={f'r{i}' for i in indices if isinstance(results[i],Observation)} | {f'p{i}' for i in cited} | set(tables)
    incomplete={f'r{i}' for group in run.group_refs if set(group)-set(indices) for i in group}
    partial_group=bool(incomplete)
    # A mixed finding with a withheld, nonexistent or unmeasured pointer is
    # not wholly supported just because an independent sibling pointer survived.
    incomplete.update(set(refs)-measured_refs)
    if not selection and verdict.select and focus is None and not group_selection:relation_gap='selection not verified'
    elif not selection and (verdict.difference or verdict.difference is None) and not calculation_pair:relation_gap='difference not verified'
    problems.update({p:'evidence does not establish the requested time scope' for p in temporal_rejections})
    problems.update({p:'source binding not verified for this finding' for p in rejected_ptrs})
    # Operand references alone cannot pay a declared derived outcome. A list of
    # operands can legitimately have exactly the same refs as a separate difference.
    verified={'difference':bool(calculation_pair),'selection':focus is not None or group_selection}
    if (named:=labels.get(f'o{verdict.relation_outcome}')) and (selection or verdict.select or verdict.difference or relation_gap):
        run.task.add(named,'judge',relation='selection' if selection or verdict.select else 'difference')
    if relation_gap:
        op=relation_gap.split()[0];declared=[req.quote for req in run.task.requirements if op in req.relations]
        # Never infer the owner from pointer count, even when only one
        # finding lists both operands: that finding may just be the row list
        # and the genuinely unpaid derived clause may have an empty finding.
        candidates=declared or run.task.labels or [question]
        if len(candidates)==1:run.task.add(candidates[0],'derived relation',relation=op)
        elif not declared:run.task.unassigned[op]=tuple(candidates)
    for op,candidates in list(run.task.unassigned.items()):
        if verified[op] or any(op in req.relations for req in run.task.requirements):del run.task.unassigned[op]
        else:problems.update({p:'unassigned '+op+' not verified' for p in candidates})
    # A coordinator relation is an interpretation, not a measured artifact.
    # Let the independent Judge correct a mistaken selection *on this outcome*
    # only with its complete, admitted native group, never from row count alone.
    if not selection and not verdict.select and verdict.difference == []:
        groups=[{f'r{i}' for i in group} for group in run.group_refs if group]
        for label in verdict.group_only:
            part=labels.get(label); group_refs=set(findings.get(part, ()))
            if part and part not in problems and group_refs in groups and group_refs <= measured_refs:
                req=next(r for r in run.task.requirements if r.quote==part)
                if req.source is None and req.kinds=={'r'}:
                    req.relations.discard('selection')
    for req in run.task.requirements:
        for op in sorted(req.relations & verified.keys()):
            rs=direct_refs(req.quote)
            basis=({f'r{i}' for i in calculation_pair} if op=='difference' else {f'r{focus}'} if focus is not None else {f'r{i}' for i in chosen} if group_selection else set())
            if rs.intersection(tables):continue  # Judge inspected a computed table, not a two-scalar pick
            if not verified[op] or not basis or not basis<=rs:problems[req.quote]=op+' not verified'
    for req in run.task.requirements:
        if req.quote in problems and problems[req.quote].endswith('not verified') and not comparison:
            comparison=('The group measurements do not establish a highest or lowest group.'
                        if run.group_refs and problems[req.quote]=='selection not verified' else
                        'The requested derived result has not been established.')
    context_only=set(verdict.context_only)
    if run.product_meter:
        for i,req in enumerate(run.task.requirements):
            # An explicitly anchored user outcome cannot disappear as an instruction.
            if req.origin!='request clause':context_only.discard(i)
            if f'o{i}' in verdict.withdraw:continue
            updated=verdict.findings.get(f'o{i}') or verdict.findings.get(req.quote,())
            fresh=direct_refs(req.quote).intersection(updated,measured_refs)
            if fresh and (req.status!='partial' or fresh-set(req.refs) or
                         any(n['outcome']==f'o{i}' and n['status']=='incomplete' and n.get('ref') in fresh
                             for n in prior.get('notes',()))):continue
            if req.status=='context':context_only.add(i)
            if req.status=='partial' and req.reason:problems.setdefault(req.quote,req.reason)
    if dependency:
        for i,req in enumerate(run.task.requirements):
            if label_key(req.quote)!=label_key(dependency):continue
            context_only.discard(i)
            if 'current_state' in req.temporal:
                # Keep a useful report, but don't unlock a dependent recommendation
                # from a single outlet's index summaries, even in multiple blocks.
                from .source_http import DS_NATIVE,DS_SUMMARY,DS_SNIPPET,DS_FACT_SNIPPET,BRAVE_ENDPOINT
                weak={DS_NATIVE,DS_SUMMARY,DS_SNIPPET,DS_FACT_SNIPPET,BRAVE_ENDPOINT}
                evidence=[passages[j] for j in cited if f'p{j}' in direct_refs(req.quote)]
                if (evidence and all(p.fetched_from in weak for p in evidence) and
                        len({urlsplit(p.url).hostname.removeprefix('www.') for p in evidence})==1):
                    problems[req.quote]='a single index source does not independently verify the current prerequisite'
    if run.context.verify_prior:
        # Keep useful independent measurements, but don't let a table alone
        # certify the verification. A licensed fresh excerpt can qualify here;
        # this is not the stronger, independent-original requirement.
        fresh={f'p{i}' for i in cited if passages[i].fetched_from and passages[i] not in run.prior_originals}
        for req in run.task.requirements:
            if req.source or 'r' not in req.kinds or not run.task.originals:
                ptrs=findings.get(req.quote,())
                if ptrs and not fresh.intersection(direct_refs(req.quote)):
                    problems.setdefault(req.quote,'online verification not established')
    for label in verdict.partial:
        if label in labels:problems.setdefault(labels[label],'only part of the requested analysis established')
    for note in notes:
        part=labels[note['outcome']]
        if findings.get(part) and (note['status']=='provisional' or note['status']=='incomplete' and not note.get('ref')):
            problems.setdefault(part,'only part of the requested outcome established')
    run.task.evaluate(findings,measured_refs,{f'p{i}' for i in disputed},incomplete,context_only,accepted_refs-measured_refs,problems,source_targets,
                      notes=notes,repair=getattr(verdict,'repair',None),contextual=contextual)
    if run.product_meter:
        reviewed=run.task.assessments[-1]
        reviewed['tables_seen']=len(run.tables)
        reviewed['passages_seen']=len(passages)
        if source_targets:reviewed['citation_targets']=source_targets
        if run.tables:reviewed['table_use']=table_dispositions(run,rejected=rejected_tables)
    gaps=run.task.gaps
    report_gaps=[g for g in gaps if g in findings and not accepted_refs.intersection(findings[g]) and not (measured_refs and g==question)]
    if run.inspect_research:
        for i,p in enumerate(passages):
            if not p.knowledge and i not in cited and i not in disputed:
                ref=f'p{i}'
                if ref not in withheld:
                    withheld[ref]='not selected by Judge' if ref not in refs else 'source or dependency check failed'
    run.event('assessment', accepted=indices, tables=tables, cited=cited, disputed=disputed, held_dependent=held,
              **({'withheld':withheld,'table_use':run.task.assessments[-1].get('table_use',{})} if run.inspect_research else {}),
              verified_pick=bool(selection and focus is not None), invalid_comparison=verdict.difference is None, gaps=[run.task.offset(q) for q in gaps])
    lines = [render(results[i]) for i in indices]
    basis_lines=[j for j,i in enumerate(indices) if isinstance(results[i],Observation)]
    from .artifacts import display, preview
    table_lines=tuple((ref,len(lines)+i+1) for i,ref in enumerate(tables))
    for ref in tables:
        basis_lines.append(len(lines))
        table=run.tables[ref]
        line=display(ref,table,min(7800,16000//len(tables)))
        if table['source']=='Retrosheet':line+='\nSelected Daily Logs records: '+table['version']['source']
        if table['version'].get('retrosheet'):line+='\nIncludes Retrosheet Daily Logs (local, linked where verified).'
        lines.append(line)
    private_lines={}
    def quotation(i,position):
        p = passages[i]
        if p.knowledge:return f'{p.text} — {p.title} ({p.url}; local record {p.knowledge["ref"]})'
        from .retrosheet import SOURCE
        if p.fetched_from==SOURCE:return f'{p.title} ({p.url}): {p.text}'
        from .source_http import PROVIDERS,FACTS_ONLY,DS_FETCH,document_rights
        from .deepseek_web import content_hosts
        provider=PROVIDERS.get(p.fetched_from)
        date=f'; index publication time {p.index_published}' if p.index_published else ''
        if (p.fetched_from in FACTS_ONLY or
                p.fetched_from==DS_FETCH and urlsplit(p.url).hostname not in content_hosts() or
                run.product_meter and p.fetched_from and not provider and not document_rights(urlsplit(p.fetched_from).hostname,run)['quote']):
            private_lines[position]=p.text
            via=f'{provider} (not an original read{date})' if provider else 'Original, facts only'
            return f'{via}, block {p.paragraph} — {p.title} ({p.url})'
        via=f'{provider} excerpt (not an original read{date}): ' if provider else ''
        return f'{via}“{p.text}” — {p.title} ({p.url})'
    basis_lines.extend(range(len(lines),len(lines)+len(cited)))
    lines.extend(quotation(i,len(lines)) for i in cited)
    conflict_start=len(lines)
    if disputed:
        lines.append('The retrieved passages do not establish a single conclusion:')
        lines.extend(quotation(i,len(lines)) for i in disputed)
    conflict_lines=tuple(range(conflict_start,len(lines)))
    if run.rank_gap:lines.append('Archive ranking unavailable: '+run.rank_gap+'.')
    if web_gap and run.task.status!='supported':
        reason='the bounded investigation ended before another original could be verified' if web_gap in ('role_budget','finalization reserve','model_budget') else web_gap
        lines.append(f'Research limitation: {reason}.')
    if passages and not (cited or disputed):
        lines.append('The retrieved passages did not establish the requested facts.')
    if comparison:
        if group_selection or calculation_pair and set(calculation_pair)<=set(indices):basis_lines.append(len(lines))
        lines.append(comparison)
    if held:
        lines.append('I could not verify the additional measurement for the selected player.')
    if partial_group:
        lines.append('Only part of the requested group breakdown could be verified.' if any(set(g).intersection(indices) for g in run.group_refs) else 'A grouped result was acquired but not verified for this request.')
    if report_gaps and not (partial_group and report_gaps==[question]):
        lines.append('Not established: ' + '; '.join('“'+q+'”' for q in report_gaps) + '.')
    remaining=[g for g in gaps if g not in report_gaps and g!=question and any(r.quote==g and r.status not in ('blocked','disputed') for r in run.task.requirements)]
    # Don't report individual operand lists as missing when only ownership of
    # a failed relationship is uncertain. Preserve the computed rows and name the gap.
    remaining=[g for g in remaining if not problems.get(g,'').startswith('unassigned ') and not
               (run.group_refs and problems.get(g)=='selection not verified' and measured_refs.intersection(findings.get(g,())))]
    if remaining:lines.append('Still unresolved: '+'; '.join(g.rstrip(' .;') for g in remaining)+'.')
    for item in run.task.requirements:
        if item.quote==question and item.status in ('open','partial'):
            missing=item.kinds-{('r' if p[0]=='t' else p[0]) for p in item.refs}
            if 'r' in missing:lines.append('The requested local measurement has not been established.')
            if 'p' in missing:lines.append('The requested original-source evidence has not been established.')
            if 'd' in missing and not any(p.startswith('p') for p in item.refs):lines.append('The requested document text has not been verified.')
    # A checkpoint or a failed Composer may expose just these native lines.
    # Keep the limitation even there; never publish the Judge's free-text note.
    for item in run.task.requirements:
        if item.status=='partial' and contextual.get(item.quote,set()).intersection(item.refs):
            lines.append('The available evidence gives only limited context for “'+item.quote+'”; it does not establish the full result.')
    if run.task.overflow:lines.append('Not all requested outcomes fit in this turn.')
    if not lines:
        lines.append('I could not match verified evidence to the requested scope.')
    run.published = [results[i].native() for i in indices if isinstance(results[i],Observation)]
    subject=verdict.referent
    if 'referent' not in verdict.model_fields_set and run.established_subject:
        name,i=run.established_subject;subject=CitedSubject(name=name,passage=i)
    if subject and (subject.passage not in identifying or subject.passage not in cited or
            passages[subject.passage].knowledge and not passages[subject.passage].identity(subject.name)):subject=None
    run.established_subject=((subject.name,subject.passage) if subject and subject.passage in cited and
                             mentioned(subject.name,passages[subject.passage].text) else None)
    conditional=bool(selection or verdict.select or staged or held or len({r.scope.player for r in results})>1)
    run.memory=MemoryService.retain(run,question,results,indices,passages,cited,subject,focus,conditional,
                                    calculation_pair,(selection or {}).get('direction') or verdict.select)
    if tables:
        run.memory=run.memory or {'question':question,'observations':[]}
        from .lab import retain_tables
        # Save admitted deliverables ahead of large supporting populations,
        # without losing complete dependency closures or changing citations.
        order=dict.fromkeys([*(ref for ref in run.analysis_focus if ref in tables),
                             *(ref for req in run.task.requirements for ref in run.task.supporting_refs(req) if ref in tables),
                             *tables])
        saved=run.memory['native_tables']=retain_tables(run,order)
        usage=run.task.assessments[-1].get('table_use',{})
        run.memory['analytical_focus']={'request':run.id,'assessment':run.task.assessments[-1]['id'],
                                        'usage':{k:usage[k] for k in saved if k in usage},
                                        'tables':[preview(k,run.tables[k],limit=2 if len(tables)<=4 else 0,budget=650,method=False) |
                                                  {'citation':citation,'version':{'subjects':run.tables[k].get('version',{}).get('subjects',[])}}
                                                  for k,citation in table_lines if k in saved]}
    if calculation_pair and (pair:=operand_pair(results,calculation_pair,indices)):
        calc={'operation':'difference','operands':[f'r{i}' for i in pair],'value':results[pair[0]].value-results[pair[1]].value,'metric':results[pair[0]].scope.metric}
        if calc not in run.calculations:run.calculations.append(calc);run.event('artifact',ref=f'c{len(run.calculations)-1}',artifact_type='difference',operands=calc['operands'])
    run.event('progress',assessment=run.task.assessments[-1]['id'],objective=run.task.status,requirements=run.task.view(diagnostic=True))
    run.event('memory_retention',rows=(run.memory or {}).get('provenance',{}).get('rows',[]),passages=(run.memory or {}).get('provenance',{}).get('passages',[]))
    citations={f'r{i}':j+1 for j,i in enumerate(indices) if isinstance(results[i],Observation)}
    citations.update(table_lines)
    citations.update({f'p{i}':len(indices)+len(tables)+j+1 for j,i in enumerate(cited)})
    run.assessment=Assessed(lines,gaps,sorted(accepted_refs),disputed,conflict_lines,tuple(basis_lines),table_lines,
                            private_lines=private_lines,ref_citations=citations)
    if notes and not dependency:include_provisional(run,notes,bad,prior.get('tables_seen',0),provisional)
    if getattr(verdict,'annotations',None):
        from . import enrichment
        enrichment.append(run,verdict)
    if run.product_meter:
        run.workspace.assess(run,getattr(verdict,'reviews',()))
        run.workspace.checkpoint(run)
    return run.assessment


def include_provisional(run,notes,bad,seen,previous):
    """Only explicitly qualified, fresh standalone measurements. Never memory or support."""
    from .artifacts import display
    material=run.assessment
    if (material.disputed or run.selection or run.external_prerequisite or run.required_publishers or
            run.context.publisher_scope is not None or run.context.local_material_excluded or run.context.required_collection
            or run.task.originals or run.context.verify_prior):return
    eligible={e['ref'] for e in run.events if e['event']=='analysis_result' and not e['local_only'] and e['rows']}
    for n in notes:
        ref=n.get('ref')
        if n['status']!='provisional' or ref not in eligible or ref in bad or ref in material.refs or ref in material.unreviewed:continue
        req=run.task.requirements[int(n['outcome'][1:])];tab=run.tables[ref]
        if (int(ref[1:])<seen and ref not in previous or tab.get('local_only') or tab['inputs'] or tab['source'] not in ('postgres','parquet')
                or req.kinds & {'p','d'} or req.relations or req.status in ('supported','context') or not run.task.temporal_for(req.quote)<={'historical'}
                or not any(type(x) in (int,float) for row in tab['rows'] for x in row)
                or any(other.get('ref')==ref and other['status']!='provisional' for other in notes)):continue
        i=len(material.lines)
        material.lines.append('Provisional measurement — scope or interpretation not independently established.\n'+display(ref,tab,2400))
        material.basis_lines+=(i,);material.table_lines+=((ref,i+1),);material.unreviewed+=(ref,)


def compose(question,results,verdict,run,*args,**kwargs):
    material=assess(question,results,verdict,run,*args,**kwargs)
    return finish(run,'\n'.join(material.lines),'assessed','native observations')
