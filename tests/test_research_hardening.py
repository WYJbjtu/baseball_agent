"""Post-study controls. Synthetic pitches, loopback-free responses and a temporary ledger."""
import asyncio
from dataclasses import replace
import json

import httpx
import pytest

from ballagent import aggregate, analytics, archive, lab, model, processing, product, providers, sql_tools
from ballagent.domain import Lookup, Ranking, Scope
from ballagent.execution import record
from ballagent.product_composer import Article
from ballagent.runtime import Stop
from test_foundation import staged, desk as sealed
from test_openai import Choice, mock
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


@pytest.fixture
def research(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')


def test_typed_inputs_keep_verified_origins(desk,research,monkeypatch):
    w=workbench(desk)
    scope=Scope(year=2021,competition='regular',player='Jane Able',metric='pitch_speed')
    row=archive.lookup(desk,scope,w.run)
    record(w.run,row)
    action=lab.Action(tool='execute_sql',source='artifacts',input_artifacts=['r0'],
                      sql='SELECT value AS speed,samples FROM r0')
    table=lab.tool(action,w,{})
    assert table['rows']==[[80.,3]]
    assert w.run.tables['t0']['version']['source_relations']==['pitches']
    assert w.run.tables['t0']['lineage']=={'parquet':[2021]}
    def calculate(code,inputs,seconds):
        assert inputs['r0']['rows']==[[101,80.,3,2021,'pitch_speed']]
        return 160.
    monkeypatch.setattr(lab.sandbox,'execute',calculate)
    result=lab.tool(lab.Action(tool='execute_python',input_artifacts=['r0'],code="result=r0['rows'][0][1]*2"),w,{})
    assert result['rows']==[[160.]]
    processing.authorize(w.run,dict(analysis_tables=[table,result]))
    w.run.context.local_source='logs'
    with pytest.raises(sql_tools.ToolError):lab.tool(action,w,{})
    assert not lab.reusable_tables(w.run,dict(native_tables=w.run.tables))
    w.run.context.local_source=None
    for source in ('PostgreSQL public.statcast_pitches','mlb_statcast_2020.parquet'):
        w.run.results[0]=replace(row,source=source)
        with pytest.raises(sql_tools.ToolError):lab.tool(action,w,{})
        with pytest.raises(Stop):processing.authorize(w.run,{})


def test_typed_breakdown_preserves_singletons_and_denominators(desk,research):
    w=workbench(desk)
    w.question='Compare the pitches of Jane Able.'
    w.groups[aggregate.Aggregate(year=2021,players=('Jane Able',))]=False
    gap=analytics.drain_groups(w)
    assert not gap
    row,=w.run.results
    from ballagent.answer import render
    assert 'mph: 90.0 (n=1)' in render(row) and 'rpm: unmeasured (n=0)' in render(row)
    assert row.value==row.samples==4
    cells={cell['pitch']:cell for cell in row.breakdown}
    assert cells['FF']==dict(pitch='FF',rows=2,usage_pct=50.,mph=[90.,1],rpm=[2200.,2])
    assert cells['CU']==dict(pitch='CU',rows=1,usage_pct=25.,mph=[70.,1],rpm=[None,0])
    assert cells[None]==dict(pitch=None,rows=1,usage_pct=25.,mph=[80.,1],rpm=[1900.,1])
    processing.authorize(w.run,dict(native_rows=[row.native()]))


def test_typed_single_measure_and_ranking_report_counts(desk,research):
    w=workbench(desk)
    scope=Scope(year=2021,competition='regular',player='Jane Able',metric='pitch_speed',pitch='CU')
    reading=archive.lookup(desk,scope,w.run)
    assert reading.value==70. and reading.samples==1
    assert archive.lookup(desk,scope.model_copy(update=dict(metric='pitch_rows')),w.run).value==1
    spec=Ranking(scope=Lookup(**scope.model_dump() | dict(player=None)),minimum=1,direction='highest',limit=2)
    rows,gap=archive.rank(desk,spec,w.run)
    assert not gap and [(row.player_id,row.value,row.samples) for row in rows]==[(102,78.,1),(101,70.,1)]


@pytest.mark.parametrize('statement',[
    'SELECT game_pk,AVG(release_speed) AS v FROM pitches GROUP BY 1',
    "SELECT COUNT(*),SUM(release_speed) FROM pitches WHERE pitch_type='FF' AND game_pk<2 AND game_type='R'",
    'SELECT MAX(release_speed) FILTER (WHERE game_pk=1 OR game_pk=0) FROM pitches',
    'SELECT MIN(CASE WHEN game_pk=0 THEN release_speed ELSE 0 END) FROM pitches',
    'SELECT AVG(COALESCE(release_speed,0)) FROM pitches WHERE game_pk<2',
    'SELECT MEDIAN(release_speed) FROM pitches WHERE game_pk<2',
    'SELECT AVG(release_speed) FROM pitches UNION ALL SELECT AVG(release_speed) FROM pitches WHERE game_pk<2',
])
def test_direct_singletons_are_inspectable(desk,research,statement):
    w=workbench(desk)
    table=sql(w,statement)
    assert table['rows'] and table['rows']==w.run.tables['t0']['rows']
    assert lab.retain_tables(w.run,w.run.tables)['t0']['rows']==table['rows']
    processing.authorize(w.run,dict(analysis_tables=[table]))
    checked,=lab.tool(lab.Action(tool='inspect_artifact',input_artifacts=['t0']),w,{})
    assert checked['rows']==table['rows'] and checked['method']==statement


def test_direct_statistics_preserve_original_values_and_order(desk,research):
    w=workbench(desk)
    table=sql(w,"""SELECT pitcher, AVG(release_speed) AS v, COUNT(release_speed) AS n,
                    SUM(CASE WHEN release_speed>85 THEN 1 ELSE 0 END) AS fast,
                    MAX(release_speed) FILTER (WHERE game_type='R') AS peak
                   FROM pitches WHERE game_type='R' GROUP BY pitcher
                   HAVING COUNT(release_speed)>1 ORDER BY v DESC""")
    assert table['rows']==[[102,83.,2,1,88.],[101,80.,3,1,90.]]
    assert table['columns']==['pitcher','v','n','fast','peak']
    processing.authorize(w.run,dict(analysis_tables=[table]))
    for q in ['SELECT game_pk, COUNT(release_speed) AS n FROM pitches GROUP BY game_pk',
              'SELECT game_pk, AVG(CASE WHEN release_speed>80 THEN 1 ELSE 0 END) FROM pitches GROUP BY 1',
              'SELECT AVG(release_speed) AS v FROM pitches WHERE release_speed IS NULL',
              'SELECT AVG(release_speed) FROM pitches UNION ALL SELECT AVG(release_speed) FROM pitches']:
        assert 'rows' in sql(w,q)


def test_repeating_a_pitch_across_joins_keeps_method_for_review(staged,research):
    w=sealed(staged)
    result=sql(w,"""SELECT p.game_pk,AVG(p.release_speed) AS v
                       FROM pitches p JOIN appearances q ON p.game_pk=q.game_pk GROUP BY 1""")
    assert [1,80.] in result['rows'] and [2,None] in result['rows']
    assert 'JOIN appearances' in w.run.tables[result['ref']]['code']


def test_production_profile_unchanged(desk):
    assert sql(workbench(desk),'SELECT AVG(release_speed) FROM pitches WHERE game_pk=0')['rows']==[[90.]]


@pytest.mark.parametrize('variant',['missing','wrong','correct','stream_missing','stream_changed','stream_correct'])
def test_research_verifies_identity_before_settlement(monkeypatch,research,variant):
    monkeypatch.setenv('DEEPSEEK_API_KEY','offline')
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL','deepseek-flash')
    monkeypatch.setenv('BASEBALL_PRODUCT_STUDY','substitution-v1')
    run=product.Limits().run()
    usage=dict(prompt_tokens=100,completion_tokens=10,prompt_cache_hit_tokens=20)
    name='deepseek-flash'
    def respond(req):
        assert json.loads(req.content)['model']==name
        if variant.startswith('stream'):
            chunks=[dict(choices=[dict(index=0,delta=dict(content='Hello world. '),finish_reason='stop')]),
                    dict(model=name,choices=[],usage=usage)]
            if variant!='stream_missing':chunks[0]['model']=name
            if variant=='stream_changed':chunks[1]['model']='deepseek-v4-pro'
            events=''.join('data: '+json.dumps(c)+'\n\n' for c in chunks)+'data: [DONE]\n\n'
            return httpx.Response(200,stream=httpx.ByteStream(events.encode()),headers={'content-type':'text/event-stream'})
        packet=dict(usage=usage,choices=[dict(finish_reason='stop',message=dict(content='{"count":4}'))])
        if variant!='missing':packet['model']=name if variant=='correct' else 'deepseek-v4-pro'
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(packet).encode()))
    mock(monkeypatch,respond)
    if variant.startswith('stream'):
        run.live=lambda item:None
        turn=model.complete('composer','Explain.',{},Article,run)
    else:
        turn=model.complete('planner','Count.',{},Choice,run)
    if variant.endswith('correct'):
        assert asyncio.run(turn)
    else:
        with pytest.raises(Stop,match='unexpected_response_model'):asyncio.run(turn)
    state=product.status(run.limits,run.id)
    assert state['turn']['sends']==1
    assert bool(state['turn']['unsettled'])==(not variant.endswith('correct'))
    assert bool(state['substitution']['held_nano'])==bool(state['turn']['unsettled'])
    assert providers.matches_response('gpt-6.2-sol','gpt-6.2-sol-2026-10-10')
    assert not providers.matches_response('gpt-6.2-sol',None)


