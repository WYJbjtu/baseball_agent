"""Research objectives can outlive their intermediate factual findings."""
import asyncio
import json

import pytest
from pydantic import ValidationError

from ballagent import agent, model, product, product_composer, recovery, responses, visual_delivery
from ballagent.domain import Assignment, ProductVerdict, Strategy
from ballagent.state import Task
from ballagent.stores import ConversationStore
from test_research_desk import desk


def test_planner_goals_can_be_revised_without_weakening_the_request():
    task=Task(question='Compare the two rates in the original source.')
    task.add(task.question,'semantic','both',temporal='historical')
    original=task.view()
    goal=dict(outcome='o0',need='Check sample overlap')
    assert task.revise_goals(Assignment(supporting=[goal,goal,dict(goal,outcome='o1')]),1)==(['g0'],[])
    assert task.revise_goals(Assignment(),2)==([],[])
    delta=Assignment(retire_goals=['g0'],supporting=[dict(goal,need='Measure both groups separately')])
    assert task.revise_goals(delta,3)==(['g1'],['g0'])
    assert task.revise_goals(delta,4)==([],[])
    assert task.supporting_goals['g0']['retired']==3
    assert list(task.objective_view()['supporting_goals'])==['g1']
    with pytest.raises(ValidationError):
        Assignment(retire_goals=['o0'])
    assert task.view()==original
    for schema in (Assignment,Strategy):
        contract=model.role_contract(schema,True)[0]
        parsed=json.loads(contract)
        assert set(('supporting','retire_goals'))<=parsed['properties'].keys()
        assert 'SupportingGoal' in parsed['$defs']
        assert responses.restore({'supporting':[goal]},contract)=={'supporting':[goal]}


def test_disputed_result_or_unrelated_sibling_cannot_close_a_decision():
    task=Task(question='Compare workloads. Count decisions.')
    for part in ('Compare workloads','Count decisions'):
        task.add(part,'semantic','measurement')
    def review(first,second,dispute=()):
        task.evaluate(dict(zip(task.labels,[first,second])),{'t0','t1','t2'},set(dispute),set(),set(),set())
        task.review_objectives(ProductVerdict(findings={'o0':first,'o1':second}),False)
        task.coordinate_objectives([],['o0'])
    review(['t0'],[])
    task.coordinate_objectives(['o0'],[])
    review(['t0'],['t1'])
    assert task.status=='supported' and task.objective_status=='partial'
    review(['t0','t2'],['t1'],['t2'])
    assert 'o0' in task.pending_objectives
    review(['t2'],['t1'])
    assert task.objective_status=='supported' and not task.pending_objectives


@pytest.mark.parametrize('continue_research',[False,True])
def test_orchestrator_preserves_or_recovers_an_unpaid_decision(desk,continue_research):
    r=product.Limits().run()
    checkpoints=[]
    r.terminal_snapshot=lambda text:checkpoints.append(r.task.terminal_view(r.external_prerequisite))
    q='Recommend whether to use the recorded speeds in 2021.'
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Assess speed coverage',depth='Explain the tradeoff',
                     deliverables=['recommendation'],requirements=[dict(quote=q,evidence='measurement',temporal='historical')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s(direct_analysis=True)
            if len(run.tables)==1:
                assert d['requirements'][0]['status']=='supported'
                if continue_research:
                    return s(action='plan',reason='dependent_work',unresolved=['o0'],focus='Check non-null coverage')
                return s(action='finalize',reason='no_feasible_path',unresolved=['o0'])
            assert d['objective_progress_not_evidence']['unresolved_deliverables']['o0']['confirmed']=='a1'
            return s(action='finalize',reason='sufficient_evidence',addressed=['o0'])
        if name=='planner':
            assert d['objective_status']=='partial' and d['requirements'][0]['refs']==['t0']
            assert checkpoints[-1][0]['status']=='partial'
            return s(analysis='Measure speed coverage',supporting=[dict(outcome='o0',need='Count non-null observations')])
        if name=='analytics':
            if run.tables:
                assert d['objective_progress_not_evidence']['supporting_goals']['g0']['outcome']=='o0'
            operand='release_speed' if run.tables else '*'
            return s(tool='execute_sql',years=[2021],sql=f'SELECT COUNT({operand}) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o0':list(run.tables)})
        assert name=='composer'
        if s is product_composer.Proofread:return s()
        if continue_research:
            assert 'unresolved_deliverables' not in d['objective_progress_not_evidence']
            return s(answer='Use the measured subset. Six of seven decisions have speeds [1, 2].')
        return s(answer='There are seven decisions [1]. Speed coverage is unresolved.')
    article=asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert 'seven' in article and not any(e['event']=='native_delivery' for e in r.events)
    assert r.task.requirements[0].status=='supported'
    store=ConversationStore()
    store.commit('thread',q,r)
    pending=store.get('thread')['conversation_context']['obligations']
    if continue_research:
        assert not pending and visual_delivery.terminal(r)['status']=='supported'
        assert checkpoints[-1][0]['status']=='supported'
        assert sum(e['event']=='sql_execution' for e in r.events)==2
    else:
        assert visual_delivery.terminal(r)['status']=='partial'
        assert checkpoints[-1][0]['status']=='partial'
        assert len(pending)==1 and pending[0]['anchor']==(0,len(q))
        assert pending[0]['evidence']=='measurement' and pending[0]['temporal']==['historical']


