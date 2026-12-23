"""Request-store and execution boundaries; role doubles don't stand in for product accuracy."""
import asyncio
import json
from threading import Event

from ballagent import agent, answer, knowledge_runtime, lab, model, planning, product, research, web
from ballagent.domain import Plan, PlanningContext, ProductVerdict, Strategy
from ballagent.execution import Execution
from ballagent.stores import ConversationStore
from ballagent.runtime import Document, Passage
from test_baseball_wiki import edition, published
from test_research_desk import desk


def test_optional_service_reads_then_independent_material_acquisition(desk,edition):
    run=product.Limits(replan_rounds=0).run();q='Who won the 2024 NL MVP?';steps=[]
    spec={'query':'NL MVP','year':2024,'collection':'history'}
    contract=json.loads(model.role_contract(Strategy,True)[0])
    assert 'PlanningContext' in contract['$defs'] and 'retrieve' in contract['properties']
    assert not {'lookups','pick','search','requirements'}.intersection(contract['properties'])
    async def role(name,prompt,d,s,r):
        steps.append(name)
        if name=='semantic_interpreter':return s(intent=q,outcome='Name the award winner',depth='Direct fact',requirements=[dict(quote=q,temporal='historical')])
        if name=='orchestrator':return s()
        if name=='planner':
            assert 'knowledge_guidance_not_evidence' not in d and 'passages' not in d
            assert d['planning_actions_left']==1 and d['budget']['acquisitions']==r.limits.tools
            if 'requested_context' not in d:
                return s(retrieve={'wiki':spec,'dataset':'parquet','years':[2021],'fields':['release_speed']})
            extra=d['requested_context']
            assert 'release_speed' in extra['dataset']['pitches'] and 'miles per hour' in extra['definitions_not_availability']['release_speed']
            assert 'Ohtani' in str(extra['wiki']['candidates_not_evidence'])
            assert not r.passages and not r.task.assessments
            return s(knowledge=spec)
        if name=='judge':return s(findings={'o0':['p0']},notes=[dict(outcome='o0',ref='p0',status='supported',summary='The dated award record names the winner.')])
        assert name=='composer' and 'Ohtani' in str(d['evidence_lines'])
        return s(answer='Shohei Ohtani [1].')
    asyncio.run(agent.ask(q,run=run,root=desk,call=role))
    assert steps==['semantic_interpreter','orchestrator','planner','planner','judge','composer']
    assert run.task.status=='supported' and len(run.context.revisions)==1
    assert [e['purpose'] for e in run.events if e.get('caller')=='planner' and 'purpose' in e]==['context','evidence']
    assert not any(e['event']=='web_send' for e in run.events)


def test_replan_has_delta_not_history_or_rows_and_can_request_a_specific_page(desk):
    run=product.Limits().run();q='Count pitches in 2021. Count those with speed.';sent=[]
    sql='SELECT COUNT(*) AS n FROM pitches';marker='PRIOR-QUESTION-NOT-SELECTED'
    previous={'question':marker,'observations':[],'conversation_context':{'question':marker,'request':'other'}}
    async def role(name,prompt,d,s,r):
        if name=='semantic_interpreter':return s(intent=q,outcome='Two counts',depth='Compare coverage',changed_subject=True)
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            if d['objective_status']=='supported':return s(action='finalize',reason='sufficient_evidence')
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            sent.append(d)
            assert marker not in str(d) and not {'results','passages','analysis_tables','candidates','searches'}.intersection(d)
            if len(sent)==1:return s(analysis='Count pitch rows',approach='Measure total first')
            assert d['previous_attempts'][-1]['result']['newly_supported']==['o0']
            assert d['requirements'][0]['refs']==['t0'] and d['revision']['open_outcomes']==['o1']
            assert d['assessment_not_evidence']['notes'][1]['status']=='incomplete'
            if len(sent)==2:
                assert sql not in str(d) and '[[7]]' not in str(d)
                return s(retrieve={'artifacts':{'t0':0},'assessments':['o0','t0'],'conversation':True})
            reads=d['requested_context'];assert not reads['selected_conversation']
            assert reads['artifacts_untrusted']['t0']['rows']==[[7]] and reads['artifacts_untrusted']['t0']['method']==sql
            assert reads['assessments_not_evidence']['o0']['requirements']['o0']['status']=='supported'
            return s(analysis='Count only the non-null speed observations')
        if name=='analytics':return s(tool='execute_sql',years=[2021],sql=sql if not r.tables else 'SELECT COUNT(release_speed) AS measured FROM pitches',complete_on_success=True)
        if name=='judge':
            if len(r.tables)==1:return s(findings={'o0':['t0']},notes=[dict(outcome='o0',ref='t0',status='supported',summary='Full pitch count'),
                dict(outcome='o1',ref='t0',status='incomplete',summary='Total includes null speeds. The measured denominator is still unknown.')])
            return s(findings={'o1':['t1']})  # omission of o0 does not withdraw it
        assert [t['ref'] for t in d['analysis_tables']]==['t0','t1']
        return s(answer='Six of seven pitches have recorded speed [1, 2].')
    text=asyncio.run(agent.ask(q,run=run,root=desk,call=role,previous=previous))
    assert 'Six of seven' in text and run.task.status=='supported' and len(run.task.requirements)==2
    assert len(sent)==3 and len(run.context.revisions)==2 and len(run.tables)==2
    assert 'approach' not in str(run.memory)


