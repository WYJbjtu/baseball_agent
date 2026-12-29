"""Offline schema-to-index and wire checks. Synthetic data only, no service access."""
import asyncio
from contextlib import closing
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import (agent, data_dictionary as dictionary, foundation_catalog as catalog,
                       knowledge, knowledge_build, knowledge_runtime, lab, mart_schema, model, product)
from test_mart_sql import mart
from test_foundation import desk as workbench
from test_native_deepseek import reply, wire
from test_research_desk import desk


@pytest.fixture
def physical(desk, mart, monkeypatch):
    for key in ('FOUNDATION_LOGS','WEB_ENABLED','RETROSHEET','KNOWLEDGE_ENABLED','FOUNDATION_NAMES'):
        monkeypatch.setenv('BASEBALL_'+key,'1')
    return mart


@pytest.fixture
def indexed(physical, monkeypatch):
    path = physical.parent/'test.sqlite3'
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(path))
    knowledge_build.build(path,physical,with_logs=False)
    return knowledge.Knowledge(path)


def test_schema_exactness_and_guardrails(physical,indexed,monkeypatch):
    expected = {k:v for k,v in catalog.RELATIONS.items() if k!='savant_defense'}
    expected['pitches'] = catalog.PITCHES
    meta = dictionary.verify(physical,indexed.path)
    assert meta==indexed.status()['dictionary']
    assert meta['tables']==len(expected) and meta['columns']==sum(map(len,expected.values()))
    assert knowledge_build.audit(indexed.path)['valid']
    indexed.path.with_suffix('.verified.json').write_text('{}')
    with pytest.raises(ValueError,match='immutable'):
        knowledge_build.restore(indexed.path,1)
    assert indexed.status()['dictionary']==meta
    assert 'player_batting_seasons' in '\n'.join(dictionary.markdown(physical))
    for table,fields in expected.items():
        row = indexed.inspect(f'schema:{table}')
        assert indexed.search(table,1,collection='schema',mode='structured')[0]['id']==row['id']
        assert row['attributes']['columns']==fields
        assert row['years']==[2018] and row['attributes']['joins']
        for field in fields:
            definition = dictionary.describe(table,field)
            assert all(definition.get(k) for k in ('name','meaning','aggregation','unit','null','source'))
    for name in ('des','sv_id','umpire'):
        assert not indexed.inspect('schema:pitches:'+name)
    assert dictionary.describe('game_summaries','home_runs')['name']=='Home club runs'
    assert dictionary.describe('player_batting_seasons','home_runs')['name']=='Home runs'
    assert indexed.search('logs.strikeouts',1)[0]['attributes']['meaning'].startswith('Credited pitching')
    assert 'Observed K' in indexed.search('player_seasons.strikeouts',1)[0]['attributes']['meaning']
    assert 'woba_denom' in indexed.search('pitches.woba_value',1)[0]['text']
    assert not indexed.search('player_batting_seasons.obp',collection='schema',allow_sources=('contract',),allow_schema=())
    assert not indexed.search('player_batting_seasons.obp',collection='schema',year=2016,mode='structured')
    with monkeypatch.context() as m:
        m.setitem(dictionary.UNIT,'pfx_x','invalid')
        with pytest.raises(ValueError,match='dictionary revision'):
            dictionary.verify(physical,indexed.path)
    with closing(sqlite3.connect(indexed.path)) as db, db:
        db.execute("DELETE FROM active WHERE id='schema:pitches:plate_x'")
    with pytest.raises(ValueError,match='incomplete dictionary'):
        dictionary.verify(physical,indexed.path)
    path = physical/'player_batting_seasons_2018.parquet'
    actual = pq.read_table(path)
    bad = actual.set_column(actual.column_names.index('obp'),'obp',pa.array([12]*len(actual)))
    pq.write_table(bad,path)
    with pytest.raises(ValueError,match='incompatible'):
        dictionary.records(physical)
    bad = actual.append_column('unreviewed',pa.array([12]*len(actual)))
    pq.write_table(bad,path)
    with pytest.raises(ValueError,match='incompatible'):
        dictionary.records(physical)


