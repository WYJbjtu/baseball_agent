"""Synthetic Research Desk turns, real local measurements, no provider traffic."""
import asyncio
from copy import deepcopy
import json

import pytest

from ballagent import agent, answer, continuity, deepseek_web, knowledge_runtime, lab, model, product, research, semantic
from ballagent.domain import Contribution, ProductVerdict, TableReview
from ballagent.prompts import Prompts
from ballagent.stores import ConversationStore
from test_native_deepseek import tools, wire, reply, URL
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


@pytest.mark.parametrize('inspect',[False,True])
def test_native_measurements_and_a_recommendation_travel_separately(desk,inspect):
    q='Which recorded pitch comparison is more reliable, and why?'
    run=product.Limits().run()
    roles=[]
    async def decide(role,prompt,data,schema,r):
        roles.append(role)
        if role!='analytics':
            assert 'recent_tools' not in data and 'update_receipts' not in data
        if role=='semantic_interpreter':
            return schema(intent=q,outcome='Compare samples',depth='Decision',deliverables=['recommendation'],
                          requirements=[dict(quote=q,evidence='measurement')])
        if role=='orchestrator':
            if data['phase']=='initialize':return schema(action='plan')
            assert data['research_contributions'][0]['assessment']=='unsupported'
            return schema(action='finalize',reason='sufficient_evidence')
        if role=='planner':return schema(analysis=True)
        if role=='analytics':
            if not r.tables:
                return schema(tool='execute_sql',years=[2021],
                    sql="SELECT COUNT(*) AS n FROM pitches WHERE game_type='R'",
                    also_sql=dict(source='parquet',years=[2021],
                        sql="SELECT COUNT(release_speed) AS measured FROM pitches WHERE game_type='R'"))
            return schema(tool='finish',input_artifacts=['t0','t1'],updates=[
                dict(topic='recommendation',text='Use the speed sample only for velocity.',
                     details={'tradeoff':'One decision lacks a speed.'},evidence=['t0','t1']),
                dict(text='Every decision has measured velocity.',evidence=['t0'])])
        if role=='judge':
            assert [c['revision'] for c in data['research_contributions']]==[1,1]
            assert [r.tables[k]['rows'] for k in ('t0','t1')]==[[[6]],[[5]]]
            return schema(findings={'o0':['t0','t1']},reviews=[
                    dict(id='f0',revision=1,status='supported',basis='Five speeds in six recorded decisions.'),
                    dict(id='f1',revision=1,status='unsupported',basis='Coverage differs.')])
        assert role=='composer'
        if inspect and not data.get('inspection_complete'):
            return schema(inspect={'f0':0})
        item,=data['requested_pages' if inspect else 'research_contributions']
        assert run.workspace.authorized(run,role,data)
        assert item['details']['tradeoff']=='One decision lacks a speed.'
        assert item['citations']==[1,2] and item['assessment']=='supported'
        return schema(answer='Use the five measured speeds [2]. One of six decisions lacks speed [1, 2].')
    text=asyncio.run(agent.ask(q,root=desk,run=run,call=decide))
    assert 'five measured' in text and roles.count('analytics')==2 and roles.count('composer')==1+int(inspect)
    assert set(run.assessment.refs)=={'t0','t1'}
    assert run.workspace.tables is run.tables and run.workspace.lane('planner').tools==[]
    assert 'speed sample only' not in str(run.events)
    assert not knowledge_runtime.inspect_task(run,'f1','composer')


