"""Local reference indexing, retrieval and prompt projection, no live inference."""
import asyncio
import json

import pytest

from ballagent import agent, artifacts, knowledge_runtime, lab, model, product
from ballagent.domain import ProductVerdict, Understanding
from ballagent.execution import Execution
from ballagent.prompts import Prompts
from test_baseball_wiki import edition, published
from test_native_deepseek import reply, wire
from test_research_desk import desk


@pytest.mark.parametrize('query,expected',[
    ('defensive positions','term:position-numbers'),('防守局数','metric:defensive_innings'),
    ('fielding percentage','metric:fpct'),('caught stealing above average','metric:cs_above_average'),
    ('FRV','metric:frv'),('OAA','metric:oaa'),('catcher blocking','metric:blocks_above_average'),
    ('framing runs','metric:framing_runs'),('outfield arm','metric:arm_runs'),
    ('double switch','rule:substitution'),('DH rule','rule:dh-change'),
    ('bench','strategy:role-cost'),('position experience','method:fielding'),
    ('batting slot','rule:batting-order'),('platoon splits','strategy:platoon')])
def test_definition_is_indexed_with_applicability_and_provenance(published,query,expected):
    row=published.search(query,collection='metric' if expected.startswith('metric:') else 'domain')[0]
    assert row['id']==expected and published.inspect(row['ref'])['text']==row['text']
    assert row['source']=='editorial' and row['reviewed']=='2026-12-28'
    assert row['url'].startswith('https://') and row['version']=='baseball-1'
    if row['collection']=='metric':
        assert row['attributes']['unit'] and row['attributes']['calculable'] is False


@pytest.mark.parametrize('year,era',[(1998,1973),(2020,2020),(2021,2020),(2024,2022)])
def test_lineup_and_designated_hitter_rules_for_the_named_season(desk,edition,year,era):
    r=product.Limits().run()
    r.task.question=f'For a {year} NL home game, explain how the DH affects the starting lineup.'
    packet=Prompts(r,None,{}).build('semantic_interpreter',{},Understanding)
    notes=packet['knowledge_guidance_not_evidence']
    assert {item['ref'].partition('@')[0] for item in notes}=={'rule:lineup',f'rule:dh:{era}'}
    row,=[item for item in notes if 'effective' in item]
    assert row['effective'][0]<=year<=row['effective'][1]
    assert len(notes)<=2 and artifacts.size(notes)<=1200
    assert not r.tables and not r.passages and not r.task.requirements


def test_projected_context_is_optional_and_has_no_acquisition_effect(desk,edition,monkeypatch):
    r=product.Limits().run()
    r.task.question='Which infielders and outfielders should play?'
    r.task.understanding=Understanding(intent='Choose a team',outcome='Starting group',depth='Compare',
        deliverables=['batting_order'],fielding='experience')
    before=r.tools_left
    p=Prompts(r,Execution(r,desk,r.task.question,{},False),{})
    data=p.build('analytics',{},lab.Action)
    assert 'fielding_outs' in str(data['playbook_not_evidence'])
    assert 'fielding.started' in str(data['knowledge_guidance_not_evidence'])
    retrieved=data['knowledge_guidance_not_evidence']
    assert all(edition.inspect(note['ref'])['text']==note['guidance'] for note in retrieved)
    assert r.tools_left==before and not r.tables and not r.passages and not r.task.requirements
    assert not knowledge_runtime.baseball_hints(r,'web_research')
    assert not knowledge_runtime.baseball_hints(r,'orchestrator')
    for attr,value in [('publisher_scope',('example.org',)),('required_collection','player'),
                       ('local_material_excluded',True),('verify_prior',True)]:
        with monkeypatch.context() as m:
            m.setattr(r.context,attr,value)
            assert not knowledge_runtime.baseball_hints(r,'analytics')
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    assert not knowledge_runtime.baseball_hints(r,'analytics')


def test_projection_is_scoped_to_visible_methods_and_drops_before_evidence(desk,edition,monkeypatch):
    r=product.Limits().run()
    r.task.question='Compare these approaches.'
    r.tables['t0']={'version':{'source_relations':['fielding']}}
    r.tables['t1']={'version':{'source_relations':['savant_defense']},'local_only':True}
    p=Prompts(r,None,{})
    data=p.build('judge',{'analysis_tables':[{'ref':'t0'},{'ref':'t1','access':'private'}]},ProductVerdict)
    assert 'playbook:positions:' in str(data) and 'playbook:fielding-value:' not in str(data)
    assert 'knowledge_guidance_not_evidence' not in data
    r.task.question='Compare framing runs and FRV.'
    monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_JUDGE','8192')
    packet=p.project('judge',{'anchor':'a'*8000},ProductVerdict)
    assert len(packet['anchor'])==8000 and 'knowledge_guidance_not_evidence' not in packet
    event,=[e for e in r.events if e['event']=='baseball_guidance']
    assert len(event['refs'])==2 and not r.events[-1]['knowledge_guidance']


def test_intercepted_product_sends_include_the_exact_indexed_sections(desk,edition,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','offline-test')
    q='Count 2021 decisions and explain whether the total measures defensive innings.'
    run=product.Limits(replan_rounds=0).run()
    packets={}
    role=''
    def server(req):
        assert str(req.url)==model.URL
        from ballagent import credits
        messages=json.loads(req.content)['messages']
        assert credits.RETROSHEET in messages[0]['content'] and credits.REGISTER in messages[0]['content']
        user=json.loads(messages[1]['content'])
        packets[role]=user
        content={'semantic_interpreter':dict(intent=q,outcome='Count',depth='Brief interpretation',
                     requirements=[dict(quote=q,evidence='measurement')]),
                 'orchestrator':{},'planner':dict(analysis=q),
                 'analytics':dict(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',
                                  complete_on_success=True),
                 'judge':dict(findings={'o0':['t0']})}.get(role)
        return reply({'choices':[{'message':{'content':json.dumps(content) if content is not None
                           else 'Seven decisions [1].'},'finish_reason':'stop'}],
                      'usage':{'prompt_tokens':140,'completion_tokens':10}})
    wire(monkeypatch,server)
    async def intercept(name,prompt,data,schema,r):
        nonlocal role
        role=name
        return await model.complete(name,prompt,data,schema,r)
    asyncio.run(agent.ask(q,run=run,root=desk,call=intercept))
    assert run.tables['t0']['rows']==[[7]]
    ref=edition.inspect('metric:defensive_innings')['ref']
    for name in ('semantic_interpreter','planner','analytics','judge','composer'):
        notes=packets[name]['knowledge_guidance_not_evidence']
        assert [item['ref'] for item in notes].count(ref)==1
        assert any(e['event']=='prompt_context' and e['role']==name and ref in e['knowledge_guidance']
                   for e in run.events)
    assert not run.passages and not any(e['event']=='knowledge_retrieval' for e in run.events)
