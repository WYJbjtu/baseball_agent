"""Test the production lifecycle with independent scripted decisions and real native artifacts."""
import asyncio
from datetime import date
import json
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import agent, analytics, composer, research, web
from ballagent.domain import Plan, Verdict
from ballagent.runtime import Run, Stop
from test_general import SITE, INDEX, response, route


def file(root):
    rows=[dict(player_name=name,pitcher=pid,stand=side,pitch_type='FC',game_type='R',game_date=date(2017,6,1),release_speed=s,release_spin_rate=2400.)
          for name,pid,side,s in [('Bray, Ana',42,'L',92.),('Bray, Ana',42,'R',88.),('Cruz, Ella',31,'L',81.)]]
    pq.write_table(pa.Table.from_pylist(rows),root/'mlb_statcast_2017.parquet')


def measure(name,**kw):return dict(player=name,competition='regular',pitch='FC',metric='pitch_speed',year=2017)|kw


@pytest.mark.parametrize('mode',['forward','tie','missing','integer','next-round'])
def test_wait_on_handles_not_result_positions(tmp_path,mode):
    file(tmp_path);run=Run();q='Compare Ana Bray and Ella Cruz. Give the faster pitcher’s spin.'
    # Deliberately put the dependent job first and reverse the order of the operands.
    lookup=[measure(None,metric='pitch_spin'),measure('Ella Cruz',key='b'),measure('Ana Bray',key='a')]
    ops={'tie':('a','a'),'missing':('a','unseen'),'integer':(1,0)}.get(mode,('a','b'))
    async def call(role,prompt,data,schema,r):
        if role=='composer':return composer.Draft()
        if role=='orchestrator':return agent.Decision(action='finalize',reason='no_feasible_path')
        if role=='judge':return Verdict(findings={'o0':[f'r{i}' for i in range(len(r.results))]},verified_pick=True)
        if mode=='next-round' and 'results' in data:return Plan(lookups=[lookup[0]])
        return Plan(lookups=lookup[1:] if mode=='next-round' else lookup,pick={'operands':ops,'direction':'higher'},revisit=mode=='next-round')
    text=asyncio.run(agent.ask(q,root=tmp_path,run=run,call=call));valid=mode in ('next-round','forward')
    assert ('2,400.00 rpm' in text)==valid and len(run.results)==(3 if valid else 2)
    if valid:
        assert run.selection['operands']==[1,0] and run.selection['subject']==1 and run.results[2].player_id==42
        assert run.memory['observations'][0]['player_id']==42
    assert not any(e['event']=='action' and e.get('origin')=='picked observation' for e in run.events) or valid


def test_analytical_group_positive_and_composer_guard(tmp_path):
    file(tmp_path);run=Run();q='Summarize Ana Bray’s 2017 cutter velocity by batter side.';roles=[]
    async def call(role,p,d,s,r):
        roles.append(role)
        if role=='orchestrator':return agent.Decision(action='plan' if not r.results else 'finalize',reason='dependent_work' if not r.results else 'sufficient_evidence')
        if role=='planner':return Plan(outcomes=[q],analysis=q)
        if role=='analytics':return analytics.Analysis(measure=measure('Ana Bray'),group_by='batter_side')
        if role=='judge' and 'outcomes' in d:return Verdict(findings={q:['r0','r1']})
        if role=='composer':return composer.Draft(order=[1,0],lead=[{'text':'The measured speed was higher to left-handed hitters.','basis':[0,1]},
                                {'text':'She won the championship.','basis':[0]}, {'text':'Her official speed was 129 mph.','basis':[0]}])
        assert s==composer.Support and len(d['sentences'])==2;return composer.Support(supported=[0])
    text=asyncio.run(agent.ask(q,root=tmp_path,run=run,call=call))
    assert text.startswith('The measured speed was higher') and '129' not in text and 'championship' not in text
    assert [(r.scope.batter_side,r.value) for r in run.results]==[('L',92.),('R',88.)] and roles==['orchestrator','planner','analytics','judge','orchestrator','composer','judge']
    assert text.index('88.00 mph')<text.index('92.00 mph')


def test_judge_omission_drives_research_and_original_to_analytics(route,tmp_path):
    file(tmp_path);run=Run();url='https://'+SITE+'/roster';q='Who started the exhibition? Give her 2017 cutter speed.'
    def server(req):
        if req.headers['host']==INDEX:return response([{'title':'Outdated roster','url':url+'-old'},{'title':'Exhibition program','url':url}])
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        assert req.url.path=='/roster';return response(f'<link rel="canonical" href="{url}"><article><h1>Program</h1><p>Ana Bray started the exhibition.</p></article>'.encode(),'text/html')
    wire=route(server);roles=[]
    async def call(role,p,d,s,r):
        roles.append(role)
        if role=='planner':
            if 'results' in d:return Plan(outcomes=['Give her 2017 cutter speed'],lookups=[measure('Ana Bray')])
            return Plan(outcomes=['Who started the exhibition'],research='Identify the exhibition starter')
        if role=='web_research':
            if not d['documents']:return research.Navigate(action='search',query='exhibition program',source='web')
            if not d['window']:return research.Navigate(action='open',document=1)
            return research.Navigate(action='finish',keep=[0])
        if role=='orchestrator':
            if d['phase']=='initialize':return agent.Decision(action='plan',reason='dependent_work')
            if r.results:return agent.Decision(action='finalize',reason='sufficient_evidence')
            assert len(d['assessment']['open'])==1 and '2017 cutter speed' in d['assessment']['open'][0];return agent.Decision(action='plan',reason='dependent_work')
        if role=='judge':return Verdict(findings={'Who started the exhibition':['p0'],'Give her 2017 cutter speed':['r0','p0'] if r.results else []},referent={'name':'Ana Bray','passage':0})
        return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=run,call=call));assert '90.00 mph' in ans and url in ans
    assert run.origins=={0:[0]} and run.memory['observations'][0]['player_id']==42 and len(wire)==3
    assert roles==['orchestrator','planner','web_research','web_research','web_research','judge','orchestrator','planner','judge','orchestrator','composer']


def test_optional_finalization_cost_never_erases_valid_row(tmp_path):
    file(tmp_path);run=Run()
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work')
        if role=='planner':return Plan(lookups=[measure('Ella Cruz')])
        if role=='judge':return Verdict(findings={'speed':['r0']})
        raise Stop('model_budget')
    ans=asyncio.run(agent.ask('Ella Cruz speed?',root=tmp_path,run=run,call=call));assert '81.00 mph' in ans and run.memory and run.events[-1]['method']=='native fallback'