def test_reconciliation_rejects_a_settled_wrong_identity(tmp_path,monkeypatch,research):
    from hashlib import sha256
    from tools.provider_reconcile import reconcile
    monkeypatch.setenv('BASEBALL_PRODUCT_STUDY','substitution-v1')
    def save(path,value):
        path.write_text(json.dumps(value))
        return sha256(path.read_bytes()).hexdigest()
    name='deepseek-flash'
    job=dict(name='trial',case='one',model=name,variant='seven',experiment='A')
    panel=save(tmp_path/'panel',[dict(id='one',questions=['Synthetic'])])
    plan=tmp_path/'plan'
    pin=save(plan,dict(processing='research',sources={},panel='panel',sha256=panel,jobs=[job]))
    dest=tmp_path/'trial'
    dest.mkdir()
    save(dest/'job.json',dict(manifest=pin,job=job,roles={'planner':dict(model=name)},sources={}))
    meter=product.Limits().run().product_meter
    meter.dispatch=('deepseek','planner',name)
    meter.reserve(1000,200)
    meter.details=dict(response_model='deepseek-v4-pro',price=10_000,status='stop')
    meter.settle(50,10)
    (dest/'0.id').write_text(meter.request)
    with pytest.raises(ValueError,match='unverified response identity'):
        reconcile(plan,tmp_path)