def test_exhausted_web_can_still_use_wiki_and_no_automatic_scouting(desk,edition,monkeypatch):
    run=product.Limits(research_rounds=1).run();q='Who won the 2024 NL MVP?'
    async def empty(*a,**kw):return [],'no results for this search'
    monkeypatch.setattr(web,'search_collection',empty)
    async def role(name,prompt,d,s,r):
        if name=='semantic_interpreter':return s(intent=q,outcome='Award winner',depth='Factual',requirements=[dict(quote=q,temporal='historical')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            assert d['external_acquisition_stopped']=='research_limit'
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            if not r.research_rounds:return s(research=True)
            assert d['budget']['research_rounds_left']==0 and d['capabilities_not_evidence']['wiki']['permitted']
            assert 'no results' in d['limitations']['research']
            return s(knowledge={'query':q,'year':2024})
        if name=='web_research':return s(action='search',query='league award voting',source='web')
        if name=='judge':return s(findings={'o0':['p0']})
        return s(answer='Shohei Ohtani [1].')
    asyncio.run(agent.ask(q,run=run,root=desk,call=role))
    assert run.task.status=='supported' and run.research_rounds==1 and len(run.context.revisions)==2
    assert not [e for e in run.events if e['event']=='context_retrieval' and e['caller']=='planner']


def test_missing_external_gate_can_research_again_without_guessing_cohort(desk,monkeypatch):
    r=product.Limits().run();q='For the eligible cohort, count 2021 pitches.';attempts=[]
    async def acquire(plan,work,*a,**kw):
        if not plan.research:return
        attempts.append(plan.research)
        if len(attempts)==1:return 'publication outside the requested period'
        url='https://www.nps.gov/people/announcement.htm';body='All pitchers from the 2021 season are eligible.'
        r.documents[url]=Document('Eligibility',url,[body],fetched_from=url)
        r.retain([Passage('Eligibility',url,0,body,fetched_from=url)])
    monkeypatch.setattr(agent.research,'acquire_batch',acquire)
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':return s(intent=q,outcome='Eligibility and count',depth='Verify both',requirements=[dict(quote='eligible cohort'),dict(quote='count 2021 pitches',evidence='measurement')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s(external_prerequisite='eligible cohort')
            if d['objective_status']=='supported':return s(action='finalize',reason='sufficient_evidence')
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            if not attempts:return s(research='Check reported eligibility',analysis=True,research_first=True)
            assert 'outside' in d['limitations']['research'] and not r.tables
            return s(research='Find dated official eligibility rules',strategy='official_record',analysis=True,research_first=True)
        if name=='judge':return s(findings={'o0':['p0'],'o1':['t0'] if r.tables else []})
        if name=='analytics':
            assert len(attempts)==2 and d['source_passages'][0]['ref']=='p0' and r.task.requirements[0].status=='supported'
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        return s(answer='Seven [1].')
    asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert len(attempts)==2 and r.task.status=='supported'


def test_unexecutable_decision_does_not_masquerade_as_missing_data(desk):
    r=product.Limits().run();q='Count the 2021 pitches.'
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':return s(intent=q,outcome='Pitch count',depth='One count',requirements=[dict(quote=q,evidence='measurement')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            if d['objective_status']=='supported':return s(action='finalize',reason='sufficient_evidence')
            assert 'not evidence of missing data' in d['limitations']['analytics']
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            if not r.context.revisions:return s(analysis=True)
            result=d['previous_attempts'][-1]['result']
            assert result['executions']=={'sql':0,'python':0} and 'proposal' in result['analytics_stop']
            return s(analysis='Single aggregate over the 2021 partition')
        if name=='analytics':
            if len(r.context.revisions)==1:raise model.ResponseSchemaError('model_schema_mismatch')
            return s(tool='execute_sql',years=[2021],sql='SELECT count(*) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        return s(answer='Seven [1].')
    asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert r.task.status=='supported' and r.context.revisions[-1]['outcome']['executions']['sql']==1


def test_no_alternative_handoff_does_not_reopen_failed_work(desk):
    r=product.Limits().run();calls=[]
    async def role(name,prompt,d,s,run):
        calls.append(name)
        if name=='semantic_interpreter':return s(intent=d['question'],outcome='Feasibility',depth='Check available metrics')
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            if d['phase']=='planner exhausted alternatives':
                assert not d['can_replan'] and d['plans'][-1]['no_alternative']
                assert 'cannot reconstruct' in d['plans'][-1]['proposal']['approach']
            return s(action='plan',reason='change_strategy') # even a conflicting proposal cannot spin
        if name=='planner':
            if calls.count(name)==1:return s(analysis=True)
            assert 'Binder' in str(d['previous_attempts'][-1]['result']['obstacles'])
            return s(no_alternative=True,approach='cannot reconstruct from our fields')
        if name=='analytics':return s(tool='finish') if d['recent_tools'] else s(tool='execute_sql',years=[2021],sql='SELECT AVG(unknown_metric) FROM pitches')
        assert name=='composer' and not d['basis_lines'] and 'conceptual' in prompt
        assert d['verification_gap'] and 'catalog_not_evidence' not in d and 'hypothetical' in prompt
        return s(answer='I cannot measure that here. Location alone does not establish movement.')
    asyncio.run(agent.ask('Can we measure this from our archive?',root=desk,run=r,call=role))
    assert calls.count('planner')==2 and calls.count('analytics')==2 and calls[-2:]==['orchestrator','composer']
    assert r.task.terminal=='no_feasible_path'


def test_artifact_notes_do_not_promote_errors_retract_siblings_or_create_memory(desk):
    r=product.Limits().run();q='Total. Measured. Other.';w=Execution(r,desk,q,{},False);r.task.question=q
    for part in ('Total','Measured','Other'):r.task.add(part,'coordinator','measurement')
    for field in ('*','release_speed','pitch_type'):
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql=f'SELECT COUNT({field}) AS n FROM pitches'),w,{})
    v=ProductVerdict(findings={'o0':['t0'],'o1':['t1']},notes=[
        dict(outcome='o0',ref='t0',status='supported',summary='Total pitch count'),
        dict(outcome='o1',ref='t1',status='incorrect',summary='Material denominator error'),
        dict(outcome='o2',ref='t2',status='provisional',summary='Observed count only; coverage uncertain'),
        dict(outcome='o2',ref='t999',status='supported',summary='fabricated')])
    material=answer.assess(q,[],v,r)
    assert material.refs==['t0'] and material.unreviewed==('t2',) and set(r.memory['native_tables'])=={'t0'}
    assert 'fabricated' not in str(r.task.assessments) and len(r.tables)==3 and r.task.status=='partial'
    async def compose(role,prompt,d,s,run):
        assert [t['ref'] for t in d['analysis_tables']]==['t0','t2'] and d['assessment'][0][1]=='supported'
        assert 't1' not in str(d) and 't2' in d['native_not_semantically_reviewed']
        return s(answer=f"Seven total [1]. The second count is provisional [{d['analysis_tables'][1]['citation']}].")
    text=asyncio.run(agent.composer.deliver_answer(q,r,compose))
    assert f"**Provisional measurements: [{dict(material.table_lines)['t2']}]**" in text
    later=ProductVerdict(findings={'o1':['t1']},notes=[dict(outcome='o1',ref='t1',status='provisional',summary='retry')])
    updated=answer.assess(q,[],later,r)
    assert updated.refs==['t0'] and updated.unreviewed==('t2',) and r.task.requirements[0].status=='supported'


def test_method_limits_follow_real_fields_not_optimistic_aliases(desk):
    import pyarrow.parquet as pq
    path=desk/'mlb_statcast_2021.parquet';table=pq.read_table(path)
    pq.write_table(table.append_column('inning',[[1]*table.num_rows]),path)
    r=product.Limits().run();q='What can these observations establish?';w=Execution(r,desk,q,{},False)
    r.task.question=q;r.task.add(q,'coordinator','measurement')
    result=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql=(
        'SELECT game_pk, player_name AS starter, avg(plate_x) AS movement FROM pitches WHERE inning=1 GROUP BY game_pk,player_name')),w,{})
    from ballagent import artifacts, product_composer
    checks=result['population_checks']
    assert all(x in str(checks) for x in ('Both teams','NOT verified starters','not movement'))
    assert artifacts.review_views(r.tables,12000)[0]['population_checks']==checks
    answer.assess(q,[],ProductVerdict(findings={'o0':['t0']},partial=['o0']),r)
    context=product_composer.context(q,r,True)
    assert context['analysis_tables'][0]['population_checks']==checks


