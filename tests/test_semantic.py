"""Product-only role boundaries, using the actual stores, prompt builder and scheduler."""
import asyncio
import json

import pytest

from ballagent import agent, knowledge_runtime, model, product, semantic, telemetry, visual_delivery
from ballagent.domain import Assignment, Strategy, Understanding
from ballagent.runtime import Stop
from ballagent.stores import ConversationStore
from test_native_deepseek import reply, wire
from test_research_desk import desk


def reading(schema, **kwargs):
    return schema(intent='A question about observed pitch speed',outcome='A comparison',depth='Investigate the sample',**kwargs)


def test_focused_input_and_explicit_constraints_outrank_suggestions(desk):
    run=product.Limits().run();q='Compare pitch speeds in 2021. You choose the groups.'
    old={'question':'Earlier question','observations':[], 'preferences':['Short labels'],
         'conversation_context':{'question':'Earlier question','previous_discovery':{'query':'web secret'}},
         'native_tables':{'t2':{'source':'parquet','years':[2021],'inputs':[],
                     'version':{'subjects':[{'name':'Jane Able','mlbam':123456}]}}},
         'analytical_focus':{'request':'old','tables':[{'ref':'t2','rows':[['private preview']],
                     'version':{'subjects':[{'name':'Jane Able','mlbam':123456}]}}]}}
    calls=[]
    async def role(name,prompt,d,s,r):
        calls.append(name)
        if name=='semantic_interpreter':
            assert d['preferences']==['Short labels'] and d['prior_subjects_not_a_selection']==[['Jane Able',123456]]
            assert d['request_utc'].startswith(r.requested_at.date().isoformat())
            assert not {'source_catalog_not_evidence','budget','results','passages','analysis_tables','plans'}.intersection(d)
            assert 'web secret' not in str(d) and 'private preview' not in str(d)
            assert not {'action','analysis','strategy','direct_knowledge','deliverable'}.intersection(s.model_fields)
            return reading(s,changed_subject=True,delegated='Choose the groups; handedness might be useful.',
                    assumptions='Probably wants a chart.',requirements=[dict(quote='Compare pitch speeds in 2021',evidence='measurement'),
                                dict(quote='invented instruction',evidence='original')],visuals=[dict(quote='chart',kind='chart')])
        assert 'Jane Able' not in str(d) and 'Earlier question' not in str(d) and 'invented instruction' not in str(d)
        assert d['question']==q and 'requested_visuals_minimum' not in d
        if name=='orchestrator':
            assert d['reading_not_evidence']['delegated'].startswith('Choose')
            return s(action='explain')  # not allowed to bypass the requested measurement
        if name=='planner':
            assert d['requirements'][0]['needs']==['r'] and not r.tables
            return s(no_alternative=True,deliverable='Explain the contrast hypothetically; no measured difference.')
        assert name=='composer' and d['feasible_deliverable_not_evidence'].startswith('Explain') and not d['basis_lines']
        return s(answer='The measured contrast is unknown.')
    asyncio.run(agent.ask(q,root=desk,run=run,call=role,previous=old))
    assert calls==['semantic_interpreter','orchestrator','planner','composer']
    assert not run.explanation and not run.memory and not run.task.visuals
    assert all(item.quote in q for item in run.task.requirements)
    assert 'handedness' not in str(run.task.view()) and run.task.understanding.assumptions


def test_one_focused_correction_preserves_anchors_and_does_not_dispatch_speculative_work(desk):
    q='Measure the sample in 2021.';calls=[]
    assert 'reinterpret' in json.loads(model.role_contract(Strategy,True)[0])['properties']
    assert 'reinterpret' not in json.loads(model.role_contract(Assignment,True)[0])['properties']
    async def role(name,prompt,d,s,run):
        calls.append(name)
        if name=='semantic_interpreter':
            if s is not Understanding:
                return reading(s,requirements=[dict(quote=q,evidence='measurement',temporal='historical')])
            assert 'sample' in d['possible_misunderstanding_not_instruction'] and 'passages' not in d
            assert 'requirements' not in s.model_fields
            return s(intent='The user wants a measured pitch count.',outcome='Pitch count',depth='Observed count')
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            assert d['assessment_not_evidence']['notes'][0]['status']=='incomplete'
            return s(action='plan',reason='change_strategy')
        if name=='planner':
            assert d['requirements'][0]['quote']==q and d['requirements'][0]['needs']==['r']
            if calls.count(name)==1:
                return s(reinterpret='What is the sample here?',retrieve={'dataset':'parquet','years':[2021]},research='Do not execute')
            assert d['reading_not_evidence']['intent'].endswith('pitch count.')
            if calls.count(name)==2:
                assert 'dataset' in d['requested_context'] and d['requested_context']['reading_reviewed']
                return s(analysis='First count measured speed',deliverable='Measure the sample')
            assert 'analysis_tables' not in d and 'previous_attempts' in d
            if calls.count(name)==3:return s(reinterpret='again?',analysis='must not execute')
            assert 'reading_review_unavailable' in d['requested_context']
            return s(analysis='Count all rows',deliverable='All observed pitches with coverage of speed')
        if name=='analytics':
            assert list(d['reading_not_evidence'])==['intent']
            field='*' if r.tables else 'release_speed'
            return s(tool='execute_sql',years=[2021],sql=f'SELECT COUNT({field}) AS n FROM pitches',complete_on_success=True)
        if name=='judge':
            assert 'feasible_deliverable_not_evidence' not in d and 'depth' not in d['reading_not_evidence']
            if len(r.tables)==1:return s(findings={'o0':['t0']},partial=['o0'],notes=[dict(outcome='o0',ref='t0',status='incomplete',summary='Speed only.')])
            return s(findings={'o0':['t1']})
        assert name=='composer' and d['feasible_deliverable_not_evidence'].startswith('All observed')
        assert d['scope_caveats_not_evidence'][0]['summary']=='Speed only.'
        assert d['current_support']['o0']['status']=='supported'
        return s(answer='Seven pitches; six with speed.')
    # Limit to two plan batches, not the separate bounded inspection decisions.
    r=product.Limits(replan_rounds=1).run()
    assert asyncio.run(agent.ask(q,run=r,root=desk,call=role)).startswith('Seven')
    assert calls.count('semantic_interpreter')==2 and calls.count('analytics')==2 and 'web_research' not in calls
    assert r.task.labels==[q] and r.task.status=='supported' and len(r.context.revisions)==2