def test_incremental_conflict_review_withdrawal_and_retraction(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    sql(w,'SELECT AVG(release_speed) AS v FROM pitches')
    r=w.run
    ws=r.workspace
    def update(**args):ws.submit(r,'analytics',[Contribution(**args)])
    def judge(revision,**kw):
        Prompts(r,w,{}).build('judge',{'analysis_tables':[]},TableReview)
        return answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0','t1']},reviews=[
            dict(id='f0',revision=revision,status='supported',basis='Checked both populations')],**kw),r)
    update(text='Sample includes missing speeds.',evidence=['t0'])
    update(op='extend',target='f0',base=1,evidence=['t1'],details={'sample':'recorded decisions'})
    update(op='correct',target='f0',base=1,text='Stale correction.',basis='Late reply')
    assert ws.serial==2 and 'stale' in ws.lane('analytics').receipts[-1]['error']
    assert not ws.read(r,'composer','f0')
    judge(1)
    revised=ws.read(r,'composer','f0')
    assert revised['assessment']=='unreviewed' and 'citation_insert' not in revised
    judge(2)
    assert ws.read(r,'composer','f0')['evidence']==['t0','t1']
    page=knowledge_runtime.inspection(r,'composer',{'f0':0})
    page['basis_lines']=[1,2]
    assert ws.authorized(r,'composer',page)
    r.context.local_source='logs'
    assert not ws.authorized(r,'composer',page)
    assert 'Checked both populations' not in str(r.task.inspect_assessment('a1'))
    r.context.local_source=None
    r.context.required_collection='rules'
    assert not ws.read(r,'planner','f0')
    r.context.required_collection=None
    update(op='qualify',target='f0',base=2,text='Only this fixture.')
    assert not ws.authorized(r,'composer',page)
    revised=ws.read(r,'composer','f0')
    assert revised['assessment']=='unreviewed' and 'citation_insert' not in revised
    update(op='supersede',target='f0',base=3,text='Use counts only.',basis='Changed scope',evidence=['t0'])
    assert 'fixture' in ws.entries['f0'][2]['text']
    judge(4,notes=[dict(ref='t1',outcome='o0',status='incorrect',defect='population',summary='Wrong group')])
    assert ws.read(r,'composer','f0')['evidence']==['t0']
    judge(4,notes=[dict(ref='t0',outcome='o0',status='incorrect',defect='identity',summary='Wrong owner')])
    assert not ws.read(r,'composer','f0') and not ws.read(r,'planner','f0')
    update(op='withdraw',target='f0',base=4,basis='Wrong owner')
    assert ws.serial==5 and r.tables['t0']['rows']==[[7]]


def test_authorized_restore_rebinds_and_requires_new_assessment(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    r=w.run
    r.workspace.submit(r,'analytics',[Contribution(text='All competitions combined.',evidence=['t0'])])
    Prompts(r,w,{}).build('judge',{},TableReview)
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']},reviews=[
        dict(id='f0',revision=1,status='supported',basis='Unfiltered count.')]),r)
    time=[1]
    store=ConversationStore(lambda:time[0])
    store.commit('one',w.question,r)
    assert 'research_content' not in store.memory['one']
    next_work=workbench(desk)
    later=next_work.run
    semantic.candidates('Compare to before',store.get('one'),later)
    sql(next_work,"SELECT COUNT(*) AS n FROM pitches WHERE game_type='R'")
    assert continuity.retrieve(later,'h0','planner')=='t1'
    hypothesis=knowledge_runtime.inspect_task(later,'f0','planner')
    assert hypothesis['evidence']==['t1'] and hypothesis['assessment']=='unreviewed'
    assert hypothesis['prior']==r.id+':f0'
    assert not later.workspace.read(later,'composer','f0')
    later.context.local_source='logs'
    assert not later.workspace.read(later,'planner','f0')
    time[0]=1000
    assert not store.get('one') and not store.get('two') and not store.archives


