"""Product lifecycle controls: isolated ledgers, synthetic data, no real providers."""
import asyncio
import json
from threading import Barrier, Event
import time

import httpx
import pytest

from ballagent import agent, api, archive, delivery, lab, model, product, progress, role_settings, sql_tools, telemetry
from ballagent.domain import Plan
from ballagent.execution import Execution
from ballagent.product_composer import Article
from ballagent.runtime import Stop
from test_native_deepseek import reply, wire
from test_research_desk import desk


def test_ready_sql_freezes_bindings_settles_once_and_commits_in_order(desk,monkeypatch):
    r=product.Limits().run();w=Execution(r,desk,'Compare.',{},False)
    r.source_catalog={'archive':{'listed_partition_years':[2021]},'postgres':{'date_coverage':['2022-03-01','2024-08-01']}}
    barrier=Barrier(2);completed=[]
    def execute(source,sql,years,inputs,work):
        assert not inputs and not r.tables
        barrier.wait(3)
        if source=='parquet':time.sleep(.04)
        completed.append(source)
        r.event('sql_execution',source=source)
        return {'rows':[[years[0]]],'columns':['year']},sql,{'years':years}
    monkeypatch.setattr(sql_tools,'execute',execute)
    a=lab.Action(tool='execute_sql',years=[2021,2022],sql='SELECT COUNT(*) AS n FROM pitches')
    def go(action):return lab.dispatch(action,w,r.entity_candidates)
    result=go(a)
    assert completed==['postgres','parquet']
    assert [v['rows'] for v in result['separate_results']]==[[[2021]],[[2022]]]
    assert [t['source'] for t in r.tables.values()]==['parquet','postgres']
    assert go(a)==result
    # Split vs explicit route, capitalization and spacing don't trigger a rescan.
    assert go(lab.Action(tool='execute_sql',years=[2021],source='parquet',sql='select count(*) as n  from pitches;'))['ref']=='t0'
    assert r.tools_left==r.limits.tools-2 and len(r.tables)==2
    metrics=telemetry.summary(r)
    assert metrics['native_reuse']==3 and metrics['parallel_waves']==1 and metrics['sql_executions']==2
    assert metrics['timeline']['native_work_ms']>=metrics['timeline']['native_wall_ms']
    with pytest.raises(ValueError,match='unknown request artifact'):
        go(lab.Action(tool='execute_sql',source='artifacts',input_artifacts=['t0'],sql='SELECT COUNT(*) FROM t0',
                      also_sql={'source':'artifacts','input_artifacts':['t2'],'sql':'SELECT COUNT(*) FROM t2'}))
    assert r.tools_left==r.limits.tools-2


def test_independent_reads_real_duckdb_detail_and_sibling_failure(desk):
    r=product.Limits().run();w=Execution(r,desk,'Measure',{},False)
    r.source_catalog={'archive':{'listed_partition_years':[2021]}}
    public=[];r.live=public.append
    def run(sql,other):
        return lab.dispatch(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql=sql,
                            also_sql={'source':'parquet','years':[2021],'sql':other}),w,{})
    measured='SELECT COUNT(*) AS n FROM pitches'
    v=run('SELECT release_speed, player_name FROM pitches ORDER BY game_pk',measured)
    detail=v['separate_results'][0]
    assert detail['rows'][0]==[90.,'Able, Jane'] and detail['total_rows']==7
    assert [s['ref'] for s in public]==['t0','t1'] and public[1]['rows']==[{'n':7}]
    assert len(public[0]['rows'])<=3 and 'Able, Jane' not in str(public)
    v=run('SELECT AVG(release_speed) AS speed FROM pitches','SELECT COUNT(unknown_field) FROM pitches')
    assert v['errors'] and v['separate_results'][0]['ref']=='t2' and len(public)==3
    assert len(r.tables)==3 and r.tools_left==r.limits.tools-4
    assert not progress.provisional('t0',r.tables['t0']|{'local_only':True})
    assert progress.milestone({'event':'navigation','query':'secret'}) is None


