"""Mechanism controls designed after the first cognitive final. No live cases replayed."""
import asyncio
from datetime import date
import pyarrow as pa
import pyarrow.parquet as pq

from ballagent import agent,analytics,composer,research
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Run,Stop
from test_cognitive import file,measure
from test_general import INDEX,SITE,response,route


def test_group_extreme_does_not_erase_three_independent_cells(tmp_path):
    rows=[{'player_name':'Grove, Ada','pitcher':42,'release_speed':v,'game_type':'R','game_date':date(2010,m,8)} for m,v in [(3,77.),(5,88.),(8,61.)]]
    pq.write_table(pa.Table.from_pylist(rows),tmp_path/'mlb_statcast_2010.parquet');q='Show Ada Grove means by month. Which is lowest?';r=Run()
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work')
        if role=='planner':return Plan(outcome_ids=[0,1],analysis=q)
        if role=='analytics':return analytics.Analysis(measure={'player':'Ada Grove','competition':'regular','year':2010,'metric':'pitch_speed'},group_by='month')
        if role=='judge':return Verdict(findings={'o0':['r0','r1','r2'],'o1':['r2']},select='lower')
        assert role=='composer';return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert len(r.published)==3 and 'Lowest observed group' in ans and '2010-08-01' in ans.split('Lowest observed group')[1]
    assert 'Not established' not in ans and not r.assessment.gaps


def test_named_winner_is_bound_by_id_on_later_round(tmp_path):
    file(tmp_path);q='Compare Ana Bray and Ella Cruz. Report the faster pitcher’s spin.';r=Run()
    async def call(role,p,d,s,r):
        if role=='orchestrator':return agent.Decision(action='plan',reason='dependent_work')
        if role=='planner' and not r.results:return Plan(outcome_ids=[0,1],lookups=[measure('Ana Bray',key='x'),measure('Ella Cruz',key='y')],pick={'operands':('x','y'),'direction':'higher'},revisit=True)
        if role=='planner':return Plan(lookups=[measure('Ana Bray',metric='pitch_spin')])
        if role=='judge':return Verdict(findings={'o0':['r0','r1'],'o1':['r2']},verified_pick=True)
        return composer.Draft()
    ans=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert '2,400.00 rpm' in ans and r.selection['lookups']==[2] and not r.assessment.gaps
    assert [e['origin'] for e in r.events if e['event']=='lookup'][-1]=='picked observation'


def test_seed_and_one_local_navigation_correction(route):
    base='https://'+SITE
    def server(req):
        if req.headers['host']==INDEX:return response([{'title':'Minutes','url':base+'/minutes'},{'title':'Other','url':'https://archive.example/other'}])
        if req.url.path=='/robots.txt':return response(b'User-agent: *\nDisallow: /private','text/plain')
        return response(f'<link rel="canonical" href="{base}/minutes"><article><h1>Meeting</h1><p>The match was canceled due to rain.</p></article>'.encode(),'text/html')
    wire=route(server);r=Run();calls=[]
    async def call(role,p,d,s,r):
        assert d['documents'][0]['url']==base+'/minutes' and len(d['documents'])==1;calls.append(role)
        if len(calls)==1:raise Stop('model_schema_mismatch')
        if len(calls)==2:assert d['format_errors'];return research.Navigate(action='open',document=0)
        return research.Navigate(action='finish',keep=[0])
    gap=asyncio.run(research.investigate('Why did play stop?',r,call,seed=('meeting minutes','web',[SITE])))
    assert not gap and r.passages[0].url==base+'/minutes' and len(wire)==3 and len(calls)==3
