"""Fresh role views. Planner/Judge can inspect native artifacts beyond the focused view.
Source strings always travel in the user data message, never in system instructions.
"""
import json
from urllib.parse import urlsplit

from . import knowledge_runtime, semantic, web
from .model import FinalizationReserve
from .role_settings import settings


def routine_analysis(run,role,data):
    return bool(role=='analytics' and run.analytical_feedback and data.get('recent_tools')
                and not data.get('recovery') and not data.get('format_errors'))


def fit_evidence(run, role, data, capacity):
    """Last-resort paging. Keep the request, constraints and qualifications;
    fit whole citation bundles, never clipped rows, methods or source excerpts.
    The artifact store and the appendix are independent of this projection.
    """
    from .artifacts import size, methods, preview, location_view
    writing=role=='composer'
    source_key='evidence_lines' if writing else 'passages'
    optional={'analysis_tables',source_key,'numeric_checks','methods','method_ref','current_support',
              'visual_refs','presentation_options_not_evidence','knowledge_guidance_not_evidence',
              'playbook_not_evidence','research_activity_not_evidence','source_catalog_not_evidence',
              'observed_logical_fields','recent_analytical_limitations','specialist_requests_not_evidence',
              'retrieval_fit_not_support','acquisition_state','feasible_deliverable_not_evidence'}
    packet={k:v for k,v in data.items() if k not in optional}
    if writing:packet['basis_lines']=[]
    packet.update(analysis_tables=[],visual_refs=[],projection_limited='Selected evidence only. Omitted material is not missing data. Cite only supplied evidence; check actual methods and scope.')
    packet[source_key]=[]
    if writing:packet['methods']=[]
    # A requested inspection takes priority over an automatic preview.
    pages=packet.pop('requested_pages',None)
    if pages is not None:
        from .artifacts import reduce_page
        # Reserve room for scope, citation and qualifications. Share the rest
        # across inspections before spending any bytes on automatic previews.
        room=max(0,(capacity-size(packet)-256)//2)
        packet['requested_pages']=[]
        deferred=[]
        for i,page in enumerate(pages):
            fitted=reduce_page(page,room//(len(pages)-i))
            if fitted is None:
                deferred.append({k:page[k] for k in ('ref','offset') if k in page})
                continue
            packet['requested_pages'].append(fitted)
            room-=size(fitted)+1
            if fitted.get('projection_limited'):
                run.event('inspection_reduced',role=role,ref=fitted['ref'],offset=fitted.get('offset',0),
                          rows=len(fitted.get('rows',())))
        if deferred:
            packet.update(inspection_complete=True,inspection_omitted=deferred,
                          page_unavailable='Retrieved but omitted for context capacity. Inspect fewer rows or columns in research.')
            run.event('inspection_omitted',role=role,reason='context_capacity',pages=deferred)
    requested={v.get('ref') for v in packet.get('requested_pages',())}
    linked={ref for v in packet.get('requested_pages',()) if 'revision' in v for ref in v.get('evidence',())}
    if not writing:
        linked.update(run.workspace.pending_basis(run))
    focus=set(run.analysis_focus) | requested | linked
    primary={next(iter(run.task.supporting_refs(r) or r.refs),None) for r in run.task.requirements}
    views={v['ref']:v for v in data.get('analysis_tables',[]) if not v.get('access')}
    sent=set();room=capacity-size(packet)-128
    sources=list(data.get(source_key,()))
    if writing:
        # The requested copy already carries the exact cited line. Reserve
        # its number even if the automatic copy cannot fit a second time.
        packet['basis_lines']=[page['citation'] for page in packet.get('requested_pages',())
                               if page.get('ref','').startswith('p') and 'citation' in page]
        sources=[row for row in sources if row['citation'] not in packet['basis_lines']]
    if not writing:
        # The Judge's integer source references are original passage indices,
        # never positions within this page.
        sources=[dict(row,index=int(row['ref'][1:])) for row in sources]
        fresh=data.get('review_delta',{}).get('new_passages',())
        sources.sort(key=lambda row:(row['ref'] not in linked,row['ref'] not in fresh))
        # Omitted passages remain addressable by their actual index.
        if sources:
            packet['passage_refs_for_inspection']=[v['ref'] for v in sources]
            room=capacity-size(packet)-128
    # Don't let a run of small tables crowd out every source defining the
    # subject. Reserve the actual cost of one fitting citation, not a quota.
    if not writing and any(row['ref'] in linked for row in sources):
        reserve=min(max(0,room),sum(size(row)+12 for row in sources if row['ref'] in linked))
    elif writing and linked:
        citations={c for v in packet['requested_pages'] for c in v.get('citations',())}
        sources.sort(key=lambda row:row['citation'] not in citations)
        reserve=min(room,sum(size(row)+12 for row in sources if row['citation'] in citations))
    else:
        reserve=next((size(row)+12 for row in sources if size(row)+12<=room and not requested),0)
    room-=reserve
    for ref in sorted(reversed(views),key=lambda k:(k not in requested,k not in linked,k not in focus,k not in primary)):
        old=views[ref];tab=run.tables[ref]
        # Even the compact version preserves measured n, filters and grouping
        # metadata. The full original query is not a model-authored summary.
        view=preview(ref,tab,limit=0 if ref in requested else 3,budget=min(1600,max(0,room//3)))
        view.update({k:old[k] for k in ('citation','prior_turn') if k in old})
        if view.get('spatial'):view=location_view(tab,view,min(5000,room))
        if writing:
            chain=methods(run.tables,[ref],budget=max(0,room-size(view)-256))
            chain=[m for m in chain if m['ref'] not in sent]
        else:
            chain=[]
            if size(tab['code'])+size(view)+32<=room:view['method']=tab['code']
            else:view['method_omitted']=True
        cost=size(view)+size(chain)+32
        if ref in requested and cost>room:
            # The requested page already contains the values. Preserve the
            # citation even if the repeated binding or ancestor list won't fit.
            view={k:view[k] for k in ('ref','source','years','citation','prior_turn') if k in view}
            view.update(see_requested_page=True,method_chain_omitted=True)
            chain=[]
            cost=size(view)+32
        if cost>room or not (view.get('rows') or view.get('structured_sample') or view.get('location_summary') or ref in requested):continue
        packet['analysis_tables'].append(view);room-=cost
        if ref in data.get('visual_refs',()):packet['visual_refs'].append(ref)
        if writing:
            packet['basis_lines'].append(view['citation'])
            packet['methods'].extend(chain);sent.update(m['ref'] for m in chain)
    room+=reserve
    for row in sources:
        cost=size(row)+12
        if cost>room:continue
        packet[source_key].append(row);room-=cost
        if writing:packet['basis_lines'].append(row['citation'])
    if writing:
        if data.get('basis_lines') and not packet['basis_lines']:return data  # genuinely no room
        packet['basis_lines'].sort()
        for view in list(packet.get('requested_pages',())):
            if 'revision' in view and not set(view['citations'])<=set(packet['basis_lines']):
                packet['requested_pages'].remove(view)
                omitted={'ref':view['ref'],'offset':0}
                packet.setdefault('inspection_omitted',[]).append(omitted)
                packet['page_unavailable']='Finding retrieved. Its full citation basis did not fit. Use visible evidence only.'
                run.event('inspection_omitted',role=role,reason='citation_capacity',pages=[omitted])
        refs={v['ref'] for v in packet['analysis_tables']}
        catalog=data.get('presentation_options_not_evidence',{})
        choices=[s for s in catalog.get('compatible_selectors',()) if set(s.get('refs',[s.get('ref')]))<=refs]
        compact={'compatible_selectors':choices[:8]}
        if choices and size(compact)+64<=room:packet['presentation_options_not_evidence']=compact
    elif not requested and not packet['analysis_tables'] and not packet[source_key] and not packet.get('results'):
        return data
    run.event('evidence_paged',role=role,tables=len(packet['analysis_tables']),other=len(packet[source_key]))
    return packet


class Prompts:
    def __init__(self,run,work,initial):
        self.run,self.work,self.initial=run,work,initial

    def evidence(self,web_gap,analysis_gap,role='judge',*,revisit=False):
        r=self.run
        from .artifacts import evidence_views,review_views
        if r.product_meter and role=='planner':
            from .planning import brief
            return brief(self.work,self.initial,None,r.context.direction,web_gap,analysis_gap)
        delta={}
        if r.product_meter:
            from .assessment import review_tables
            selection=review_tables(r,revisit=revisit)
            budget=min(settings(role).context_bytes*2//3,112000 if role=='judge' else 12000)
            # Preserve the primary comparison and its reusable basis, without
            # serializing old, closed investigations on every incremental read.
            focus=(*r.workspace.pending_basis(r), *r.analysis_focus, *(ref for req in r.task.requirements for ref in req.refs if ref in selection))
            tables=review_views(selection,budget,focus)
            if r.task.assessments:
                prior=r.task.assessments[-1]
                delta['review_delta']={'new_tables':list(r.tables)[prior.get('tables_seen',0):],
                                       'new_passages':[f'p{i}' for i in range(prior.get('passages_seen',0),len(r.passages))],
                                       'earlier_tables_inspect_by_ref':{k:use for k,use in prior.get('table_use',{}).items() if k not in selection},
                                       'existing_conflicts':prior['conflicts']}
        else:tables=evidence_views(r.tables)
        provenance={f'p{i}':web.PROVIDERS[p.fetched_from] for i,p in enumerate(r.passages) if p.fetched_from in web.PROVIDERS}
        return {**self.initial,**delta,**({'passage_representations':provenance} if provenance else {}),
                'analysis_tables':tables,'outcomes':r.outcomes,'requirements':r.task.view(),'results':[{'index':i,**row.native()} for i,row in enumerate(r.results)],
                'passages':[{'ref':f'p{i}',**p.native()} for i,p in enumerate(r.passages)
                            if (not r.product_meter and p.fetched_from not in web.PROVIDERS) or knowledge_runtime.source_allowed(r,p)],
                'source_limitation':web_gap,'analysis_limitation':analysis_gap,'rank_limitation':r.rank_gap,
                'ranked_subject_links':r.rank_links,'discovered_names_from_passages':r.origins,'selected_subject_research':r.research_links,
                'independently_checked_branch':r.assessed_branch,'superseded_dependencies':sorted(r.retired_dependents),'required_publishers':r.required_publishers,'requested_publisher_hosts':r.context.publisher_scope,
                'acquisition_state':r.context.view(r),'retrieval_fit_not_support':r.context.retrieval_fit.copy(),
                'group_results':r.group_refs,'pick':r.selection,'established_subject':r.established_subject}

    def coordinate(self,phase,limits,room):
        r=self.run;rows=r.results
        # Only the opening decision needs to select a conversation focus.
        if r.product_meter and phase=='initialize':
            return {'phase':phase,**semantic.focus(r,self.initial),
                    'source_constraints':{'exclude_local_material':r.context.local_material_excluded,
                                          'publisher_scope':r.context.publisher_scope,'collection':r.context.required_collection}}
        if r.product_meter:
            from .planning import summaries, table_index, deliverable_now
            return {'phase':phase,'question':r.task.question,'objective_status':r.task.objective_status,'requirements':r.task.view(),
                    'deliverable_now':deliverable_now(r,examples=True),
                    'analysis_inventory':table_index(r),'open_outcomes':[f'o{i}' for i,req in enumerate(r.task.requirements) if req.quote in r.task.gaps],
                    'resumed_user_requests':r.task.originals,'assessment_not_evidence':summaries(r),
                    'plans':r.context.revisions,'waiting':self.work.pending(),'limitations':limits,'can_replan':bool(room),
                    'established_subject':r.established_subject,'available_sources':web.available(r),'budget':r.budget(),
                    'source_constraints':{'publisher_scope':r.context.publisher_scope,'exclude_local_material':r.context.local_material_excluded,
                                          'required_collection':r.context.required_collection,'required_publishers':r.required_publishers}}
        return {'phase':phase,'question':r.task.question,'objective_status':r.task.status,'requirements':r.task.view(),
                'assessment':({'supported':r.assessment.refs,'open':r.task.gaps,'disputed':r.assessment.disputed} if r.assessment else None),
                'plans':r.context.revisions,'waiting':self.work.pending(),'actions':self.work.summary(),'limitations':limits,'can_replan':bool(room),
                'rows':[{'ref':f'r{i}','metric':row.scope.metric,'subject':row.scope.player,'result':getattr(row,'reason','measured')} for i,row in enumerate(rows)],
                'originals':[{'ref':f'p{i}','source':p.knowledge['source'] if p.knowledge else web.PROVIDERS.get(p.fetched_from,urlsplit(p.fetched_from or '').hostname),
                              'paragraph':p.paragraph} for i,p in enumerate(r.passages)],
                'established_subject':r.established_subject,'analysis_tables':[{'ref':k,'source':t['source'],'years':t['years'],'rows':len(t['rows']),'figure':bool(t.get('png')),'local_only':bool(t.get('local_only'))} for k,t in r.tables.items()],'selection':r.selection,'documents':[(d['read'],d['state']) for d in web.candidates(r)],
                'available_sources':web.available(r),'archive_configured':self.work.root is not None,'budget':r.budget(),
                'conversation':r.context.prior if phase=='initialize' or not r.product_meter or r.context.focus_question else None,'prior_subjects':[(v['scope']['player'],v['player_id']) for v in self.initial.get('earlier_turn',{}).get('observations',[])][:8],
                'prior_analytical_focus':self.initial.get('earlier_turn',{}).get('analytical_focus'),
                'retained_subject':self.initial.get('earlier_turn',{}).get('retained_subject'),
                'prior_article_subject':self.initial.get('earlier_turn',{}).get('cited_subject'),'memory_available':bool(self.initial.get('earlier_turn')),'preferences':self.initial.get('preferences',[])}

    def build(self,role,data,schema):
        # No accumulated agent messages. Reject over-cap inputs rather than truncating
        # a required filter, body passage or attribution silently at a token boundary.
        if self.run.product_meter and (role=='semantic_interpreter' or schema.__name__ in ('Proofread','VisualRepair')):
            # The one optional repair has its own closed payload. Do not
            # expand it with Wiki guidance, a reading or the research plan.
            if role=='semantic_interpreter':
                from .teams import badge_options
                if labels:=badge_options(self.run.task.question):
                    data={**data,'dated_club_display_vocabulary_not_evidence':labels[:6]}
            return self.project(role,data,schema)
        routine=routine_analysis(self.run,role,data)
        selecting=role=='web_research' and schema.__name__ in ('SelectPassages','SelectOriginal')
        if selecting:
            # Closed selection has no search action. Retain current text,
            # competing claims, identities and source constraints.
            data={k:v for k,v in data.items() if k not in ('source_guide_not_evidence','recent_windows',
                  'prior_navigation_not_evidence','last_acquisition','older_passages_for_compare','strategy_note')}
            if schema.__name__=='SelectPassages':
                data.update(index_metadata_not_evidence=[],searches=[],
                            documents=[d for d in data.get('documents',()) if d['read']==data.get('document')])
        if self.run.product_meter:
            data={**data,**semantic.projection(self.run,role)}
            if state:=self.run.task.objective_view():
                data['objective_progress_not_evidence']=state
            if role in ('planner','orchestrator','composer') and self.run.context.deliverable:
                data['feasible_deliverable_not_evidence']=self.run.context.deliverable
        if self.run.product_meter and role in ('orchestrator','planner'):
            data={**data,'presentation_capabilities_not_evidence':{
                'composer_only':'Player and club identities, dated team cards, proposed batting orders from unambiguous player names, built-in 2025 MLB park profiles and field backgrounds, new full-field or close-up tactical diagrams, hypothetical pitch targets. No lookup, metric or analysis needed to illustrate. Not evidence for factual claims.',
                'native_tables':'Composer can bind verified grouped or wide measurements, temporal series, category comparisons, player cards, pitch usage bars and plate distributions (execute_sql zone). Keep groups, periods, stable IDs where relevant, measures and denominators. No new acquisitions for layout. Use Analytics Python for custom plots.'}}
        if self.run.product_meter and role in ('orchestrator','planner'):
            from .teams import badge_options
            if labels:=badge_options(self.run.task.question,self.run.task.visuals or data.get('requested_graphics',())):
                data={**data,'built_in_team_display_labels':labels,
                      'label_scope':'A dated club badge or card using these exact names and years can go directly to explain. No research needed just for identity labels. Keep independent facts, verification, sources and statistics as research.'}
        orders={'batting_order','recorded_order'} & set(data.get('reading_not_evidence',{}).get('deliverables') or ())
        if self.run.product_meter and not routine and not selecting and (orders or any(v['kind']=='lineup' for v in (self.run.task.visuals or data.get('requested_graphics',())))) and role in (
                'planner','analytics','judge','orchestrator','web_research'):
            from .foundation_reader import logs_allowed
            from .lineups import BRIEF, LOGS
            instructions=BRIEF
            if role!='orchestrator' and self.run.context.local_source!='fielding' and logs_allowed(self.run) and self.work.root is not None:
                instructions+=' '+LOGS
            data={**data,'lineup_capabilities_not_evidence':instructions}
            from .assignments import playable, research_context
            if role!='web_research' and playable(self.run):
                data['lineup_coverage_not_evidence']=research_context(self.run)
        if self.run.product_meter and role in ('planner','analytics','judge','composer'):
            from .visual_delivery import requested
            if (needs:=requested(self.run)) and not (role=='composer' and data.get('article_only')):
                data={**data,'requested_visuals_minimum':needs}
                if self.run.task.visuals:data['requested_graphics']=self.run.task.visuals
                if role=='judge':
                    # The same scope can matter to evidence assessment without
                    # requiring the downstream editor to have run already.
                    data['delivery_stage']='Before composition. Assess the data for the requested subjects, measures and splits. Native graphics do not exist yet by design. Their absence is NEVER a reason for a partial finding or a calculation. A layout-only instruction is context.'
        if role=='planner' and self.run.product_meter:
            # The strategy brief already contains the clock, effective constraints,
            # current capability inventory and any *requested* retrieval response.
            return self.project(role,data,schema)
        if role!='composer':
            catalog=self.run.source_catalog or {}
            if self.run.product_meter is not None:
                keys={'web_research':('web','shared_knowledge'),'analytics':('archive','postgres'),
                      'judge':('archive','postgres')}.get(role,('archive','postgres','web','shared_knowledge','workbench'))
                catalog={k:catalog[k] for k in keys if k in catalog}
                if 'web' in catalog:catalog['web']={k:v for k,v in catalog['web'].items() if k not in ('last_http','robots_reader','tool_status')}
                if 'archive' in catalog:catalog['archive']={k:v for k,v in catalog['archive'].items() if k in ('state','listed_partition_years')}
            data={**data,'request_utc':self.run.requested_at.isoformat(timespec='seconds'),'source_catalog_not_evidence':catalog}
        if role in ('orchestrator','planner','judge','web_research'):
            year=self.run.requested_at.year
            data={**data,'clock_relative_bases':{'current_utc_year':year,'previous_year':year-1}}
        if self.run.product_meter:
            from . import temporal
            if periods:=temporal.views(self.run):data={**data,'resolved_time_windows':periods}
            if (role=='orchestrator' and data.get('phase')=='initialize') or (role=='planner' and not periods):
                hint=temporal.resolve(self.run.task.question,self.run.requested_at.date())
                if hint:data={**data,'calendar_hint_check_each_outcome':hint.view()}
            if role in ('orchestrator','planner','web_research') and self.run.context.research_feedback:
                data={**data,'acquisition_feedback':self.run.context.research_feedback[-3:]}
        if self.run.product_meter and role in ('orchestrator','planner','analytics','web_research','judge'):
            ctx=self.run.context
            dependency=self.run.external_prerequisite or (getattr(self.work,'fact_dependency',None) if role in ('analytics','judge') else None)
            if role in ('analytics','judge') and (quote:=getattr(self.work,'independent_measurement',None)):
                data={**data,'independent_measurement':quote,
                      'scope_limit':'Measure only this separate outcome. Never assume a missing prerequisite or treat this result as establishing the dependent question.'}
                if role=='analytics':dependency=None
            if dependency:data={**data,'external_fact_required_before_analysis':dependency}
            if self.run.analysis_focus and role in ('judge','planner'):
                data={**data,'suggested_output_refs_not_approval':self.run.analysis_focus}
            if role in ('analytics','web_research') and self.run.task.assessments:
                # Carry concrete gaps across the fresh-call boundary. Judge
                # feedback is untrusted diagnostic context, not a second task.
                from .planning import summaries
                feedback=summaries(self.run)
                gaps={f'o{i}':r.quote for i,r in enumerate(self.run.task.requirements) if r.quote in self.run.task.gaps}
                if gaps:
                    notes=[n for n in feedback.get('notes',[]) if n['outcome'] in gaps and n['status']!='supported']
                    data={**data,'review_gaps':{'open':gaps,'notes_not_evidence':notes[:8]}}
                    if role=='analytics' and feedback.get('repair_suggestion'):
                        data['review_gaps']['suggestion_not_assignment']=feedback['repair_suggestion']
            if role in ('analytics','judge'):
                from .domain import EVENTS,COMPETITIONS
                data={**data,'event_code_sets':EVENTS,'competition_codes':COMPETITIONS}
            if role in ('planner','web_research') and self.run.entity_candidates:
                data={**data,'player_candidates_not_membership':{k:v for k,v in list(self.run.entity_candidates.items())[-12:] if v}}
            if ctx.assistance:data={**data,'specialist_requests_not_evidence':ctx.assistance[-4:]}
            if ctx.logical_fields and role=='judge':
                data={**data,'observed_logical_fields':{k:' '.join(v) for k,v in ctx.logical_fields.items()}}
            if role=='judge':
                from .recovery import diagnostics
                if issues:=diagnostics(self.run):data={**data,'recovery_not_evidence':issues}
                if ctx.research_feedback:data={**data,'acquisition_feedback':ctx.research_feedback[-3:]}
            if role=='analytics' and ctx.analysis_feedback:data={**data,'recent_analytical_limitations':ctx.analysis_feedback[-4:]}
            if self.run.team_candidates:data={**data,'club_names_not_membership':self.run.team_candidates}
            if role in ('analytics','judge'):
                stop=self.run.research_stop()
                data={**data,'external_research':{
                    'available':web.available(self.run) if not stop else [],
                    'reading_scope':web.channels(self.run) if stop!='research_limit' else {},
                    'limitation':ctx.research_gap or stop}}
            if role=='analytics':
                batch=ctx.revisions[-1] if ctx.revisions else {}
                if batch.get('research') and batch.get('analysis') and not batch.get('research_first') and not self.run.external_prerequisite:
                    data['assignment_split']={'public_question':'Assigned separately to Web Research. Avoid duplicating that assignment.',
                        'local_outcomes':[r.quote for r in self.run.task.requirements if 'r' in r.kinds],
                        'scope':'Compute independent measurements now. A named player, season and competition do not require proof of team membership. Flag a distinct missing context or method via request_research if it could materially change the conclusion.'}
            if role in ('orchestrator','planner') and self.run.research_stop():
                data={**data,'external_acquisition_stopped':self.run.research_stop()}
        if self.run.product_meter:
            ctx=self.run.context
            if ctx.focus_question:
                data={**data,'selected_user_scope':{'subject':ctx.focus_question,'refinement':ctx.focus_goal,
                                                    'verify_online':ctx.verify_prior,'not_evidence':True}}
            if role in ('orchestrator','planner','web_research') or role=='composer' and not data.get('basis_lines'):
                from .teams import vocabulary
                subject=' '.join(s for s in (ctx.focus_question,ctx.focus_goal,self.run.task.question) if s)
                if terms:=vocabulary(subject):data={**data,'baseball_vocabulary_not_evidence':terms}
        if role in ('web_research','analytics') and self.run.task.originals:
            data={**data,'resumed_user_requests':self.run.task.originals}
        original_required=self.run.context.local_material_excluded or self.run.context.publisher_scope is not None or bool(self.run.required_publishers)
        # Same authored guidance channel as source discovery: available without
        # installing a private index. Rank against visible methods, never cells,
        # hidden tables, model-authored captions or discarded proposals.
        tables=data.get('analysis_tables',[])
        if role=='analytics' or role in ('judge','composer') and tables:
            q=self.run.task.question
            views=tables
            if role=='analytics':
                q=' '.join([str(data.get('objective') or ''),q])
                views=data.get('artifacts',[])[-3:]
            elif role=='composer':views=[*tables,*data.get('methods',[])]
            guide=knowledge_runtime.analytical_hints(q,self.run,role,views=views,brief=routine)
            if guide:
                recent={h['ref'] for step in data.get('recent_tools',[]) if step.get('tool')=='retrieve_context'
                        and isinstance(step.get('result'),list) for h in step['result'] if 'ref' in h}
                if new:=[h for h in guide if h['ref'] not in recent]:
                    data={**data,'playbook_not_evidence':new}
        if knowledge_runtime.ready(self.run) and not (original_required and (self.run.product_meter or role=='web_research')):
            if role in ('orchestrator','planner','analytics','web_research'):
                data={**data,'shared_knowledge':('Local Baseball Wiki: look up a relationship, season or concept, not just an entity. '
                    'Guidance is not evidence. Measure locally. Reporting can explain events, methods and context or suggest a test.')}
                if role=='planner' or role in ('analytics','web_research') and not self.run.product_meter and schema.__name__!='Action':
                    q=data.get('objective') or data.get('question') or self.run.task.question
                    if isinstance(q,str):data['knowledge_guidance_not_evidence']=knowledge_runtime.hints(q,self.run,role,collection=self.run.context.required_collection)
            # Only methods, not new factual material, at assessment/composition. Never
            # reopen a rejected passage or use an unreviewed hit as a citation.
            if (self.run.product_meter and not routine and role in ('analytics','judge','composer') and
                    (role=='analytics' or data.get('analysis_tables') or self.run.explanation) and not self.run.context.required_collection):
                q=data.get('objective')
                if not q or q=='original question':q=self.run.task.question
                guidance=knowledge_runtime.hints(q,self.run,role,collection='metric' if role!='analytics' else None)
                if role=='judge':guidance+=knowledge_runtime.hints(q,self.run,role,collection='schema')
                if role=='composer' and self.run.explanation:guidance+=knowledge_runtime.hints(q,self.run,role,collection='domain')
                if guidance:data={**data,'knowledge_guidance_not_evidence':guidance,
                    'method_scope':'Interpretation only. Check actual fields, grain and denominators. calculable applies only to built-in lookups, not generated SQL/Python.'}
        return self.project(role,data,schema)

    def project(self,role,data,schema):
        config=settings(role) if self.run.product_meter else None
        if config and role=='analytics' and data.get('recent_tools'):
            latest=data['recent_tools'][-1]
            if latest['tool']=='list_datasets' and 'possibilities_not_evidence' in latest.get('result',{}):
                # The response contains that same catalog plus method affordances.
                data={k:v for k,v in data.items() if k!='logical_schema'}
        if config and role in ('analytics','judge','composer'):
            data={**data,'image_slots':config.images}
            if role=='analytics' and not self.run.analytical_feedback or any('pitch_type' in self.run.tables.get(t.get('ref'),{}).get('version',{}).get('method_fields',())
                                        for t in data.get('analysis_tables',())):
                from .foundation_catalog import PITCH_LABELS
                data['statcast_classification_not_coverage']=PITCH_LABELS
        if config and schema.__name__ not in ('Proofread','VisualRepair'):
            from .continuity import project
            data=project(self.run,role,data)
            if not data.get('page_unavailable') and not routine_analysis(self.run,role,data):
                prior=data.get('knowledge_guidance_not_evidence',[])
                visible={r['ref'] for r in prior}
                for step in data.get('recent_tools',[]):
                    if step.get('tool')=='retrieve_context' and isinstance(step.get('result'),list):
                        visible.update(r['ref'] for r in step['result'] if isinstance(r,dict) and 'ref' in r)
                objective=data.get('objective')
                notes=knowledge_runtime.baseball_hints(self.run,role,visible=visible,
                    views=data.get('artifacts' if role=='analytics' else 'analysis_tables',()),
                    objective=objective if role=='analytics' and isinstance(objective,str) else '')
                if notes:data={**data,'knowledge_guidance_not_evidence':[*prior,*notes]}
        original=data
        def encode(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
        raw=encode(data)
        # Leave room for assessed work before adding optional duplicate views.
        # Explicitly requested pages retain the whole available window.
        room_for_work=0
        if (config and (self.run.workspace.entries or self.run.workspace.objectives or self.run.task.assessments) and role in ('judge','composer')
                and not data.get('requested_pages') and schema.__name__ not in ('Proofread','VisualRepair')):
            room_for_work=min(18000,config.context_bytes//6,
                              len(encode(self.run.workspace.project(self.run,role,data,18000)))+8)
            if len(raw)+room_for_work>config.context_bytes:
                for key in ('playbook_not_evidence','knowledge_guidance_not_evidence','prior_methods_by_ref'):
                    if key in data:
                        data={k:v for k,v in data.items() if k!=key}
                        raw=encode(data)
                        if len(raw)+room_for_work<=config.context_bytes:break
        if config and len(raw)>config.context_bytes:
            # Historical discovery is optional. Never evict a requested page,
            # source lock or actual measurement to fit these secondary views.
            for keys in (('prior_methods_by_ref',),('history_index','history_access'),
                         ('prior_choices_not_evidence','prior_support_by_entry','decision_scope')):
                if data.keys() & set(keys):
                    data={k:v for k,v in data.items() if k not in keys}
                    raw=encode(data)
                    if len(raw)<=config.context_bytes:break
        if config and len(raw)>config.context_bytes and role=='web_research' and 'window' in data:
            from .research import fit_navigation
            data=fit_navigation(data,config.context_bytes);raw=encode(data)
        if config and len(raw)>config.context_bytes and role=='planner' and 'capabilities_not_evidence' in data:
            catalog=data['capabilities_not_evidence']
            analytics={k:v for k,v in catalog.get('analytics',{}).items() if k not in ('ideas','possibilities_on_common_fields')}
            data={**data,'capabilities_not_evidence':{**catalog,'analytics':analytics}}
            raw=encode(data)
        if config and len(raw)>config.context_bytes and role in ('planner','orchestrator','analytics'):
            # Drop redundant views before refusing a call. Keep source locks,
            # original requests, current objectives, and the latest outcome.
            data=dict(data)
            if data.get('deliverable_now'):
                data['deliverable_now']={k:v for k,v in data['deliverable_now'].items() if k!='admitted_examples_check_scope'}
            for field in ('previous_attempts','plans','recent_tools'):
                if data.get(field):data[field]=data[field][-1:]
            for field in ('presentation_capabilities_not_evidence','knowledge_guidance_not_evidence','selection_context'):
                data.pop(field,None)
            raw=encode(data)
        if config and len(raw)>config.context_bytes and 'playbook_not_evidence' in data:
            data={k:v for k,v in data.items() if k!='playbook_not_evidence'}
            raw=encode(data)
        if config and len(raw)>config.context_bytes:
            # Optional catalog and guidance material cannot crowd out the
            # actual measurements or checked selectors for an explicit request.
            data={k:v for k,v in data.items() if k not in ('knowledge_guidance_not_evidence','method_scope')}
            if role=='composer' and 'presentation_options_not_evidence' in data:
                required={n['kind'] for n in self.run.task.visuals}
                keep={'compatible_selectors','published','identity_options','prior_proposal','club_editions','position_groups_to_check','verified_batting_rows'}
                if required & {'field','park','board'}:keep.add('park_editions')
                options={k:v for k,v in data.pop('presentation_options_not_evidence').items() if k in keep}
                if options:data['presentation_options_not_evidence']=options
            raw=encode(data)
        if config and len(raw)+room_for_work>config.context_bytes and role in ('judge','planner','composer') and data.get('analysis_tables'):
            # An inspection, many passages, or mandatory scope can change the
            # available space. Re-page the same handles, never trim scope or a
            # passage, add an unadmitted table, or substitute a partial row.
            from .artifacts import evidence_views, location_view, size
            views={v['ref']:v for v in data['analysis_tables']}
            room=config.context_bytes-len(encode({**data,'analysis_tables':[]}))-256-room_for_work
            smaller=evidence_views({k:self.run.tables[k] for k in views},max(0,room),method=role!='composer')
            for i,view in enumerate(smaller):
                old=views[view['ref']]
                view.update({k:old[k] for k in ('citation','prior_turn') if k in old})
                if view.get('spatial'):
                    smaller[i]=location_view(self.run.tables[view['ref']],view,size(view)+room-size(smaller))
            data={**data,'analysis_tables':smaller};raw=encode(data)
        if (config and len(raw)+room_for_work>config.context_bytes and role in ('judge','composer') and
                (data.get('analysis_tables') or data.get('passages') or data.get('evidence_lines')
                 or data.get('requested_pages'))):
            data=fit_evidence(self.run,role,data,config.context_bytes-room_for_work);raw=encode(data)
        if config and len(raw)>config.context_bytes and role in ('judge','composer') and original.get('requested_pages'):
            omitted=[{k:v[k] for k in ('ref','offset') if k in v} for v in original['requested_pages']]
            self.run.event('inspection_omitted',role=role,reason='context_capacity',pages=omitted)
            return self.project(role,{**original,'requested_pages':[],'inspection_complete':True,
                'inspection_omitted':omitted,'page_unavailable':'Retrieved but omitted for context capacity. Use supplied evidence only.'},schema)
        if len(raw)>(config.context_bytes if config else 48000):
            if role!='semantic_interpreter':self.run.finalizing_for_capacity=True
            self.run.event('model_capacity_stop',role=role,reason='context_capacity',context_bytes=len(raw))
            raise FinalizationReserve('context_capacity')
        r=self.run
        pair_tokens=[]
        if config and role in ('judge','composer') and data.get('analysis_tables'):
            from .comparison import enrich
            tables,pair_tokens=enrich(r,role,data['analysis_tables'],max(0,config.context_bytes-len(raw)-room_for_work))
            data={**data,'analysis_tables':tables}
            raw=encode(data)
        if config and schema.__name__ not in ('Proofread','VisualRepair'):
            if extra:=r.workspace.project(r,role,data,config.context_bytes-len(raw)):
                enriched={**data,**extra}
                if len(encoded:=encode(enriched))<=config.context_bytes:
                    data,raw=enriched,encoded
                else:
                    r.event('research_projection_omitted',role=role,reason='context_capacity')
            if operations:=knowledge_runtime.operational_context(r,role,data):
                info=operations['operational_knowledge_not_evidence']
                while len(encoded:=encode({**data,**operations}))>config.context_bytes and info.get('pages'):
                    info['pages'].pop()
                if len(encoded)<=config.context_bytes:
                    data,raw={**data,**operations},encoded
            from .enrichment import visible
            if notes:=visible(r,role,data):
                enriched={**data,'judge_interpretations_not_evidence':notes}
                if len(encoded:=encode(enriched))<=config.context_bytes:
                    data,raw=enriched,encoded
        if config and original.get('history_index') and 'history_index' not in data:
            # Context fitting can leave enough space for some historical
            # handles. Keep exact, reauthorizable descriptions and stable IDs.
            subset={}
            paged={**data,'history_index':subset,'history_access':original['history_access'],
                   'history_projection_limited':True}
            room=config.context_bytes-len(encode(paged))
            for handle,description in original['history_index'].items():
                cost=len(encode({handle:description}))
                if cost<=room:
                    subset[handle]=description
                    room-=cost
            if subset:data,raw=paged,encode(paged)
        if config and role in ('judge','composer') and schema.__name__ not in ('Proofread','VisualRepair'):
            catalog=data.get('presentation_options_not_evidence',{})
            from .presentation import selection
            r.event('visual_context', role=role, tables=[v['ref'] for v in data.get('analysis_tables',[])
                    if 'ref' in v and not v.get('access')], catalog=bool(catalog),
                    **({'pair_tokens':pair_tokens} if pair_tokens else {}),
                    selectors=list(dict.fromkeys(selection(s) for s in catalog.get('compatible_selectors',()))),
                    **({'citations':data['basis_lines']} if 'basis_lines' in data else {}))
        if config:
            from .continuity import trace_projection
            r.workspace.projected(r,role,data)
            trace_projection(r,role,data)
        r.event('prompt_context',role=role,contract=schema.__name__,size=len(raw),
                **({'judge_passage_refs':[v['ref'] for v in data.get('passages',[]) if isinstance(v,dict) and 'ref' in v]}
                   if role=='judge' and r.inspect_research else {}),
                rows=[v.get('index',v.get('ref')) for v in data.get('results',data.get('rows',[]))],
                passages=[v.get('index',i) if isinstance(v,dict) else i for i,v in enumerate(data.get('passages',data.get('originals',[])))],
                **({'projection':{k:data[k] for k in ('requirements','objective_status','phase','prior_ids','steps_left','source_catalog_not_evidence','basis_lines','admitted_refs') if k in data},
                    'table_views':[{k:v.get(k) for k in ('ref','total_rows','complete','method_omitted')}|{'visible_rows':len(v.get('location_summary',v.get('rows') or []))} for v in data.get('analysis_tables',data.get('artifacts',[]))]} if r.diagnostics else {}),
                operational_pages=[p['ref'] for p in data.get('operational_knowledge_not_evidence',{}).get('pages',())],
                knowledge_guidance=[v['ref'] for key in ('knowledge_guidance_not_evidence','playbook_not_evidence') for v in data.get(key,[])],
                assessment=r.task.assessments[-1]['id'] if r.task.assessments else None,
                prior_request=(r.context.prior or {}).get('request') if role in ('semantic_interpreter','orchestrator') or role=='planner' and r.context.focus_question else None)
        return json.loads(raw)