def test_lookup_dependency_barrier_then_bind_actual_winner(desk,monkeypatch):
    r=product.Limits().run();w=Execution(r,desk,'Compare Jane Able and Jo Gray.',{},False)
    pair=Barrier(2);done=[];lookup=archive.lookup
    def observed(*args,**kw):
        scope=args[1]
        if scope.metric=='pitch_speed':pair.wait(3)
        else:assert len(done)==2 and kw['expected_id']==102
        value=lookup(*args,**kw);done.append(scope.player);return value
    monkeypatch.setattr(archive,'lookup',observed)
    base=dict(competition='regular',year=2021,metric='pitch_speed')
    assert w.register(Plan.model_validate_json(json.dumps({'lookups':[dict(**base,key='x',player='Jane Able'),dict(**base,key='y',player='Jo Gray'),
        base|dict(player=None,metric='pitch_spin')],'pick':{'operands':['x','y'],'direction':'higher'}})))
    w.drain()
    assert [row.player_id for row in r.results]==[101,102,102]
    assert r.selection['subject']==1 and r.selection['lookups']==[2] and not w.pending()
    assert [e['event'] for e in r.events].count('ready_wave')==1


def test_pg_pair_and_operator_serial_policy(desk,monkeypatch):
    for width,kind in ((2,'postgres'),(1,'parquet')):
        monkeypatch.setenv('BASEBALL_PRODUCT_NATIVE_PARALLELISM',str(width))
        w=Execution(product.Limits.configured().run(),desk,'Test',{},False)
        order=[]
        def run():order.append('start');time.sleep(.01);order.append('end')
        w.ready([(kind,run),(kind,run)])
        assert order==['start','end','start','end']
    monkeypatch.setenv('BASEBALL_PRODUCT_NATIVE_PARALLELISM','3')
    with pytest.raises(Stop):product.Limits.configured()


def test_local_feedback_escalates_on_a_failed_decision_and_pins_win(desk,monkeypatch):
    r=product.Limits().run();r.simple_analysis=True;efforts=[]
    def params(role,data):return role_settings.invocation(role_settings.settings(role),role,r,data)
    async def decide(role,prompt,data,s,run):
        efforts.append(params(role,data)['thinking']['type'])
        if len(efforts)==1:return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(unknown) FROM pitches')
        return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
    w=Execution(r,desk,'Measure',{},False);r.source_catalog={'archive':{'listed_partition_years':[2021]}}
    assert asyncio.run(lab.analyze('Measure',w,decide)) is None
    assert asyncio.run(lab.analyze('Measure',w,decide)) is None and efforts==['disabled','enabled']
    assert params('composer',{})=={'thinking':{'type':'disabled'}}
    assert params('composer',{'inspection_complete':True})['reasoning_effort']=='low'
    assert params('composer',{'conflicts_not_findings':['conflicting reports']})['reasoning_effort']=='high'
    assert params('judge',{})=={'thinking':{'type':'disabled'},'temperature':0.2}
    assert params('judge',{'analysis_tables':[{'source':'python'}]})['reasoning_effort']=='low'
    assert params('judge',{'analysis_tables':[{'checked_comparisons':[{'rank':1}]}]})['reasoning_effort']=='low'
    monkeypatch.setenv('BASEBALL_PRODUCT_EFFORT_ANALYTICS','max');r.analytical_feedback=True
    assert params('analytics',{})['reasoning_effort']=='max'
    assert params('analytics',{'format_errors':['shape']})['reasoning_effort']=='max'


def test_declined_repair_does_not_dispatch_analytics_or_rebuy_assessment(desk):
    r=product.Limits().run();calls=[]
    async def roles(role,prompt,data,s,run):
        calls.append(role)
        if role=='semantic_interpreter':return s(intent=data['question'],outcome='Total and groups',depth='Include a breakdown')
        if role=='orchestrator':return s(action='plan') if data['phase']=='initialize' else s(action='finalize',reason='no_feasible_path')
        if role=='planner':return s(analysis=True)
        if role=='analytics':
            assert 'assessment_feedback' not in data
            return s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if role=='judge':return s(findings={'o0':['t0']},partial=['o0'],repair='compute missing breakdown')
        assert role=='composer' and data['analysis_tables'][0]['rows']==[[7]]
        return s(answer='Seven. No breakdown. [1]')
    result=asyncio.run(agent.ask('Count pitches and show a breakdown.',root=desk,run=r,call=roles))
    assert result.startswith('Seven') and r.task.terminal=='no_feasible_path'
    assert calls==['semantic_interpreter','orchestrator','planner','analytics','judge','orchestrator','composer']
    assert r.task.assessments[-1]['repair_suggestion']=='compute missing breakdown'