@pytest.mark.parametrize('projection', ['*', 'speed, sample', 'speed + 1 AS adjusted, sample', '*, sample + 1 AS extra'])
def test_singleton_value_survives_raw_and_grouped_ctes(desk,research,projection):
    w=workbench(desk)
    table=sql(w,f"""WITH raw AS (
        SELECT pitcher,release_speed AS v,pitch_type FROM pitches WHERE game_type='R'
    ), grouped AS (
        SELECT pitcher,COUNT(*) AS sample,
               AVG(v) FILTER (WHERE pitch_type='FF') AS speed
        FROM raw GROUP BY GROUPING SETS ((pitcher),())
    )
    SELECT {projection} FROM grouped WHERE sample>=2 ORDER BY sample""")
    assert table['rows'] and table['rows']==w.run.tables['t0']['rows']
    assert lab.retain_tables(w.run,w.run.tables)['t0']['rows']==table['rows']


def test_filtered_projections_preserve_groups_and_do_not_expose_hidden_flags(desk,research):
    w=workbench(desk)
    query="""WITH grouped AS (
        SELECT pitcher, pitch_type, COUNT(release_speed) AS n, AVG(release_speed) AS speed
        FROM (SELECT * FROM pitches) raw GROUP BY pitcher, pitch_type
    ), projected AS (
        SELECT n AS sample, speed AS value FROM grouped
    ) """
    result=sql(w,query+'SELECT * FROM projected WHERE sample>=2')
    assert result['columns']==['sample','value'] and result['rows']==[[2,95.]]
    assert sql(w,query+'SELECT *, sample+1 AS extra FROM projected WHERE sample>=2')['rows']==[[2,95.,3]]
    assert sql(w,query+'SELECT value FROM projected WHERE sample=1 ORDER BY value')['rows']==[[70.],[78.],[80.],[88.]]
    assert sql(w,query+'SELECT sample FROM projected WHERE sample=1')['rows']==[[1]]*4


def test_joined_projected_pitch_key_needs_no_reduction(staged,research):
    w=sealed(staged)
    result=sql(w,"""WITH base AS (
        SELECT game_pk AS game_id,at_bat_number AS pa,pitch_number AS sequence_no,release_speed AS speed
        FROM pitches
    ) SELECT p.game_id,AVG(p.speed) AS v FROM base p
      JOIN appearances a ON p.game_id=a.game_pk GROUP BY 1""")
    assert [1,80.] in result['rows'] and [2,None] in result['rows']
    assert 'JOIN appearances' in w.run.tables[result['ref']]['code']


def test_selected_alias_preserves_singleton_measurements(desk,research):
    w=workbench(desk)
    table=sql(w,"""WITH grouped AS (
        SELECT game_pk,AVG(release_speed) AS v,v+1 AS shifted FROM pitches GROUP BY 1
    ), projected AS (
        SELECT *,shifted+1 AS adjusted FROM grouped
    ) SELECT adjusted FROM projected""")
    assert [92.] in table['rows'] and [None] in table['rows']
