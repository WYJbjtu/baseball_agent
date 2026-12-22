"""Check the role boundaries, not just final response strings."""
import asyncio
from ballagent import agent,composer
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Run
from test_cognitive import file,measure


def test_simple_lookup_avoids_other_specialists_and_sentence_check(tmp_path):
    file(tmp_path);r=Run();q='What was Ella Cruz’s 2017 cutter velocity?'
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work') if d['phase']=='initialize' else agent.Decision(action='finalize',reason='sufficient_evidence')
        if role=='planner':return Plan(outcome_ids=[0],lookups=[measure('Ella Cruz')])
        if role=='judge':assert s is Verdict;return Verdict(findings={'o0':['r0']})
        assert s is composer.Draft;return composer.Draft(order=[0])
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert '81.00 mph' in out
    assert [e['role'] for e in r.events if e['event']=='role']==['orchestrator','planner','judge','orchestrator','composer']


def test_unadmitted_result_never_authorizes_an_absence_assertion(tmp_path):
    file(tmp_path);r=Run();q='What was Ella Cruz’s 2017 cutter velocity?'
    async def call(role,p,d,s,r):
        if role=='planner':return Plan(lookups=[measure('Ella Cruz')])
        if role=='judge':assert s is Verdict;return Verdict(findings={'o0':[]})
        if role=='orchestrator':return agent.Decision(action='finalize',reason='no_feasible_path')
        return composer.Draft(lead=[{'text':'There are no measurements in the archive.','basis':[0]}])
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert r.results and not r.published
    assert 'no measurements in the archive' not in out and '81.00 mph' not in out