def test_finish_before_any_evidence_and_after_tool(desk):
    for early in (True,False):
        r=product.Limits().run();r.finish_signal=Event();calls=[]
        def emit(e):
            if e['event']==('request_context' if early else 'analysis_result'):r.finish_signal.set()
        r.emit=emit
        async def roles(role,prompt,data,s,run):
            calls.append(role)
            if role=='semantic_interpreter':return s(intent=data['question'],outcome='Counts by season and month',depth='Descriptive comparison')
            if role=='orchestrator':return s(direct_analysis=True)
            if role=='analytics':return s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches')
            if role=='judge':return s(findings={'o0':['t0']},partial=['o0'],repair='run a different operation')
            assert role=='composer' and 'Finish Now' in prompt
            assert bool(data['basis_lines']) is not early
            return s(answer='Stopped before verification.' if early else 'Seven pitches; no breakdown. [1]')
        result=asyncio.run(agent.ask('Count pitches by season and month.',root=desk,run=r,call=roles))
        assert r.task.terminal=='finish_now' and not r.acquiring()
        if early:assert result=='Stopped before verification.' and calls==['composer']
        else:
            assert calls==['semantic_interpreter','orchestrator','analytics','judge','composer'] and r.task.status=='partial'
            assert r.memory['native_tables']['t0']['rows']==[[7]]