def test_new_label_or_derivative_cannot_rehabilitate_defective_input(desk):
    r=product.Limits().run();q='Measure speed and report a contrast. Count pitches.';r.task.question=q
    w=Execution(r,desk,q,{},False)
    for quote in ('Measure speed','Count pitches'):r.task.add(quote,'coordinator','measurement')
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT avg(release_spin_rate) AS mph FROM pitches'),w,{})
    lab.tool(lab.Action(tool='execute_sql',source='artifacts',input_artifacts=['t0'],sql='SELECT mph - 1 AS change FROM t0'),w,{})
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT count(*) AS n FROM pitches'),w,{})
    v=ProductVerdict(findings={'o0':['t0'],'report a contrast':['t1'],'o1':['t2']},notes=[
        dict(outcome='o0',ref='t0',status='incorrect',summary='Spin is not velocity.')])
    assert answer.assess(q,[],v,r).refs==['t2']
    assert r.task.status=='partial' and 'defective' in r.task.requirements[2].reason
    assert set(r.memory['native_tables'])=={'t2'} and len(r.tables)==3
    assert answer.assess(q,[],ProductVerdict(findings={'o2':['t1']}),r).refs==['t2']


def test_stalled_research_requires_a_basis_change_and_preserves_real_limits(desk,monkeypatch):
    r=product.Limits(research_rounds=2).run();q='Which player?';w=Execution(r,desk,q,{},False);r.task.question=q
    monkeypatch.setattr(web,'available',lambda run:['wiki'])
    plan=Plan(research='season leader affiliation',strategy='new_entity',analysis='Independent count')
    r.research_stalled=True;r.research_rounds=1;r.web_closed.add('blocked.example')
    r.context.navigation_targets.append(dict(strategy=plan.strategy,target=web.terms(plan.research),basis=research.research_basis(r)))
    duplicate=planning.feasible(plan,w,set())
    assert not duplicate.research and duplicate.analysis and r.research_stop()=='no_progress'
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT pitcher, count(*) AS n FROM pitches GROUP BY pitcher'),w,{})
    assert planning.feasible(plan,w,set()).research and not r.research_stop()
    assert r.research_rounds==1 and 'blocked.example' in r.web_closed
    r.research_rounds=2
    assert not planning.feasible(plan,w,set()).research and r.research_stop()=='research_limit'


