"""Exercise actual product serialization, synthetic observations and a disposable ledger."""
import asyncio
import json

import httpx

from ballagent import interactive, lab, model, role_settings
from ballagent.prompts import Prompts
from test_foundation import desk, staged
from test_interactive import configure


def test_analytics_wire_sequence(staged,monkeypatch):
    configure(monkeypatch,openai=900)
    w=desk(staged)
    r=w.run
    w.question=r.task.question='Compare batter opportunities in recorded decisions and completed trips.'
    r.task.add(w.question,'coordinator','measurement')
    interactive.prepare(r,'Expert','Medium')
    actions=iter([
        dict(tool='execute_sql',years=[2021],sql='SELECT batter, COUNT(*) AS decisions FROM pitches GROUP BY batter ORDER BY batter'),
        dict(tool='execute_sql',years=[2021],sql='SELECT batter, COUNT(*) AS trips FROM plate_appearances WHERE completed GROUP BY batter ORDER BY batter'),
        dict(tool='inspect_artifact',input_artifacts=['t0','t1']),
        dict(tool='execute_sql',source='artifacts',input_artifacts=['t0','t1'],
             sql='SELECT t0.batter, decisions, trips FROM t0 JOIN t1 USING (batter) ORDER BY t0.batter',complete_on_success=True)])
    wires=[]
    def reply(request):
        wires.append(json.loads(request.content))
        packet=dict(model='gpt-6.2-sol',status='completed',
            output=[dict(type='message',role='assistant',content=[dict(type='output_text',text=json.dumps(next(actions)))])],
            usage=dict(input_tokens=4000,output_tokens=80,total_tokens=4080,
                       input_tokens_details=dict(cached_tokens=0,cache_write_tokens=0)))
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(packet).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    async def invoke(role,prompt,data,schema,run):
        role_settings.activate(run.product_meter.selection)
        payload=Prompts(run,w,{}).build(role,data,schema)
        return await model.complete(role,prompt,payload,schema,run)
    assert asyncio.run(lab.analyze(w.question,w,invoke)) is None
    assert len(wires)==4 and all(b['store'] is False for b in wires)
    # Count every page, including nested tools. Only the explicit inspection
    # should repeat the two independent input measurements.
    def pages(value):
        if isinstance(value,dict):
            if value.get('ref') and value.get('rows'):yield value['ref']
            value=list(value.values())
        if isinstance(value,list):
            for child in value:yield from pages(child)
    inputs=[json.loads(w['input'][-1]['content']) for w in wires]
    assert [list(pages(d)) for d in inputs]==[[],['t0'],['t1'],['t0','t1']]
    assert r.tables['t2']['inputs']==['t0','t1']
    assert r.tables['t2']['rows']==[[100,1,1],[200,3,1],[201,1,1],[202,1,1]]


def test_filtered_multi_operand_inspection_including_failure(staged):
    w=desk(staged)
    for key in ('batter','pitcher'):
        lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
                 sql=f'SELECT {key},COUNT(*) AS n FROM pitches GROUP BY 1 ORDER BY 1'),w,{})
    query=lab.Action(tool='inspect_artifact',pages={
        't0':dict(where={'batter':[100,201]},columns=['batter','n']),
        't1':dict(offset=1,limit=1),'h0':dict(limit=1)})
    first,second,failed=lab.tool(query,w,{})
    assert first['rows']==[[100,1],[201,1]] and first['matching_rows']==2 and first['total_rows']==4
    assert second['offset']==1 and second['rows']==w.run.tables['t1']['rows'][1:2]
    assert 'error' in failed and 'rows' not in failed
    assert first['method']==w.run.tables['t0']['code'] and 'partitions' not in first['version']
    assert 'partitions' in w.run.tables['t0']['version']


def test_repeat_of_same_page_under_different_args_is_not_progress(staged):
    w=desk(staged)
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],
             sql='SELECT COUNT(*) AS n FROM pitches'),w,{})
    requests=iter([dict(input_artifacts=['t0']),dict(pages={'t0':{'limit':1}})])
    async def role(name,prompt,data,s,r):
        if request:=next(requests,None):
            return s(tool='inspect_artifact',**request)
        assert 'unchanged' in data['recent_tools'][-1]['result'][0]
        return s(tool='finish',input_artifacts=['t0'])
    assert asyncio.run(lab.analyze('Check this scope.',w,role)) is None
    from ballagent.telemetry import artifact_usage
    assert artifact_usage(w.run.events)['unchanged_pages']==1
    assert [e['repeated'] for e in w.run.events if e['event']=='reference_inspect']==[False,True]


def test_batting_start_and_position_workload_are_distinct(tmp_path,monkeypatch):
    from ballagent import foundation,knowledge_runtime
    from test_foundation import observation,store_day
    # Same appearance count, substantially different workload. The first
    # observation is not necessarily the start of the game.
    exposure=[(31,31,31,32),(32,31,31,31)]
    rows=[observation(i+1,game_pk=g,fielder_6=pid,fielder_4=63-pid)
          for g,game in enumerate(exposure,1) for i,pid in enumerate(game)]
    store_day(tmp_path,rows)
    root=tmp_path/'edition'
    foundation.build(tmp_path/'raw',root,[2021])
    w=desk(root)
    view=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql="""
      SELECT fielder_6, COUNT(DISTINCT game_pk) AS games_seen, COUNT(*) AS decisions
      FROM pitches GROUP BY fielder_6 ORDER BY fielder_6"""),w,{})
    assert view['rows']==[[pid,sum(pid in g for g in exposure),sum(g.count(pid) for g in exposure)]
                          for pid in (31,32)]==[[31,2,6],[32,2,2]]
    assert 'defensive quality' in str(view['population_checks'])
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    guidance=knowledge_runtime.analytical_hints('role fit and player selection',w.run,'analytics')
    assert 'lineup_order=1' in str(guidance) and 'First observed defense' in str(guidance)
    guidance=knowledge_runtime.analytical_hints('batting order',w.run,'composer')
    assert 'run or win gain' in str(guidance)


def test_large_method_batch_defers_complete_pages_and_keeps_single_inspection(staged):
    w=desk(staged)
    lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches'),w,{})
    for i in range(1,12):
        w.run.tables[f't{i}']=dict(w.run.tables['t0'],code='/*'+'x'*11800+str(i)+'*/ SELECT COUNT(*) AS n FROM pitches')
    pages=lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=list(w.run.tables)),w,{})
    assert len(pages)==12 and pages[0]['rows']==[[6]] and 'separately' in pages[-1]['error']
    for p in pages:
        if 'ref' in p:assert p['method']==w.run.tables[p['ref']]['code']
    last,=lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['t11']),w,{})
    assert last['method']==w.run.tables['t11']['code']


def test_mixed_figure_batch_attaches_only_real_images(staged):
    from test_native_deepseek import image_run
    w=desk(staged)
    w.run.tables=image_run()[0].tables
    async def role(name,prompt,data,schema,run):
        if not data['recent_tools']:
            return schema(tool='inspect_artifact',input_artifacts=['t0','t1','t2'],visual=True)
        assert data['visual_refs']==['t1']
        table,image,private=data['recent_tools'][-1]['result']
        assert table['rows'] and image['figure'] and 'rows' not in private
        return schema(tool='finish',input_artifacts=['t0'])
    assert asyncio.run(lab.analyze('Check the figure against the table.',w,role)) is None