def test_discretionary_wire_interrupted_not_retried_or_refunded(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    r=product.Limits().run();r.finish_signal=Event();sends=[]
    async def server(req):
        sends.append(json.loads(req.content))
        if len(sends)==1:
            r.finish_signal.set();await asyncio.sleep(10);pytest.fail('acquisition was not interrupted')
        return reply({'choices':[{'finish_reason':'stop','message':{'content':'So far.'}}],
                      'usage':{'prompt_tokens':100,'completion_tokens':3}})
    wire(monkeypatch,server)
    with pytest.raises(model.FinalizationReserve):asyncio.run(model.complete('analytics','Choose.',{},lab.Action,r))
    assert not r.restricted and not r.acquiring() and not r.product_meter.pending
    assert asyncio.run(model.complete('composer','Write.',{},Article,r)).answer=='So far.'
    st=product.status(r.limits,r.id)
    assert st['turn']['sends']==len(sends)==2 and st['turn']['unsettled']==1
    assert st['model_bounds_today']['reserved']==0 and st['turn']['output_tokens']==sends[0]['max_tokens']+3
    assert telemetry.summary(r)['interrupted_sends']==1


class Chunks(httpx.AsyncByteStream):
    def __init__(self,data):self.data=data
    async def __aiter__(self):
        for i in range(0,len(self.data),7):yield self.data[i:i+7]


def streamed(*parts,usage=True,done=True,reason='stop'):
    def frame(delta,stop=None):return {'choices':[{'index':0,'delta':delta,'finish_reason':stop}]}
    frames=[frame({'role':'assistant','reasoning_content':'private reasoning'}),
            *(frame({'content':text}) for text in parts),frame({},reason)]
    if usage:frames.append({'choices':[],'usage':{'prompt_tokens':50,'completion_tokens':40,'total_tokens':90}})
    data=b': keepalive\r\n\r\n'+b''.join(b'data: '+json.dumps(v,ensure_ascii=False).encode()+b'\r\n\r\n' for v in frames)
    return httpx.Response(200,headers={'Content-Type':'text/event-stream; charset=utf-8'},
                          stream=Chunks(data+(b'data: [DONE]\n\n' if done else b'')))


def test_stream_uses_only_sanitized_prose_and_complete_usage(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    def mock(req):
        body=json.loads(req.content);assert body['stream'] and body['stream_options']=={'include_usage':True}
        return streamed('记录。 [1, 23] https://unverified.example/line ', 'More text.')
    wire(monkeypatch,mock)
    r=product.Limits().run();public=[];r.live=public.append
    answer=asyncio.run(model.complete('composer','Write.',{'basis_lines':[1]},Article,r))
    assert answer.answer.endswith('More text.') and public[0]['text']=='记录。 [1]'
    assert not any(x in str((public,r.events)) for x in ('private reasoning','unverified.example','[1, 23]'))
    assert 'More text' not in str(r.events)
    assert product.status(r.limits,r.id)['turn']['unsettled']==0


def test_stream_cut_off_during_visual_preserves_article_and_settles(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    wire(monkeypatch,lambda req:streamed('The answer is complete. ', '\n::', ':visuals\n',
                                         '{"kind":"board", "title":"optional', reason='length'))
    run=product.Limits().run();drafts=[];run.live=drafts.append
    response=asyncio.run(model.complete('composer','Write.',{},Article,run))
    assert response.answer=='The answer is complete.'
    assert drafts and not any(k in str(drafts) for k in ('::','visuals','optional','board'))
    assert product.status(run.limits,run.id)['turn']['unsettled']==0


def test_cutoff_retains_completed_selector_but_not_partial_sibling(desk,monkeypatch):
    from ballagent.presentation import compile_views, split
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    wire(monkeypatch,lambda req:streamed('Answer.\n:::visuals\n', '{"kind":"park","park":"BOS@2025"}\n',
                                        '{"kind":"board","title":"private', reason='length'))
    run=product.Limits().run();drafts=[];run.live=drafts.append
    response=asyncio.run(model.complete('composer','Write.',{},Article,run))
    body,suffix=split(response.answer)
    assert body=='Answer.' and 'private' not in suffix and 'visuals' not in str(drafts)
    assert compile_views(run,suffix,'')['items'][0]['spec']['kind']=='park'
    assert any(e['event']=='visual_skipped' and 'output limit' in e['reason'] for e in run.events)


@pytest.mark.parametrize('case',['missing_usage','missing_done','refusal','hidden','inspect','review','length'])
def test_stream_control_frames_do_not_become_findings(case,desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture');r=product.Limits().run();public=[];r.live=public.append
    def server(req):
        if case=='inspect':return streamed('IN','SPECT t0:0')
        if case=='review':return streamed('R','EVIE','W o2 method')
        if case=='hidden':return streamed('<th','ink>hidden text ')
        if case=='refusal':return streamed(reason='content_filter')
        if case=='length':return streamed('A draft only ',reason='length')
        return streamed('draft ',usage=case!='missing_usage',done=case!='missing_done')
    wire(monkeypatch,server)
    call=model.complete('composer','Compose.',{},Article,r)
    if case=='inspect':assert asyncio.run(call).inspect=={'t0':0} and not public
    elif case=='review':assert asyncio.run(call).review=='o2 method' and not public
    else:
        with pytest.raises(Stop):asyncio.run(call)
    assert 'hidden' not in str(public) and 'private reasoning' not in str(public)
    assert product.status(r.limits,r.id)['turn']['unsettled']==int(case not in ('length','inspect','review'))
    if case=='length':assert public[-1]['text']==''


def test_stream_and_finish_use_exact_session_thread_and_request(desk,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    started=Event();known={};owner='A'*43
    def worker(q,r,*,cancel,previous,finish_now,progress):
        known['request']=r.id;started.set();progress({'type':'progress','message':'Checking the evidence.'})
        assert finish_now.wait(4) and not cancel.is_set()
        r.event('objective_terminal',reason='finish_now',status='partial')
        return 'A useful partial answer.'
    monkeypatch.setattr(delivery,'deliver',worker);monkeypatch.setattr(api.secrets,'token_urlsafe',lambda n:'T'*32)
    async def check():
        url='http://'+api.HOST
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.create_app()),base_url=url,
                headers={'Origin':url,'X-Baseball-Desk':'1'}) as client:
            client.cookies.set('desk_session',owner)
            task=asyncio.create_task(client.post('/api/ask',json={'question':'Measure'},headers={'Accept':'application/x-ndjson'}))
            assert await asyncio.to_thread(started.wait,2)
            key={'thread':'T'*32,**known}
            assert (await client.post('/api/ask',json={'question':'Other','thread':key['thread']})).status_code==409
            assert (await client.post('/api/finish',json=key|{'request':'0'*32})).status_code==404
            assert (await client.post('/api/finish',json=key|{'thread':'B'*32})).status_code==404
            assert (await client.post('/api/finish',json=key,headers={'Origin':'https://foreign.example'})).status_code==403
            client.cookies.clear();assert (await client.post('/api/finish',json=key)).status_code==404
            client.cookies.set('desk_session',owner)
            assert (await client.post('/api/finish',json=key)).status_code==202
            result=await task
            assert result.headers['cache-control']=='no-store'
            start,update,end=[json.loads(line) for line in result.text.splitlines()]
            assert start=={'type':'start',**key} and update['type']=='progress'
            assert end['type']=='terminal' and end['result']['answer']=='A useful partial answer.'
            assert end['result']['stop_reason']=='finish_now' and end['result']['usage']['turn']['sends']==0
            assert (await client.post('/api/finish',json=key)).status_code==404
    asyncio.run(check())
