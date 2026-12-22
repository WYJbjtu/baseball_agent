"""Regressions for independent-review HOLDs and both directions of provenance."""
import asyncio
import pytest
from ballagent import agent, analytics, composer, research
from ballagent.domain import BranchCheck,Plan,Verdict
from ballagent.runtime import Passage,Run,Stop
from test_cognitive import file,measure


def test_repair_unresolved_handle_after_named_jobs(tmp_path):
    file(tmp_path);r=Run();q='Ana Bray or Ella Cruz: faster cutter, then her spin?'
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work')
        if role=='planner' and not r.results:return Plan(lookups=[measure(None,metric='pitch_spin'),measure('Ana Bray',key='a'),measure('Ella Cruz',key='b')],pick={'operands':('a','unknown'),'direction':'higher'},revisit=True)
        if role=='planner':return Plan(pick={'operands':('a','b'),'direction':'higher'})
        if role=='judge':return Verdict(findings={q:['r0','r1','r2']},verified_pick=True)
        return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert '2,400.00 rpm' in ans and r.results[2].player_id==42


def test_group_omission_and_specialist_budget(tmp_path):
    file(tmp_path);q='Break down Ana Bray cutters by batter side.'
    async def call(role,p,d,s,r):
        if role=='planner':return Plan(analysis=q,lookups=[measure('Ana Bray',batter_side='L')])
        if role=='analytics':
            if exhausted:raise Stop('finalization reserve')
            return analytics.Analysis(measure=measure('Ana Bray'),group_by='batter_side')
        if role=='judge':return Verdict(findings={q:['r0']})
        if role=='orchestrator':return agent.Decision(action='finalize',reason='no_feasible_path')
        return composer.Draft()
    for exhausted in (True,False):
        r=Run();ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert '92.00 mph' in ans
        assert ('Only part' in ans)!=exhausted and ('Analytical limitation' in ans)==exhausted
        assert len(r.results)==(1 if exhausted else 2) and r.tools_left==5


@pytest.mark.parametrize('verified',[False,True])
def test_selected_subject_research_depends_on_rows_and_independent_relation(tmp_path,monkeypatch,verified):
    file(tmp_path);q='Between Ella Cruz and Ana Bray who was faster? Cite the winner’s club.';r=Run()
    async def web_task(task,run,call,*,subject,seed=None):
        assert len(run.results)==2 and subject['player_id']==42
        run.retain([Passage('Record','https://paper.example/history',2,'Ana Bray played for the Woodlands.')]);return None
    monkeypatch.setattr(research,'investigate',web_task)
    async def call(role,p,d,s,r):
        if role=='planner':return Plan(outcomes=['who was faster','Cite the winner’s club'],lookups=[measure('Ana Bray',key='one'),measure('Ella Cruz',key='two')],pick={'operands':('one','two'),'direction':'lower'},research='Find her club',after_pick=True)
        if s is BranchCheck:return BranchCheck(direction='higher')
        if role=='judge':return Verdict(findings={d['outcomes'][0]:['r0','r1'],d['outcomes'][1]:['p0']},verified_pick=verified)
        if role=='orchestrator':return agent.Decision(action='finalize',reason='no_feasible_path')
        return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert ('Woodlands' in ans)==verified and r.research_links=={0:0}
    assert '90.00 mph' in ans and bool(r.memory)==verified


def test_cited_only_referent_requires_fresh_resolution(tmp_path):
    file(tmp_path);q='Who started?';r=Run();p=Passage('Calendar','https://paper.example/program',3,'Ana Bray started the exhibition.');r.retain([p])
    v=Verdict(findings={q:['p0']},referent={'name':'Ana Bray','passage':0});agent.compose(q,[],v,r,[p])
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work',use_prior_subject=True)
        if role=='planner':return Plan(lookups=[measure(None)])
        if role=='judge':return Verdict(findings={d['question']:['p0','r0']})
        return composer.Draft()
    turn=Run();ans=asyncio.run(agent.ask('How fast were her cutters in 2017?',root=tmp_path,run=turn,previous=r.memory,call=call));assert turn.origins=={0:[0]} and '90.00 mph' in ans
