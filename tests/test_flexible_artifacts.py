"""Exercise authored content on the existing worker, state and prompt paths."""
import asyncio
import json

import pytest
from pydantic import ValidationError

from ballagent import agent, answer, knowledge_runtime, lab, model, processing, product, product_composer
from ballagent.agent import Continuation
from ballagent.domain import Contribution, ProductVerdict, Strategy, TableReview
from ballagent.prompts import Prompts
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


def setup_workspace(root):
    w=workbench(root)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    w.run.task.add(w.question,'semantic','measurement')
    return w,w.run,w.run.workspace


def test_first_collection_edit_of_a_text_note_distinguishes_missing_from_null(desk):
    _,r,ws=setup_workspace(desk)
    ws.submit(r,'planner',[Contribution(text='baseline'),Contribution(text='open'),Contribution(content=None)])
    ws.submit(r,'analytics',[
        Contribution(op='merge',target='f0',base=1,content={'change':False},evidence=['t0']),
        Contribution(op='append',target='f1',base=1,content={'idea':3}),
        Contribution(op='merge',target='f2',base=1,content={'other':4})])
    updated=ws.read(r,'orchestrator','f0')
    assert updated['content']=={'change':False} and updated['text']=='baseline'
    assert updated['evidence']==['t0'] and updated['revision']==2
    assert ws.read(r,'planner','f1')['content']==[{'idea':3}]
    assert ws.read(r,'planner','f2')['content'] is None and len(ws.entries['f2'])==1
    assert 'merge' in ws.lane('analytics').receipts[-1]['error']


def test_cross_role_edits_and_review_of_unaffected_portions(desk):
    w,r,ws=setup_workspace(desk)
    first={'可行性?':[{'id':'custom','v':1.75,'tested':True},None],'gaps':[]}
    ws.receive(r,'planner',Strategy(analysis=True,updates=[
        dict(topic='奇怪な比較',tasks=['j0'],requirements=['o0'],content=first,evidence=['t0']),
        dict(verified=True),dict(content=False,requirements=['g9'])]))
    assert ws.serial==1 and len(ws.lane('planner').receipts)==3
    first['gaps'].append('changed outside')
    assert not ws.read(r,'web_research','f0')['content']['gaps']
    opened=Prompts(r,w,{}).build('judge',{},TableReview)
    assert opened['research_contributions'][0]['content']['可行性?'][1] is None
    reviews=[dict(id='f0',revision=1,status=status,path=['可行性?',i],basis='scope check')
             for i,status in enumerate(['supported','incorrect','unresolved'])]
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']},reviews=reviews),r)
    assert len(ws.read(r,'composer','f0')['scoped_reviews'])==2
    ws.receive(r,'analytics',lab.Action(tool='finish',updates=[
        dict(op='set',target='f0',base=1,path=['可行性?',1],content=False),
        dict(op='append',target='f0',base=1,path=['gaps'],content='stale')]))
    assert ws.lane('analytics').receipts[-1]['current']==2
    ws.submit(r,'web_research',[Contribution(op='append',target='f0',base=2,path=['gaps'],content={'check':None})])
    ws.receive(r,'orchestrator',Continuation(action='finalize',reason='sufficient_evidence',updates=[
        dict(op='merge',target='f0',base=3,content={'new field':0})]))
    item=ws.read(r,'composer','f0')
    assert item['revision']==4 and item['content']['new field']==0 and item['content']['gaps']==[{'check':None}]
    assert item['assessment']=='unreviewed' and 'citation_insert' not in item
    assert [v['path'] for v in item['scoped_reviews']]==[['可行性?',0]]
    assert ws.entries['f0'][0]['content']['可行性?'][1] is None and r.tables['t0']['rows']==[[7]]
    assert [row['author'] for row in ws.entries['f0']]==['planner','analytics','web_research','orchestrator']
    ws.submit(r,'planner',[Contribution(op='remove',target='f0',base=4,path=['new field'])])
    assert 'new field' not in ws.read(r,'analytics','f0')['content']


def test_links_pin_dependencies_and_permissions_reach_copies(desk):
    _,r,ws=setup_workspace(desk)
    ws.submit(r,'analytics',[Contribution(content=[7],evidence=['t0']),Contribution(content=True,links=['f0']),
                             Contribution(content=None),Contribution(content={'copy':[7]})])
    assert ws.read(r,'planner','f1')['links']=={'f0':1}
    assert ws.read(r,'planner','f2')['content'] is None
    ws.submit(r,'planner',[Contribution(op='link',target='f0',base=1,links=['f1'])])
    assert ws.serial==4
    ws.submit(r,'analytics',[Contribution(op='supersede',target='f0',base=1,content=[8],basis='new hypothesis')])
    assert not ws.read(r,'planner','f1') and ws.read(r,'planner','f0')['content']==[8]
    r.tables['t0']['local_only']=True
    assert not ws.read(r,'planner','f3')
    assert r.tables['t0']['rows']==[[7]]


@pytest.mark.parametrize('invalid',[float('nan'),float('inf'),{1:'invalid'},set(),object(),lambda:0,[{'x':() }]])
def test_only_json_can_be_stored(invalid):
    with pytest.raises(ValidationError):Contribution(content=invalid)