def test_conflicts_survive_incremental_assessment(desk):
    r=product.Limits().run();q='Which team? Count pitches.';r.task.question=q
    r.task.add('Which team','coordinator');r.task.add('Count pitches','coordinator','measurement')
    r.retain([Passage('Source',f'https://example.org/{i}',0,str(i)) for i in range(2)])
    answer.assess(q,[],ProductVerdict(findings={'o0':['p0','p1']},disputed=[0,1]),r,r.passages)
    w=Execution(r,desk,q,{},False)
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT count(*) FROM pitches'),w,{})
    answer.assess(q,[],ProductVerdict(findings={'o1':['t0']}),r,r.passages)
    assert r.assessment.disputed==[0,1] and r.task.requirements[0].status=='disputed'
    assert planning.summaries(r)['conflicts']==['p0','p1'] and r.assessment.refs==['t0']


def test_source_and_conversation_boundaries_on_planner_reads(desk,edition):
    r=product.Limits().run();w=Execution(r,desk,'scope',{},False)
    r.retain([knowledge_runtime.snapshot(edition.inspect('series:world:2024'))]);r.context.local_material_excluded=True
    r.tables['t0']={'local_only':True,'source':'parquet','columns':['secret'],'rows':[['secret']]}
    initial={'earlier_turn':{'question':'unselected topic','observations':[{'private':1}]}}
    req=PlanningContext(wiki={'query':'2024 World Series'},artifacts={'p0':0,'t0':0},conversation=True)
    reply=knowledge_runtime.planner_context(req,w,initial)
    assert not any(term in str(reply) for term in ('secret','Dodgers','private','unselected topic'))
    assert reply['artifacts_untrusted']['p0']=='unknown or unavailable'
    assert not [e for e in r.events if e['event']=='context_retrieval']