def restored_comparison(desk):
    original=workbench(desk)
    r=original.run
    sql(original,'SELECT COUNT(*) AS n FROM pitches')
    sql(original,'SELECT AVG(release_speed) AS avg_speed FROM pitches')
    r.workspace.submit(r,'analytics',[
        Contribution(content={'checks':['all competitions']},evidence=['t0']),
        Contribution(target='f0',base=1,op='append',path=['checks'],content='all speeds measured'),
        Contribution(target='f0',base=2,op='merge',content={'open':['coverage']})])
    Prompts(r,original,{}).build('judge',{},TableReview)
    reviews=[dict(id='f0',revision=3,status=status,path=path,basis='Check coverage.')
             for path,status in [([], 'supported'),(['checks',0],'supported'),(['checks',1],'incorrect')]]
    answer.assess(original.question,[],ProductVerdict(findings={'o0':['t0','t1']},reviews=reviews),r)
    store=ConversationStore(lambda:1)
    store.commit('thread',original.question,r)
    later=workbench(desk)
    semantic.candidates('Compare to before',store.get('thread'),later.run)
    sql(later,"SELECT COUNT(*) AS n FROM pitches WHERE game_type='R'")
    assert continuity.retrieve(later.run,'h0','planner')=='t1'
    assert not later.run.workspace.entries  # uncited table still belongs to the disclosure basis
    assert continuity.retrieve(later.run,'h1','planner')=='t2'
    return later,store


def test_edit_restored_copy_with_fresh_whole_review(desk):
    w,store=restored_comparison(desk)
    r=w.run
    ws=r.workspace
    packet=store.archives['thread'][0]
    frozen=deepcopy(packet)
    origin=packet['analytical_focus']['request']+':f0'
    initial=ws.read(r,'planner','f0')
    assert initial['revision']==3 and initial['evidence']==['t1'] and initial['assessment']=='unreviewed'
    assert ws.entries['f0'][0]['content'] is not packet['research_content']['f0']['changes'][-1]['content']
    assert [(v['path'],v['status']) for v in initial['scoped_reviews']]==[(['checks',1],'incorrect')]
    ws.submit(r,'planner',[
        Contribution(target='f0',base=3,op='merge',content={'next':{'sample':6}},
                     requirements=['o0'],evidence=['t0']),
        Contribution(target='f0',base=3,op='set',path=['open'],content=[]),
        Contribution(target='f0',base=4,op='remove',path=['checks',0])])
    assert ws.lane('planner').receipts[-2]['current']==4
    assert [row['revision'] for row in ws.entries['f0']]==[3,4,5]
    view=ws.read(r,'judge','f0')
    assert view['content']['next']=={'sample':6} and view['prior']==origin
    assert view['evidence']==['t1','t0'] and view['requirements']==['o0']
    assert view['scoped_reviews'][0]['path']==['checks',0]
    def judge(revision,path):
        Prompts(r,w,{}).build('judge',{},TableReview)
        answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0','t1']},reviews=[
            dict(id='f0',revision=revision,status='supported',path=path,basis='Checked this turn.')]),r)
    judge(4,[])
    judge(5,['next'])
    assert not ws.read(r,'composer','f0')
    judge(5,[])
    assert ws.read(r,'composer','f0')['assessment']=='qualified'
    ws.submit(r,'analytics',[Contribution(target='f0',base=5,op='set',path=['checks',0],
                                          content='some speeds absent')])
    assert not ws.read(r,'composer','f0') and not ws.rejected('f0',6)
    ws.submit(r,'planner',[Contribution(content='linked comparison',links=['f0'])])
    assert not ws.read(r,'composer','f1')
    judge(6,[])
    item=ws.read(r,'composer','f0')
    assert item['assessment']=='supported' and item['citation_insert']=='{{finding:f0:6}}'
    assert ws.read(r,'composer','f1')['links']=={'f0':6}
    projected=dict(research_contributions=[item],basis_lines=item['citations'])
    assert ws.authorized(r,'composer',projected)
    r.context.verify_prior=True
    assert not ws.authorized(r,'composer',projected) and not ws.read(r,'composer','f1')
    r.context.verify_prior=False
    withdrawal=Contribution(target='f0',base=6,op='withdraw',basis='Discard comparison')
    ws.submit(r,'planner',[withdrawal])
    assert ws.read(r,'analytics','f0')['revision']==6
    ws.submit(r,'analytics',[withdrawal])
    ws.restore(r)
    assert len(ws.entries)==2 and ws.entries['f0'][-1]['op']=='withdraw'
    assert not ws.read(r,'planner','f0') and not ws.read(r,'composer','f1')
    assert packet==frozen and 'research_content' not in (r.memory or {})


