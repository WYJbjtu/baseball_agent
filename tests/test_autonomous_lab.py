"""Native execution controls, no network or operator ledgers. Not a model quality grade."""
import asyncio
import json
from pathlib import Path
import pytest
from ballagent import agent, answer, composer, lab, model, product, sandbox, sql_tools, web, access
from ballagent.domain import Verdict
from ballagent.execution import Execution
from ballagent.stores import ConversationStore
from test_research_desk import desk


def test_query_batches_and_dependencies(desk):
    w=Execution(product.Limits().run(),desk,'population',{},False);w.run.source_catalog={'archive':{'listed_partition_years':[2021]}}
    def query(sql,refs=()):return lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],input_artifacts=list(refs),sql=sql),w,{})
    bad='SELECT AVG(unknown_metric) FROM pitches'
    with pytest.raises(sql_tools.ToolError,match='Binder'):query(bad)
    ranked=query("WITH s AS (SELECT pitcher, COUNT(*) AS n, COUNT(release_speed) AS measured, AVG(release_speed) AS mph FROM pitches WHERE game_type='R' GROUP BY pitcher HAVING COUNT(*)>=2) SELECT *, RANK() OVER (ORDER BY mph DESC) AS position FROM s ORDER BY position LIMIT 1")
    assert ranked['rows']==[[102,2,2,83.,1]]
    dependent=query("SELECT p.pitch_type,COUNT(*) AS n,AVG(p.release_speed) AS mph FROM pitches p JOIN t0 s ON p.pitcher=s.pitcher WHERE p.game_type='R' GROUP BY p.pitch_type ORDER BY p.pitch_type",['t0'])
    assert dependent['rows']==[['CU',1,78.],['FF',1,88.]] and dependent['inputs']==['t0']
    detail=query('SELECT release_speed FROM pitches ORDER BY game_pk LIMIT 4')
    assert detail['rows']==[[90.],[None],[70.],[80.]]
    page,=lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=[detail['ref']]),w,{})
    assert page['rows']==detail['rows'] and page['method']==w.run.tables[detail['ref']]['code']
    months=query('SELECT EXTRACT(MONTH FROM game_date) AS m,AVG(release_speed) AS mph FROM pitches GROUP BY 1');assert months['rows'][0][0]==5
    with pytest.raises(sql_tools.ToolError,match='not listed'):sql_tools.schema('parquet',[2099],w)


@pytest.mark.parametrize('query',["DELETE FROM pitches", "INSERT INTO pitches VALUES(0)",
    "UPDATE pitches SET release_speed=1", "TRUNCATE pitches", "DROP TABLE pitches",
    "ALTER TABLE pitches ADD COLUMN speed FLOAT", "CREATE TEMP TABLE t AS SELECT * FROM pitches",
    "COPY pitches TO 'copy.parquet'", "INSTALL httpfs", "LOAD httpfs", "SELECT getenv('HOME') FROM pitches",
    "SELECT * FROM read_csv_auto('outside.csv')", "SELECT * FROM duckdb_secrets()", 'SELECT 1; SELECT 2',
    'WITH x AS (DELETE FROM pitches RETURNING *) SELECT * FROM x', 'SELECT * FROM public.unlisted',
    "SELECT * FROM read_parquet('unknown')", 'SELECT pg_sleep(1) FROM pitches', "ATTACH 'unknown' AS extra",
    "SELECT 'unknown'::regclass FROM pitches", 'SELECT * INTO extra FROM pitches',
    'SELECT * FROM pg_catalog.pg_class', 'SELECT * FROM pitches FOR UPDATE'])
@pytest.mark.parametrize('source',['parquet','postgres'])
def test_fail_closed_ast(source,query):
    with pytest.raises(sql_tools.ToolError):sql_tools.compile_query(query,source,{'pitches'})


def test_isolation_and_science(tmp_path,monkeypatch):
    if sandbox.health()['state']!='verified isolated interpreter':pytest.skip(str(sandbox.health()))
    sentinel=tmp_path/'unmounted'
    sentinel.write_text('not an input')
    monkeypatch.setenv('PRIVATE_TEST_TOKEN','not for child')
    monkeypatch.setenv('DEEPSEEK_API_KEY','dummy-one')
    monkeypatch.setenv('OPENAI_API_KEY','dummy-two')
    code=f'''import os, socket, subprocess, resource
from scipy.stats import linregress
assert not os.path.exists({str(sentinel)!r}) and not os.path.exists('/proc/self/environ') and 'PRIVATE_TEST_TOKEN' not in os.environ
assert 'DEEPSEEK_API_KEY' not in os.environ and 'OPENAI_API_KEY' not in os.environ
for f in (socket.socket, lambda: subprocess.run(['/usr/bin/true']), lambda: open({str(sentinel)!r},'wb')):
    try:f()
    except OSError:pass
    else:raise AssertionError('unexpected privilege')
try:bytearray(1073741825)
except MemoryError:pass
else:raise AssertionError('address space not bounded')
result=linregress([1,2,3],inputs['t0']['rows'][0]).slope'''
    assert sandbox.execute(code,{'t0':{'rows':[[3,6,9]]}},10)==3
    assert sentinel.read_text()=='not an input'
    if Path(sandbox.sysconfig.get_path('platlib'),'matplotlib').exists():
        v=sandbox.execute('from matplotlib.figure import Figure\nfigure=Figure(figsize=(2,2));figure.subplots().plot(inputs["t0"]["rows"][0]);result={"n":3}',{'t0':{'rows':[[1,3,5]]}},10)
        assert sandbox.raster(v['__figure_png__']).startswith('iVBOR') and v['values']=={'n':3}
    monkeypatch.setenv('BASEBALL_PRODUCT_PYTHON','0')
    with pytest.raises(sql_tools.ToolError,match='disabled'):sandbox.execute('result=1',{},10)


