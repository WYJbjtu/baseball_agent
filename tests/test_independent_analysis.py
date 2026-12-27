"""Execution stays available for a separately anchored user measurement."""
import asyncio

import pytest

from ballagent import agent, planning, product, research
from ballagent.domain import Strategy
from test_research_desk import desk
from test_workbench_lineage import workbench


@pytest.mark.parametrize('route',[False,True])
def test_local_assignment_survives_unavailable_public_branch(desk,monkeypatch,route):
    if not route:monkeypatch.setenv('BASEBALL_WEB_ENABLED','0')
    status='Establish current eligibility'
    count='Count all 2021 pitches'
    q=status+'. '+count+'.'
    r=product.Limits(replan_rounds=0).run()
    async def acquire(plan,work,*args,**kwargs):
        if plan.research:
            assert route and work.run.tables  # local analysis survived, whatever the web result
            return 'Source unavailable'
    monkeypatch.setattr(research,'acquire_batch',acquire)
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Two results',depth='Check separately',requirements=[
                dict(quote=status,temporal='current_state'),
                dict(quote=count,temporal='historical',evidence='measurement')])
        if name=='orchestrator':return s(external_prerequisite=status)
        if name=='planner':
            assert d['potential_independent_measurements']=={'o1':count}
            return s(independent_outcome='o1',research=status if route else None)
        if name=='analytics':
            assert d['objective']==count and not d['source_passages']
            assert 'external_fact_required_before_analysis' not in d
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if name=='judge':
            assert d['external_fact_required_before_analysis']==status
            return s(findings={'o0':['t0'],'o1':['t0']})  # attempted misuse as evidence of current status
        assert name=='composer' and d['analysis_tables'][0]['rows']==[[7]]
        return s(answer='Seven observations [1]. Current eligibility remains unknown.')
    result=asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert 'Seven observations' in result and r.task.status=='partial'
    a,b=r.task.requirements
    assert a.status=='open' and not a.refs and b.refs==('t0',)
    assert len(r.task.assessments)==1


def test_independence_cannot_authorize_unanchored_or_excluded_work(desk):
    w=workbench(desk)
    plan=Strategy(independent_outcome='o0')
    w.run.external_prerequisite=w.question
    assert planning.separate_assignment(plan,plan,w)==plan
    w.run.external_prerequisite='Some other requirement'
    w.run.context.publisher_only=True
    assert planning.separate_assignment(plan,plan,w)==plan
    assert not w.independent_measurement


def test_separate_marker_does_not_override_a_declared_dependency_or_narrow_a_source_constraint(desk):
    w=workbench(desk)
    task=w.run.task
    task.requirements.clear()
    task.question='Find the eligible cohort. Count pitches for those players.'
    w.run.external_prerequisite='eligible cohort'
    task.add('Count pitches','semantic','measurement')
    plan=Strategy(independent_outcome='o0',research_first=True,research=True,analysis=True)
    assert planning.separable_measurements(w.run)=={'o0':'Count pitches'}
    assert planning.separate_assignment(plan,plan,w)==plan
    assert not w.independent_measurement
    task.add('Count pitches for those players','coordinator','both')
    assert not planning.separable_measurements(w.run)