def test_discarded_planner_dependency_is_not_an_immutable_user_gate(desk,monkeypatch):
    r=product.Limits().run();q='Describe the current roster. Count 2021 pitches.'
    async def acquire(plan,*args,**kw):
        if plan.research:return 'no current record for this scope'
    monkeypatch.setattr(agent.research,'acquire_batch',acquire)
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':return s(intent=q,outcome='Independent roster and pitch count',depth='Verify both',
            requirements=[dict(quote='current roster',temporal='current_state'),dict(quote='Count 2021 pitches',evidence='measurement',temporal='historical')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            if run.tables:return s(action='finalize',reason='no_feasible_path')
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            if not r.context.revisions:return s(analysis=True,research=True,research_first=True)
            assert 'external_fact_required_before_analysis' not in d and d['previous_attempts'][0]['source_dependency']
            return s(analysis='Independent 2021 count')
        if name=='analytics':
            assert not r.external_prerequisite and 'external_fact_required_before_analysis' not in d
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o1':['t0']},context_only=[0])
        return s(answer='Seven [1]. The roster is still unconfirmed.')
    asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    store=ConversationStore();store.commit('thread',q,r)
    due,=store.get('thread')['conversation_context']['obligations']
    assert r.task.status=='partial' and due['temporal']==['current_state'] and not due.get('external_prerequisite')
    assert len(r.task.requirements)==2 and not store.get('other')


def test_duplicate_miss_is_not_recharged_and_new_wiki_scope_is_allowed(desk,edition):
    r=product.Limits().run();q='Who won the 2024 NL MVP?'
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':return s(intent=q,outcome='Award winner',depth='Factual',requirements=[dict(quote=q,temporal='historical')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            if d['objective_status']=='supported':return s(action='finalize',reason='sufficient_evidence')
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            previous=d.get('previous_attempts',[])
            if len(previous)==1:assert 'disagree' in previous[0]['result']['wiki_result']['reason']
            if len(previous)==2:assert previous[-1]['result']['rejected']
            return s(knowledge={'query':q,'year':2024 if len(previous)==2 else 2023})
        if name=='judge':return s(findings={'o0':['p0']})
        return s(answer='Shohei Ohtani [1].')
    asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert len(r.context.revisions)==3 and r.task.status=='supported'
    assert sum(e['event']=='knowledge_retrieval' for e in r.events)==2 and r.tools_left==r.limits.tools-2


def test_large_replan_carries_conflict_and_constraints_not_raw_content(desk):
    r=product.Limits().run();q='Which side won? Use only www.nps.gov.'
    w=Execution(r,desk,q,{},False);r.task.question=q;r.task.add('Which side won','coordinator','document',temporal='historical')
    r.context.publisher_scope=('www.nps.gov',)
    from ballagent import awareness
    r.source_catalog=awareness.catalog(r,desk)
    url='https://www.nps.gov/news/game.htm';blocks=[f'{i}: '+('body-marker '*500).strip() for i in range(24)]
    r.documents[url]=Document('Article',url,blocks,fetched_from=url)
    r.retain([Passage('Article',url,i,v,fetched_from=url) for i,v in enumerate(blocks)])
    answer.assess(q,[],ProductVerdict(findings={'o0':['p0','p1']},disputed=[0,1]),r,r.passages)
    d=planning.brief(w,{},3,'change_strategy','disagreement',None)
    assert len(json.dumps(d).encode())<8000 and 'body-marker' not in str(d)
    assert d['assessment_not_evidence']['conflicts']==['p0','p1'] and d['source_constraints']['publisher_scope']==('www.nps.gov',)
    assert d['requirements'][0]['needs']==['d'] and d['question']==q
    selected=knowledge_runtime.planner_context(PlanningContext(artifacts={'p0':0}),w,{})
    assert selected['artifacts_untrusted']['p0']['text']==blocks[0] and blocks[1] not in str(selected)


def test_finish_now_during_optional_retrieval(desk):
    r=product.Limits().run();r.finish_signal=Event();roles=[]
    r.emit=lambda e:r.finish_signal.set() if e['event']=='planner_retrieval' else None
    async def role(name,prompt,d,s,run):
        roles.append(name)
        if name=='semantic_interpreter':return s(intent=d['question'],outcome='A speed',depth='Brief')
        if name=='orchestrator':return s()
        if name=='planner':return s(retrieve={'fields':['release_speed']})
        assert name=='composer' and 'Finish Now' in prompt
        return s(answer='No result yet.')
    asyncio.run(agent.ask('How fast?',root=desk,run=r,call=role))
    assert roles==['semantic_interpreter','orchestrator','planner','composer'] and r.task.terminal=='finish_now'