def test_large_object_inspection_and_unchanged_wire(desk):
    w,r,ws=setup_workspace(desk)
    ws.submit(r,'planner',[Contribution(content={'list':[str(i)*100 for i in range(200)]},evidence=['t0'])])
    pages=[];offset=0
    while True:
        page=knowledge_runtime.inspect_task(r,'f0','judge',offset=offset)
        assert ws.authorized(r,'judge',{'requested_pages':[page]})
        pages.extend(page['path_values'])
        if 'next_offset' not in page:break
        offset=page['next_offset']
    assert [item['path'] for item in pages]==[['list',i] for i in range(200)]
    page['path_values'][0]['value']='edited'
    assert not ws.authorized(r,'judge',{'requested_pages':[page]})
    page=lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['f0'],offset=offset),w,{})[0]
    assert page['offset']==offset
    for schema in (Strategy,Continuation,lab.Action):
        wire=json.loads(model.role_contract(schema,True)[0])
        assert 'updates' in wire['properties'] and 'content' in wire['$defs']['Contribution']['properties']


def test_compound_desk_revises_arbitrary_decision_in_place(desk):
    r=product.Limits().run()
    q='Design a calibration warning for the measured pitch sample.'
    async def role(name,prompt,d,s,run):
        if name=='semantic_interpreter':
            return s(intent=q,depth='Evaluate',outcome='Design a warning',deliverables=['calibration signal'],
                     requirements=[dict(quote=q,evidence='measurement')])
        if name=='orchestrator':
            if d['phase']=='initialize':return s(action='plan')
            return s(action='finalize',reason='sufficient_evidence',updates=[
                dict(op='set',target='f0',base=2,path=['level'],content='caution')])
        if name=='planner':
            return s(analysis=True,updates=[dict(topic='signal',content={'level':None,'checks':[]},requirements=['o0'])])
        if name=='analytics':
            assert d['research_contributions'][0]['content']['level'] is None
            if not run.tables:
                return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches')
            return s(tool='finish',input_artifacts=['t0'],updates=[
                dict(op='append',target='f0',base=1,path=['checks'],content='small sample',evidence=['t0'])])
        if name=='judge':
            view=d['research_contributions'][0]
            assert view['content']['checks']==['small sample'] and 'j1' in view['tasks']
            return s(findings={'o0':['t0']},reviews=[dict(id='f0',revision=view['revision'],status='qualified',
                                                         path=['checks',0],basis='Seven observations only')])
        if s is product_composer.Proofread:return s()
        item=d['research_contributions'][0]
        assert item['content']['level']=='caution' and item['scoped_reviews'][0]['status']=='qualified'
        return s(answer='Use caution with this sample of seven observations [1].')
    assert 'caution' in asyncio.run(agent.ask(q,root=desk,run=r,call=role))
    assert r.workspace.serial==3 and r.task.requirements[0].quote==q


def test_inert_nested_names_cannot_grant_access(desk,monkeypatch):
    from ballagent.runtime import Stop
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    _,r,ws=setup_workspace(desk)
    nested={'rows':[[False]],'ref':'t0','columns':['hypothesis'],'author':'other','png':'none'}
    ws.submit(r,'analytics',[Contribution(content={'nested':[nested]}),
                             Contribution(content={'nested':[nested]},evidence=['t0'])])
    assert ws.serial==1 and 'nested refs' in ws.lane('analytics').receipts[0]['error']
    data=ws.project(r,'judge',{},16000)
    assert data['research_contributions'][0]['author']=='analytics'
    processing.authorize(r,data,role='judge')
    data['research_contributions'][0]['content']['nested'][0]['rows']=[[0]]
    with pytest.raises(Stop):processing.authorize(r,data,role='judge')
    assert r.tables['t0']['rows']==[[7]]


def test_rejected_link_does_not_hide_target_or_clear_reviewed_warnings(desk):
    w,r,ws=setup_workspace(desk)
    ws.submit(r,'analytics',[Contribution(content=['ok','drop','caution'],evidence=['t0']),
                             Contribution(content=False,evidence=['t0'])])
    Prompts(r,w,{}).build('judge',{},TableReview)
    reviews=[dict(id='f0',revision=1,status=status,path=[i],basis='check')
             for i,status in [(0,'supported'),(2,'incorrect')]]
    reviews.append(dict(id='f1',revision=1,status='unsupported',basis='rejected'))
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']},reviews=reviews),r)
    ws.submit(r,'planner',[
        Contribution(op='link',target='f0',base=1,links=['f1']),
        Contribution(op='remove',target='f0',base=1,path=[1]),
        Contribution(op='qualify',target='f0',base=2,text='Follow up')])
    assert 'rejected dependency' in ws.lane('planner').receipts[0]['error']
    view=ws.read(r,'composer','f0')
    assert view['content']==['ok','caution']
    assert [(x['path'],x['status']) for x in view['scoped_reviews']]==[([0],'supported'),([1],'incorrect')]
    assert ws.scopes['f0',1][(2,)]['path']==[2]