def test_completion_can_reopen_a_superficially_supported_investigation(desk):
    run=product.Limits().run();q='Investigate our 2021 pitch sample and its measured coverage.'
    async def role(name,prompt,d,s,r):
        if name=='semantic_interpreter':return reading(s,requirements=[dict(quote='2021 pitch sample',evidence='measurement')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            assert d['objective_status']=='supported' and d['reading_not_evidence']['depth']=='Investigate the sample'
            if len(r.tables)==1:
                return s(action='plan',reason='change_strategy',requirements=[dict(quote='measured coverage',evidence='measurement')])
            return s(action='finalize',reason='sufficient_evidence')
        if name=='planner':
            if r.tables:assert d['revision']['open_outcomes']==['o1']
            return s(analysis='Measure coverage' if r.tables else 'Count rows')
        if name=='analytics':
            field='release_speed' if r.tables else '*'
            return s(tool='execute_sql',years=[2021],sql=f'SELECT COUNT({field}) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o1':['t1']} if len(r.tables)==2 else {'o0':['t0']})
        assert name=='composer' and [t['rows'] for t in d['analysis_tables']]==[[[7]],[[6]]]
        return s(answer='Six of seven.')
    asyncio.run(agent.ask(q,run=run,root=desk,call=role))
    assert len(run.context.revisions)==2 and run.task.status=='supported'
    assert sum(e.get('role')=='semantic_interpreter' for e in run.events if e['event']=='role')==1


def test_selective_resume_and_cancellation_do_not_invent_or_revive_a_visual(desk):
    initial='Compare speed and spin in 2021 with player cards.'
    earlier=product.Limits().run();earlier.task.question=initial
    earlier.task.add('speed','coordinator','measurement',temporal='historical')
    earlier.task.add('spin','coordinator','measurement',temporal='historical')
    visual_delivery.record(earlier,initial,[visual_delivery.VisualNeed(kind='players',quote='player cards')])
    earlier.event('objective_terminal',status='partial',requirements=earlier.task.view(diagnostic=True))
    for cancel in (True,False):
        store=ConversationStore()
        store.commit('thread',initial,earlier)
        q='Retry; drop spin and skip cards.' if cancel else 'Retry, please.'
        run=product.Limits().run()
        async def role(name,prompt,d,s,r):
            if name=='semantic_interpreter':
                assert d['conversation']['outstanding']=={'u0':'speed','u1':'spin'}
                assert d['conversation']['previous_graphics']['v0']['unfinished']
                return reading(s,resume_unresolved=True,cancel={'u1':'drop spin','v0':'skip cards','u0':'not said'})
            if name=='orchestrator':return s()
            if name=='planner':
                assert list(d['resumed_user_requests'].values())==[initial]
                assert ('requested_graphics' in d)!=cancel
                assert [req['quote'] for req in d['requirements'] if req['origin']=='prior request']==(['speed'] if cancel else ['speed','spin'])
                return s(no_alternative=True)
            return s(answer='No observations established.')
        asyncio.run(agent.ask(q,previous=store.get('thread'),run=run,root=desk,call=role))
        store.commit('thread',q,run)
        assert ('visuals' in store.context['thread'])!=cancel
        assert ('spin' in store.context['thread']['unresolved'])!=cancel
        assert 'speed' in store.context['thread']['unresolved']
        assert not store.get('other')


def test_settled_empty_interpretation_falls_back_on_original_without_retry(monkeypatch,desk):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture');q='What is a force play?';r=product.Limits().run();calls=[]
    def server(req):
        body=json.loads(req.content);calls.append(body)
        content=['\n\t','{"action":"explain"}','A runner must leave a base when the batter becomes a runner.'][len(calls)-1]
        return reply({'choices':[{'message':{'content':content},'finish_reason':'stop'}],
                      'usage':{'prompt_tokens':130,'completion_tokens':10}})
    wire(monkeypatch,server)
    assert asyncio.run(agent.ask(q,run=r,root=desk)).startswith('A runner')
    assert not r.restricted and not r.task.understanding and r.task.status=='explained'
    assert [s['role'] for s in telemetry.summary(r)['model_sends']]==['semantic_interpreter','orchestrator','composer']
    assert all(s['settled'] for s in telemetry.summary(r)['model_sends'])
    assert q in calls[1]['messages'][1]['content']


@pytest.mark.parametrize('restricted',[True,False])
def test_failed_planner_preserves_conditional_explanation_but_not_after_refusal(desk,restricted):
    q='Investigate how spin could influence movement.';run=product.Limits(replan_rounds=0).run();calls=[]
    async def role(name,prompt,d,s,r):
        calls.append(name)
        if name=='semantic_interpreter':return reading(s)
        if name=='orchestrator':return s()
        if name=='planner':
            if restricted:
                r.event('model_refusal',role=name);raise Stop('model_refusal')
            raise model.ResponseSchemaError('model_schema_mismatch')
        assert name=='composer' and not d['basis_lines'] and 'verification_gap' in d
        return s(answer='Spin direction matters; the measured relationship is unknown.')
    text=asyncio.run(agent.ask(q,run=run,root=desk,call=role))
    assert ('composer' in calls)==('Spin direction' in text)==(not restricted)
    assert not run.memory and run.task.status=='unanswered'


def test_semantic_guidance_never_has_artifact_or_factual_retrieval_access(desk):
    run=product.Limits().run()
    assert not knowledge_runtime.inspect_task(run,'p0','semantic_interpreter')
    assert not knowledge_runtime.hints('season winner',run,'semantic_interpreter',collection='history')
    assert not run.tables and not run.passages and not run.task.requirements


def test_a_presentation_only_retry_preserves_source_constraints(desk):
    store=ConversationStore();q='Make two player cards using the specified source only.'
    first=product.Limits().run();first.task.question=q
    first.context.publisher_scope=('example.org',)
    visual_delivery.record(first,q,[visual_delivery.VisualNeed(kind='players',quote='two player cards',count=2)])
    first.event('objective_terminal',status='supported',requirements=[])
    store.commit('thread',q,first)
    async def role(name,prompt,d,s,r):
        if name=='semantic_interpreter':
            assert d['conversation']['previous_graphics']['v0']['unfinished']
            return reading(s,resume_unresolved=True)
        if name=='orchestrator':return s()
        if name=='planner':
            assert d['requested_visuals_minimum']=={'players':2}
            assert d['source_constraints']['publisher_scope']==['example.org']
            assert not d['capabilities_not_evidence']['wiki']['permitted']
            return s(no_alternative=True)
        assert name=='composer'
        return s(answer='The two cards remain unverified.')
    run=product.Limits().run()
    asyncio.run(agent.ask('Retry the missing cards.',previous=store.get('thread'),root=desk,run=run,call=role))
    assert run.context.publisher_scope==('example.org',) and visual_delivery.outstanding(run)


def test_review_keeps_compact_seasons_together_and_checks_event_denominators():
    from sqlglot import parse_one
    from ballagent import artifacts, sql_tools
    sql="SELECT COUNT(*) FILTER (WHERE description='swinging_strike') / COUNT(*) AS whiff FROM pitches"
    notes=sql_tools.method_notes(parse_one(sql))
    assert any('per swing' in note and 'per pitch' in note for note in notes)
    table=dict(source='parquet',years=[2019,2022],columns=['season','sample'],inputs=[],code=sql,
               rows=[[year,i] for year in (2019,2022) for i in range(16)],version={'population_checks':notes})
    view,=artifacts.review_views({'t0':table},6000)
    assert view['complete'] and view['rows']==table['rows'] and view['population_checks']==notes


def test_planner_shape_error_gets_one_correction_not_a_fresh_replanning_loop(desk):
    calls=[];run=product.Limits().run()
    async def role(name,prompt,d,s,r):
        calls.append(name)
        if name=='semantic_interpreter':return reading(s)
        if name=='orchestrator':return s()
        if name=='planner':raise model.ResponseSchemaError('model_schema_mismatch')
        assert name=='composer' and d['verification_gap']
        return s(answer='No verified measurements.')
    asyncio.run(agent.ask('Compare pitch speeds.',root=desk,run=run,call=role))
    assert calls==['semantic_interpreter','orchestrator','planner','planner','composer']
    assert not run.context.revisions and run.task.status=='unanswered'