def test_wire_delivery_and_processor_scope(physical,indexed,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','offline-test')
    query = 'Count 2018 rows with a measured player_batting_seasons.obp.'
    identifier = 'schema:player_batting_seasons:obp'
    row = indexed.inspect(identifier)
    assert row['attributes']['type']=='DOUBLE' and 'nullif' in row['text']
    run = product.Limits(replan_rounds=0).run()
    work = workbench(physical)
    view = lab.tool(lab.Action(tool='inspect_schema',query='player_batting_seasons',
                              source='parquet',years=[2018],columns=['obp']),work,{})
    assert 'nullif' in view['fields']['obp']
    packets = {}
    role = ''
    def server(req):
        messages = json.loads(req.content)['messages']
        packets[role] = json.loads(messages[1]['content'])
        content = {'semantic_interpreter':dict(intent=query,outcome='Count',depth='Brief',
                        requirements=[dict(quote=query,evidence='measurement')]),
                   'orchestrator':{},'planner':dict(analysis=query),
                   'analytics':dict(tool='execute_sql',years=[2018],
                         sql='SELECT count(obp) AS n FROM player_batting_seasons',complete_on_success=True),
                   'judge':dict(findings={'o0':['t0']})}.get(role)
        return reply({'choices':[{'message':{'content':json.dumps(content) if content is not None
                              else 'Twenty measured rows [1].'},'finish_reason':'stop'}],
                      'usage':{'prompt_tokens':140,'completion_tokens':10}})
    wire(monkeypatch,server)
    async def intercept(name,prompt,data,schema,r):
        nonlocal role
        role = name
        return await model.complete(name,prompt,data,schema,r)
    asyncio.run(agent.ask(query,run=run,root=physical,call=intercept))
    assert run.tables['t0']['rows']==[[20]]
    for role in ('semantic_interpreter','planner','analytics','judge','composer'):
        notes = packets[role]['knowledge_guidance_not_evidence']
        assert any(n['ref']==row['ref'] and n['guidance']==row['text'] for n in notes)
    assert 'player_fielding_seasons' in str(packets['planner']['capabilities_not_evidence'])
    assert 'player_batting_seasons' in str(packets['analytics']['logical_schema'])
    assert not run.passages
    assert row['ref'] in str(knowledge_runtime.hints(query,run,'analytics'))
    for key,value in [('BASEBALL_PRODUCT_PROCESSING','common'),('BASEBALL_RETROSHEET','0'),
                      ('BASEBALL_FOUNDATION_LOGS','0')]:
        with monkeypatch.context() as m:
            m.setenv(key,value)
            assert identifier not in str(knowledge_runtime.hints(query,run,'analytics'))
            assert not knowledge_runtime.source_allowed(run,knowledge_runtime.snapshot(row))

@pytest.mark.parametrize('relation',list(mart_schema.FIELDS))
def test_curated_exclusive_relation_scope(relation,monkeypatch):
    from ballagent.foundation_reader import analytical_sources
    for switch in ('WEB_ENABLED','RETROSHEET','FOUNDATION_LOGS','FOUNDATION_NAMES'):
        monkeypatch.setenv('BASEBALL_'+switch,'1')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    request = f'Use only the {relation} table.'
    assert knowledge.local_limit(request)==relation
    r = product.Limits().run()
    knowledge_runtime.constrain_request(r,request)
    assert r.context.named_logs and r.context.local_source==relation
    assert analytical_sources(r)=={relation}
    with monkeypatch.context() as m:
        m.setenv('BASEBALL_PRODUCT_PROCESSING','common')
        assert not analytical_sources(r)
    knowledge_runtime.constrain_request(r,'Use only the pitches table.')
    assert r.context.local_source=='conflict'