def test_effective_support_and_explicit_withdrawal(desk):
    run=product.Limits().run();work=Execution(run,desk,'Measure the sample.',{},False);run.task.question=work.question;run.task.add(work.question,'coordinator','measurement')
    lab.tool(lab.Action(tool='execute_sql',sql='SELECT count(*) AS n FROM pitches',years=[2021],source='parquet'),work,{})
    for v in (Verdict(findings={'o0':['t0']}),Verdict(findings={})):
        assert answer.assess(work.question,[],v,run).refs==['t0'] and run.task.status=='supported'
    assert not answer.assess(work.question,[],Verdict(findings={},withdraw=['o0']),run).refs
    assert run.tables['t0']['rows']==[[7]] and run.task.gaps


def test_failed_revision_keeps_evidence_and_failed_followup_keeps_focus(desk):
    q='Count the pitch sample. Explain the hypothetical outcome.';run=product.Limits().run();plans=0
    async def roles(role,p,d,s,r):
        nonlocal plans
        if role=='semantic_interpreter':return s(intent=q,outcome='Count and explanation',depth='Compare to hypothetical')
        if role=='orchestrator':return s(action='plan',**({'reason':'change_strategy'} if 'reason' in s.model_fields else {}))
        if role=='planner':
            plans+=1
            if plans>1:raise model.ResponseSchemaError('model_schema_mismatch')
            return s(analysis=True)
        if role=='analytics':return s(tool='finish') if r.tables else s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT count(*) AS n FROM pitches')
        if role=='judge':return s(findings={'o0':['t0'],'o1':[]})
        return s()
    text=asyncio.run(agent.ask(q,root=desk,run=run,call=roles));assert '7' in text and run.task.status=='partial' and run.memory['native_tables']['t0']['rows']==[[7]]
    store=ConversationStore();store.commit('thread',q,run)
    failed=product.Limits().run();failed.event('conversation_focus',reuse=True,changed=False,action='plan');store.commit('thread','And then?',failed)
    assert store.get('thread')['analytical_focus']['request']==run.id and not store.get('other')
    other=product.Limits().run();other.event('conversation_focus',reuse=False,changed=True,action='plan');store.commit('thread','Change subject.',other)
    assert not store.get('thread').get('analytical_focus')


def test_discovery_offers_a_guarded_read_not_a_quote_or_reuse_grant(desk,monkeypatch):
    run=product.Limits().run();assert access.receipt(access.EXA_HELD)['held']
    with pytest.raises(Exception,match='external access hold'):
        async def guarded():
            async with access.allocation(access.EXA_HELD,run):raise AssertionError
        asyncio.run(guarded())
    async def listing(*a,**k):return json.dumps([{'title':[{'value':'Contemporary baseball'}],'url':'https://unreviewed.example/story','extract':'not permitted text'}]).encode()
    monkeypatch.setattr(web.search,'get',listing)
    _,why=asyncio.run(web.discovery('baseball',run,'web'));assert not why
    assert len(run.index_leads)==1 and not run.passages and 'not permitted text' not in str(run.index_leads)
    assert web.candidates(run)[0]['actions']==['open']
    assert web.document_rights('unreviewed.example',run)==dict(process=True,quote=False,conversation=False)
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"unreviewed.example":{"process":false}}')
    ps,gap=asyncio.run(web.read_document(0,run,'history',[]));assert not ps and 'policy' in gap
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"unreviewed.example":null}')
    monkeypatch.setenv('BASEBALL_WEB_DOCUMENT_RIGHTS','{"unreviewed.example":{"process":true,"quote":true}}')
    assert web.document_rights('unreviewed.example')==dict(process=True,quote=True,conversation=False)


def test_artifact_is_scoped_to_browser_thread_and_request(desk,monkeypatch):
    import httpx
    from ballagent import api
    q='count';monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    def deliver(question,run,**kwargs):
        w=Execution(run,desk,q,{},False);run.task.question=q;run.task.add(q,'coordinator')
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT count(*) AS n FROM pitches'),w,{})
        answer.assess(q,[],Verdict(findings={'o0':['t0']}),run);return 'fixture'
    monkeypatch.setattr(api.delivery,'deliver',deliver)
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.create_app()),base_url='http://127.0.0.1:8765',headers={'Origin':'http://127.0.0.1:8765','X-Baseball-Desk':'1'}) as c:
            r=(await c.post('/api/ask',json={'question':q})).json();params={k:r[k] for k in ('request','thread')}|{'ref':'t0'}
            assert (await c.get('/api/artifact',params=params)).json()['rows']==[[7]]
            assert (await c.get('/api/artifact',params=params|{'ref':'t1'})).status_code==404
            c.cookies.clear();assert (await c.get('/api/artifact',params=params)).status_code==404
    asyncio.run(check())
