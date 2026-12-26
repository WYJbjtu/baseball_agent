"""Role doubles, a temporary Wiki and the synthetic desk's Parquet fixture."""
import asyncio

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import agent, product, research
from test_baseball_wiki import edition, published
from test_research_desk import desk


@pytest.mark.parametrize('late,supported',[(False,True),(True,True),(True,False)])
def test_commissioned_lookup_reaches_analytics_and_late_support_can_reopen_planning(
        desk,edition,monkeypatch,late,supported):
    run=product.Limits(replan_rounds=2).run()
    who='Who won the 2021 NL Cy Young Award?'
    count='Count his regular season pitches in our 2021 sample.'
    question=who+' '+count
    pid,name=edition.inspect('award:cy-young:NL:2021')['people'][0]
    path=desk/'mlb_statcast_2021.parquet'
    table=pq.read_table(path)
    table=table.set_column(1,'pitcher',pa.array([pid]*5+[102]*2))
    table=table.set_column(0,'player_name',pa.array([name]*5+['Gray, Jo']*2))
    pq.write_table(table,path)
    calls=[]

    async def empty(*args,**kwargs):
        assert late and run.passages
        return 'No additional web material'
    monkeypatch.setattr(research,'investigate',empty)

    async def roles(role,prompt,d,s,r):
        calls.append(role)
        if role=='semantic_interpreter':
            return s(intent=question,outcome='Identify and count',depth='Sample',requirements=[
                dict(quote=who,temporal='historical'),dict(quote=count,evidence='measurement')])
        if role=='orchestrator':
            if d['phase']=='initialize':return s(action='plan')
            return s(action='finalize',reason='sufficient_evidence' if r.tables else 'no_feasible_path')
        if role=='planner':
            if not r.context.revisions:
                return s(knowledge=dict(query=who,year=2021,collection='history'),
                         research='Additional background' if late else None,analysis=count)
            assert late and supported and d['coordination']['newly_supported_sources']==['p0']
            return s(analysis=count)
        if role=='analytics':
            if not d['source_passages']:
                assert late
                return s(tool='request_research',query=who)
            assert name in d['source_passages'][0]['text']
            if not d['entities']:return s(tool='resolve_entity',query=name,years=[2021])
            return s(tool='execute_sql',years=[2021],complete_on_success=True,
                     sql=f"SELECT pitcher, COUNT(*) AS n FROM pitches WHERE pitcher={pid} AND game_type='R' GROUP BY 1")
        if role=='judge':
            if not supported:return s(findings={})
            return s(findings={'o0':['p0'],**({'o1':['t0']} if r.tables else {})})
        assert role=='composer'
        if supported:
            assert r.tables and r.tables['t0']['rows']==[[pid,4]], (calls,r.context.analysis_feedback)
            return s(answer=f'{name} [1]. The synthetic sample has four pitches [2].')
        return s(answer='I could not verify the identity.')

    asyncio.run(agent.ask(question,root=desk,run=run,call=roles))
    assert calls.count('planner')==1+int(late and supported)
    assert calls.count('analytics')==int(late)+2*int(supported)
    assert calls.count('composer')==1 and bool(run.tables)==supported
    assert sum(e['event']=='knowledge_retrieval' for e in run.events)==1
    assert sum(e['event']=='knowledge_before_analysis' for e in run.events)==int(not late)
    assert sum(e['event']=='sql_execution' for e in run.events)==int(supported)
    if supported:assert run.task.status=='supported'


@pytest.mark.parametrize('dependency,tools,measured',[(False,2,True),(False,1,True),(True,2,False)])
def test_missing_lookup_only_blocks_an_explicit_prerequisite(desk,edition,dependency,tools,measured):
    run=product.Limits(tools=tools,replan_rounds=0).run()
    q='Count 2021 pitches.'
    async def roles(role,prompt,d,s,r):
        if role=='semantic_interpreter':return s(intent=q,outcome='Count',depth='Sample')
        if role=='orchestrator':return s(action='plan')
        if role=='planner':return s(knowledge=dict(query='OBP' if tools==1 else 'zzqqzzqqzzqq'),analysis=q,research_first=dependency)
        if role=='analytics':
            assert measured and not d['source_passages']
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if role=='judge':return s(findings={'o0':['t0']})
        assert role=='composer'
        return s(answer='Seven pitches in the sample [1].' if measured else 'Input unavailable.')
    asyncio.run(agent.ask(q,root=desk,run=run,call=roles))
    assert bool(run.tables)==measured
    assert sum(e['event']=='tool_charge' for e in run.events)==(1 if tools==1 or dependency else 2)
    assert any(e['event']=='analysis_deferred' for e in run.events)==dependency
    assert any(e['event']=='knowledge_before_analysis' for e in run.events)==(not dependency and tools>1)