def test_replacement_does_not_drop_import_permissions(desk,monkeypatch):
    w,_=restored_comparison(desk)
    r=w.run
    ws=r.workspace
    replace=Contribution(target='f0',base=3,op='supersede',basis='Update context',content=1,evidence=['t0'])
    r.context.verify_prior=True
    ws.submit(r,'planner',[replace])
    r.context.verify_prior=False
    r.tables['t2']['local_only']=True
    ws.submit(r,'planner',[replace])
    assert ws.serial==1 and not ws.read(r,'analytics','f0')
    r.tables['t2'].pop('local_only')
    ws.submit(r,'planner',[replace])
    assert ws.serial==2 and ws.read(r,'judge','f0')['evidence']==['t0']
    assert ws.entries['f0'][-1]['prior']==ws.entries['f0'][0]['prior']
    with monkeypatch.context() as env:
        env.setenv('BASEBALL_PRODUCT_PROCESSING','common')
        assert not ws.read(r,'planner','f0')
    assert ws.read(r,'judge','f0')['revision']==4
    r.event('invalid_prior_tables',origins=[r.tables['t2']['version']['retained_from']])
    assert not ws.read(r,'planner','f0')
    ws.submit(r,'planner',[replace.model_copy(update={'base':4,'op':'correct'})])
    assert ws.serial==2


def test_web_updates_link_kept_blocks_without_exposing_navigation(tools,monkeypatch):
    r=tools
    async def post(*args,**kwargs):
        return {'results':[dict(title='Schedule',url=URL,content='The first game was postponed.')]}
    monkeypatch.setattr(deepseek_web,'_post',post)
    async def decide(role,prompt,data,schema,run):
        if not data['searches']:return schema(action='search',query='schedule')
        return schema(action='finish',keep=[0],updates=[
            dict(text='An opening game was moved.',evidence=['w0']),
            dict(text='Not in the window.',evidence=['w8'])])
    assert not asyncio.run(research.investigate('What changed?',r,decide))
    assert r.workspace.serial==1
    assert r.workspace.read(r,'planner','f0')['evidence']==['p0']
    assert 'opening game' not in str(r.events)
    r.context.publisher_scope=('elsewhere.example',)
    assert not r.workspace.read(r,'planner','f0')


def test_wire_finish_retains_authored_delta_only(tools,monkeypatch):
    r=tools
    def mock(request):
        body=json.dumps(dict(tool='finish',updates=[
            dict(text='A possible explanation.',topic='hypothesis'),
            dict(text='spoof',details={'origin':'runtime'}),dict(verified=True)]))
        return reply(dict(choices=[dict(message=dict(role='assistant',content=body),finish_reason='stop')],
            usage=dict(prompt_tokens=20,completion_tokens=50,total_tokens=70)))
    wire(monkeypatch,mock)
    action=asyncio.run(model.complete('analytics',lab.PROMPT,{},lab.Action,r))
    update,=action.updates
    assert update.text=='A possible explanation.'
    r.workspace.submit(r,'analytics',action.updates)
    revised=r.workspace.read(r,'composer','f0')
    assert revised['assessment']=='unreviewed' and 'citation_insert' not in revised
    r.workspace.submit(r,'web_research',[Contribution(op='withdraw',base=1,target='f0',basis='No')])
    assert r.workspace.serial==1


def test_local_only_inputs_cannot_be_named_by_updates_or_inspected(desk):
    w=workbench(desk)
    sql(w,'SELECT pitcher,release_speed FROM pitches')
    w.run.tables['t0']['local_only']=True  # Explicitly restricted input
    w.run.workspace.submit(w.run,'analytics',[Contribution(text='Private',evidence=['t0'])])
    assert not w.run.workspace.entries
    assert not knowledge_runtime.inspect_task(w.run,'f0','planner')


