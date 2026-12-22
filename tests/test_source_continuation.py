"""A successful local investigation is not the terminal result of a compound turn."""
import asyncio

import pytest
from ballagent import agent, composer, research
from ballagent.domain import Plan, Verdict
from ballagent.runtime import Passage, Run, Stop
from test_cognitive import file, measure


@pytest.mark.parametrize('continuation',['measured','unavailable'])
def test_unpartitioned_source_assignment_yields_a_native_planning_handoff(tmp_path,monkeypatch,continuation):
    file(tmp_path);r=Run();q='Who captained the visitors? Measure that pitcher’s cutter speed in the local archive.'
    p=Passage('Visitors register','https://paper.example/visitors',14,'Ana Bray captained the visitors.')
    async def source(task,r,call,**kw):r.retain([p])
    monkeypatch.setattr(research,'investigate',source)
    async def call(role,prompt,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan' if not r.results else 'finalize',reason='dependent_work' if not r.results else 'sufficient_evidence')
        if role=='planner' and not r.passages:return Plan(research=True)
        if role=='planner':
            assert d['passages']==[{'ref':'p0',**p.native()}] and d['coordination']=='dependent_work'
            if continuation=='unavailable':raise Stop('model_transport_failure')
            return Plan(lookups=[measure('Ana Bray')])
        if s is Verdict:
            assert len(d['outcomes'])==2
            if not r.results:return s(findings={'o0':['p0'],'o1':[]},referent={'name':'Ana Bray','passage':0})
            return s(findings={'o0':['p0'],'o1':['p0','r0']})
        assert role=='composer';return composer.Draft()
    text=asyncio.run(agent.ask(q,run=r,root=tmp_path,call=call))
    assert p.url in text and any(e['event']=='continue' and e.get('reason')=='dependent_work' for e in r.events)
    if continuation=='measured':
        assert '90.00 mph' in text and r.origins=={0:[0]} and len(r.published)==1
    else:
        assert 'Not established:' in text and not r.published and '90.00' not in text


def test_coordinator_whole_question_cannot_hide_independent_original_clause(tmp_path,monkeypatch):
    file(tmp_path);r=Run();q='Who started the game? Measure the starter’s regular-season speed.'
    async def source(task,r,call,**kw):r.retain([Passage('Program','https://paper.example/game',2,'Ana Bray started.')])
    monkeypatch.setattr(research,'investigate',source)
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='finalize',reason='sufficient_evidence',requirements=[{'quote':q}])
        if role=='planner':return Plan(research=True,outcomes=[q]) if not r.passages else Plan(no_alternative=True)
        if role=='judge':return Verdict(findings={'o0':['p0'],'Who started the game?':['p0']})
        return composer.Draft()
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call))
    assert r.task.status=='partial' and r.task.gaps==['Measure the starter’s regular-season speed.'] and 'Still unresolved' in out


def test_can_revisit_even_when_passage_was_mapped_to_compound_outcome(tmp_path,monkeypatch):
    file(tmp_path);r=Run();q='Identify the pitcher in the festival record and measure her 2017 regular-season cutter spin from Statcast.'
    p=Passage('Festival','https://paper.example/festival',1,'The pitcher in the festival game was Ella Cruz.')
    async def source(task,r,call,**kw):r.retain([p])
    monkeypatch.setattr(research,'investigate',source)
    async def call(role,prompt,d,s,r):
        if role=='orchestrator':return agent.Decision(action='finalize' if r.results else 'plan',reason='sufficient_evidence' if r.results else 'dependent_work',requirements=[{'quote':q,'evidence':'both'}])
        if role=='planner' and not r.passages:return Plan(research=q)
        if role=='planner':return Plan(lookups=[measure('Ella Cruz',metric='pitch_spin')])
        if s is Verdict:return s(findings={'o0':['p0','r0'] if r.results else ['p0']},referent={'name':'Ella Cruz','passage':0})
        return composer.Draft()
    asyncio.run(agent.ask(q,run=r,root=tmp_path,call=call))
    assert r.origins=={0:[0]} and len(r.published)==1 and len([e for e in r.events if e['event']=='plan'])==2