def test_late_gap_preserves_required_source_and_evidence_scope():
    task=Task(question='Compare the two cohorts in the original report.')
    task.add(task.question,'semantic','both',temporal='historical')
    task.evaluate({task.question:['p0','t0']},{'p0','t0'},set(),set(),set(),set())
    result={'requirements':task.terminal_view(task.question)}
    issue=dict(issue='source',anchor=(0,len(task.question)),source=None)
    pending=recovery.with_obligation(result,issue)['requirements'][-1]
    assert pending['external_prerequisite'] and pending['temporal']==['historical']
    assert pending['needs']==['p','r'] and pending['status']=='partial'


def test_retry_of_unfinished_decision_keeps_original_request():
    run=product.Limits().run()
    run.task.question='Try again.'
    original='Propose a playable order using historical observations.'
    run.task.originals={'previous':original}
    run.task.add(original,'prior request','measurement',source='previous')
    recovery.unresolved(run,recovery.Reconsider(None,'assignment'))
    event=recovery.pending(run)
    assert event['source']=='previous' and event['anchor']==(0,len(original))
    run.task.add(run.task.question,'semantic')
    recovery.unresolved(run,recovery.Reconsider(None,'assignment'))
    assert recovery.pending(run)['source'] is None


def test_late_review_of_a_partial_result_reuses_a_measurement_and_keeps_other_debt(desk):
    r=product.Limits().run()
    first='Count recorded decisions in 2021.'
    second='Compare attendance across the same games.'
    q=first+' '+second
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Counts and attendance',depth='A short comparison',
                     requirements=[dict(quote=part,evidence='measurement') for part in (first,second)])
        if name=='orchestrator':
            if d['phase']=='initialize':return s()
            if d['phase']=='material decision dependency':
                return s(action='assess',reason='evidence_ready',unresolved=['o0'],focus='Check the original count population')
            return s(action='finalize',reason='sufficient_evidence')
        if name=='planner':return s(analysis='Count decisions')
        if name=='analytics':
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS decisions FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer'
        if s is product_composer.Proofread:return s()
        if not run.reconsideration:
            assert run.reconsideration_open and 'REVIEW' in prompt
            return s(review='o0 method')
        return s(answer='The sample includes seven decisions [1]. Attendance remains unverified.')
    article=asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert 'seven' in article and not recovery.pending(r)
    assert sum(e['event']=='sql_execution' for e in r.events)==1
    assert sum(e['event']=='role' and e['role']=='judge' for e in r.events)==2
    store=ConversationStore()
    store.commit('thread',q,r)
    assert store.get('thread')['conversation_context']['unresolved']==[second]
