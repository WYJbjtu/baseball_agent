"""Fresh role views. Planner/Judge can inspect native artifacts beyond the focused view.
Source strings always travel in the user data message, never in system instructions.
"""
import json
from urllib.parse import urlsplit

from . import knowledge_runtime, semantic, web
from .model import FinalizationReserve
from .role_settings import settings


class Prompts:
    def __init__(self,run,work,initial):
        self.run,self.work,self.initial=run,work,initial

    def evidence(self,web_gap,analysis_gap,role='judge'):
        r=self.run
        from .artifacts import evidence_views,review_views
        if r.product_meter and role=='planner':
            from .planning import brief
            return brief(self.work,self.initial,None,r.context.direction,web_gap,analysis_gap)
        if r.product_meter:
            budget=min(settings(role).context_bytes*2//3,48000 if role=='judge' else 12000)
            # A new Analytics nomination doesn't demote an independent part
            # of the question to a two-row preview on the next review.
            focus=(*r.analysis_focus, *(ref for req in r.task.requirements for ref in req.refs if ref in r.tables))
            tables=review_views(r.tables,budget,focus)
        else:tables=evidence_views(r.tables)
        provenance={f'p{i}':web.PROVIDERS[p.fetched_from] for i,p in enumerate(r.passages) if p.fetched_from in web.PROVIDERS}
        return {**self.initial,**({'passage_representations':provenance} if provenance else {}),
                'analysis_tables':tables,'outcomes':r.outcomes,'requirements':r.task.view(),'results':[{'index':i,**row.native()} for i,row in enumerate(r.results)],
                'passages':[{'ref':f'p{i}',**p.native()} for i,p in enumerate(r.passages)
                            if p.fetched_from not in web.PROVIDERS or knowledge_runtime.source_allowed(r,p)],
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
            from .planning import summaries, table_index
            return {'phase':phase,'question':r.task.question,'objective_status':r.task.status,'requirements':r.task.view(),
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
        if self.run.product_meter and (role=='semantic_interpreter' or schema.__name__=='VisualRepair'):
            # The one optional repair has its own closed payload. Do not
            # expand it with Wiki guidance, a reading or the research plan.
            return self.project(role,data,schema)
        if self.run.product_meter:
            data={**data,**semantic.projection(self.run,role)}
            if role in ('planner','orchestrator','composer') and self.run.context.deliverable:
                data['feasible_deliverable_not_evidence']=self.run.context.deliverable
        if self.run.product_meter and role in ('orchestrator','planner'):
            data={**data,'presentation_capabilities_not_evidence':{
                'composer_only':'Player and team identities from established names and the local asset library, built-in 2025 MLB park profiles and field backgrounds, new full-field or close-up tactical diagrams, hypothetical pitch targets. No lookup, metric or analysis needed to illustrate. Not evidence for factual claims.',
                'native_tables':'Composer renders player cards, season trends, pitch usage bars and plate distributions (execute_sql zone) AFTER research. If the measurements exist, do not commission their rendering or a replacement plot from Analytics. Analytics Python is for custom plots.'}}
        if self.run.product_meter and role in ('planner','analytics','judge','composer'):
            from .visual_delivery import requested
            if needs:=requested(self.run):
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
            if ctx.logical_fields and role!='analytics':data={**data,'observed_logical_fields':ctx.logical_fields}
            if ctx.analysis_feedback:data={**data,'recent_analytical_limitations':ctx.analysis_feedback[-4:]}
            if self.run.team_candidates:data={**data,'club_names_not_membership':self.run.team_candidates}
            if role=='analytics':
                data={**data,'external_research':{'available':web.available(self.run) if not self.run.research_stop() else [],'limitation':ctx.research_gap}}
                batch=ctx.revisions[-1] if ctx.revisions else {}
                if batch.get('research') and batch.get('analysis') and not batch.get('research_first') and not self.run.external_prerequisite:
                    data['assignment_split']={'public_question':'Assigned separately to Web Research; do not request it again.',
                        'local_outcomes':[r.quote for r in self.run.task.requirements if 'r' in r.kinds],
                        'scope':'Compute independent measurements now. A named player, season and competition do not require proof of team membership. Request help only for a missing input actually needed by this calculation.'}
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
            guide=knowledge_runtime.analytical_hints(q,self.run,role,views=views)
            if guide:
                recent={h['ref'] for step in data.get('recent_tools',[]) if step.get('tool')=='retrieve_context'
                        and isinstance(step.get('result'),list) for h in step['result'] if 'ref' in h}
                if new:=[h for h in guide if h['ref'] not in recent]:
                    data={**data,'playbook_not_evidence':new}
        if knowledge_runtime.ready(self.run) and not (original_required and (self.run.product_meter or role=='web_research')):
            if role in ('orchestrator','planner','analytics','web_research'):
                data={**data,'shared_knowledge':('Local Baseball Wiki: look up a relationship, season or concept, not just an entity. '
                    'Guidance is not evidence. A miss is not a finding. Use analytics for computations and external sources for uncovered or changing facts.')}
                if role=='planner' or role in ('analytics','web_research') and not self.run.product_meter and schema.__name__!='Action':
                    q=data.get('objective') or data.get('question') or self.run.task.question
                    if isinstance(q,str):data['knowledge_guidance_not_evidence']=knowledge_runtime.hints(q,self.run,role,collection=self.run.context.required_collection)
            # Only methods, not new factual material, at assessment/composition. Never
            # reopen a rejected passage or use an unreviewed hit as a citation.
            if (self.run.product_meter and role in ('analytics','judge','composer') and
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
        if config and role in ('analytics','judge','composer'):
            data={**data,'image_slots':config.images}
        def encode(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
        raw=encode(data)
        if config and len(raw)>config.context_bytes and role=='planner' and 'capabilities_not_evidence' in data:
            catalog=data['capabilities_not_evidence']
            analytics={k:v for k,v in catalog.get('analytics',{}).items() if k not in ('ideas','possibilities_on_common_fields')}
            data={**data,'capabilities_not_evidence':{**catalog,'analytics':analytics}}
            raw=encode(data)
        if config and len(raw)>config.context_bytes and 'playbook_not_evidence' in data:
            data={k:v for k,v in data.items() if k!='playbook_not_evidence'}
            raw=encode(data)
        if config and role=='composer' and len(raw)>config.context_bytes and 'presentation_options_not_evidence' in data:
            # Optional catalog hints must be discarded before shrinking evidence.
            data={k:v for k,v in data.items() if k!='presentation_options_not_evidence'}
            raw=encode(data)
        if config and len(raw)>config.context_bytes and role in ('judge','planner','composer') and data.get('analysis_tables'):
            # An inspection, many passages, or mandatory scope can change the
            # available space. Re-page the same handles, never trim scope or a
            # passage, add an unadmitted table, or substitute a partial row.
            from .artifacts import evidence_views, location_view, size
            views={v['ref']:v for v in data['analysis_tables']}
            room=config.context_bytes-len(encode({**data,'analysis_tables':[]}))-256
            smaller=evidence_views({k:self.run.tables[k] for k in views},max(0,room),method=role!='composer')
            for i,view in enumerate(smaller):
                old=views[view['ref']]
                view.update({k:old[k] for k in ('citation','prior_turn') if k in old})
                if view.get('spatial'):
                    smaller[i]=location_view(self.run.tables[view['ref']],view,size(view)+room-size(smaller))
            data={**data,'analysis_tables':smaller};raw=encode(data)
        if len(raw)>(config.context_bytes if config else 48000):
            if role!='semantic_interpreter':self.run.finalizing_for_capacity=True
            self.run.event('model_capacity_stop',role=role,reason='context_capacity',context_bytes=len(raw))
            raise FinalizationReserve('context_capacity')
        r=self.run
        if config and role in ('judge','composer') and schema.__name__!='VisualRepair':
            r.event('visual_context', role=role, tables=[v['ref'] for v in data.get('analysis_tables',[])
                    if 'ref' in v and not v.get('access')], catalog='presentation_options_not_evidence' in data)
        r.event('prompt_context',role=role,contract=schema.__name__,size=len(raw),
                rows=[v.get('index',v.get('ref')) for v in data.get('results',data.get('rows',[]))],
                passages=list(range(len(data.get('passages',data.get('originals',[]))))),
                **({'projection':{k:data[k] for k in ('requirements','objective_status','phase','prior_ids','steps_left','source_catalog_not_evidence','basis_lines','admitted_refs') if k in data},
                    'table_views':[{k:v.get(k) for k in ('ref','total_rows','complete','method_omitted')}|{'visible_rows':len(v.get('location_summary',v.get('rows') or []))} for v in data.get('analysis_tables',data.get('artifacts',[]))]} if r.diagnostics else {}),
                knowledge_guidance=[v['ref'] for key in ('knowledge_guidance_not_evidence','playbook_not_evidence') for v in data.get(key,[])],
                assessment=r.task.assessments[-1]['id'] if r.task.assessments else None,
                prior_request=(r.context.prior or {}).get('request') if role in ('semantic_interpreter','orchestrator') or role=='planner' and r.context.focus_question else None)
        return json.loads(raw)