def test_live_revision_does_not_mutate_an_assessed_checkpoint(desk):
    w=workbench(desk)
    r=w.run
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    r.workspace.submit(r,'analytics',[Contribution(text='Old wording.',evidence=['t0'])])
    Prompts(r,w,{}).build('judge',{},TableReview)
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']},reviews=[
        dict(id='f0',revision=1,status='supported',basis='Total row count')]),r)
    prior=r.memory['research_content']['f0']
    r.workspace.submit(r,'analytics',[Contribution(op='correct',target='f0',base=1,basis='New scope',
                       text='Unreviewed wording.',evidence=['t0'])])
    assert len(prior['changes'])==1
    assert 'Unreviewed wording' not in str(r.memory)
    revised=r.workspace.read(r,'composer','f0')
    assert revised['assessment']=='unreviewed' and 'citation_insert' not in revised


def test_intervening_correction_refreshes_specialist_feedback(desk):
    w=workbench(desk)
    r=w.run
    r.diagnostics=True
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    r.workspace.submit(r,'analytics',[Contribution(text='Earlier wording.',evidence=['t0'])])
    assert research.Navigate(action='inspect',compare=['t0','f0']).compare==['t0','f0']
    async def role(name,prompt,data,schema,run):
        if not data['recent_tools']:return schema(tool='inspect_artifact',input_artifacts=['f0'])
        if r.workspace.serial==1:
            assert 'Earlier wording' in str(data['recent_tools'])
            return schema(tool='describe_field',query='pitcher',updates=[
                dict(op='correct',target='f0',base=1,basis='Correction',text='Current wording.',evidence=['t0'])])
        assert 'Earlier wording' not in str(data)
        assert r.workspace.authorized(r,name,data)
        return schema(tool='finish',input_artifacts=['t0'])
    asyncio.run(lab.analyze(w.question,w,role))
    assert r.workspace.serial==2 and 'Earlier wording' not in str(r.events)


def test_parallel_edits_commit_in_order_and_cannot_lose_the_first_change(desk):
    w=workbench(desk)
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    run=w.run
    ws=run.workspace
    ws.submit(run,'analytics',[Contribution(text='Original.',evidence=['t0'])])
    async def race():
        async def propose(wording):
            base=ws.read(run,'analytics','f0')['revision']
            await asyncio.sleep(0)
            return Contribution(target='f0',base=base,op='qualify',text=wording)
        changes=await asyncio.gather(propose('First.'),propose('Second.'))
        ws.submit(run,'analytics',changes)
    asyncio.run(race())
    assert ws.read(run,'planner','f0')['text']=='Original. First.'
    assert 'stale' in ws.lane('analytics').receipts[-1]['error']
    assert ws.serial==2


def test_requested_finding_needs_its_complete_citation_basis(desk):
    from ballagent.prompts import fit_evidence
    w=workbench(desk)
    r=w.run
    sql(w,'SELECT COUNT(*) AS n FROM pitches')
    r.workspace.submit(r,'analytics',[Contribution(text='All pitch records.',evidence=['t0'])])
    page=knowledge_runtime.inspection(r,'judge',ProductVerdict(inspect={'f0':0}).inspect)
    Prompts(r,w,{}).build('judge',page,ProductVerdict)
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0']},reviews=[
        dict(id='f0',revision=1,status='supported',basis='Row count only')]),r)
    page=knowledge_runtime.inspection(r,'composer',{'f0':0})
    data=dict(page,basis_lines=[1,2],evidence_lines=[dict(citation=2,text='Separate evidence.')])
    limited=fit_evidence(r,'composer',data,3000)
    assert not limited['requested_pages'] and limited['inspection_omitted']==[{'ref':'f0','offset':0}]
    assert r.workspace.authorized(r,'composer',limited)
    data['analysis_tables']=[{'ref':'t0','citation':1}]
    complete=fit_evidence(r,'composer',data,5000)
    assert complete['requested_pages'][0]['text']=='All pitch records.'
    assert 1 in complete['basis_lines'] and r.workspace.authorized(r,'composer',complete)
