"""Exercise real product wire and SQLite boundaries offline; no operator state or keys."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os

import httpx
import pytest

from ballagent import deepseek_web, model, product, web
from ballagent.domain import Plan
from ballagent.runtime import Stop


@pytest.fixture
def local(monkeypatch, tmp_path):
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setenv('DEEPSEEK_API_KEY','placeholder-test-credential')
    return product.Limits()


def test_reservations_shared_and_never_refund_an_interruption(local):
    policy=replace(local,profile='cloud',daily_input_tokens=1836,daily_output_tokens=1950)
    def claim(_):
        run=policy.run()
        try: run.reserve_send(100,650)
        except model.FinalizationReserve: return False
        return True
    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(claim,range(10)))==3
    assert product.status(policy)['today_utc']=={'sends':3,'input_tokens':1836,'output_tokens':1950,'unsettled':3}
    assert (product.directory()/'usage.sqlite3').stat().st_mode & 0o077==0


@pytest.mark.parametrize('case',['shape','invalid usage','http failure','pause','refused','no capacity','timeout'])
def test_product_terminal_accounting(case,local,monkeypatch):
    policy=replace(local,profile='cloud',daily_input_tokens=1,daily_output_tokens=2000) if case=='no capacity' else local
    def reply(req):
        assert str(req.url)==model.URL
        if case=='pause': return httpx.Response(200,headers={'retry-after':'100'})
        if case=='http failure': return httpx.Response(503)
        if case=='timeout': raise httpx.ReadTimeout('test')
        obj={'choices':[{'message':{'content':'{"revisit":123}'},'finish_reason':'stop'}],
             'usage':{'prompt_tokens':92,'completion_tokens':7,'total_tokens':99}}
        if case=='refused': obj['choices'][0]['message']['refusal']='no'
        if case=='invalid usage': obj['usage']['total_tokens']=42
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(obj).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(model.httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    run=policy.run()
    with pytest.raises(Stop) as error:
        asyncio.run(model.complete('planner','offline',{},Plan,run))
    a=product.status(policy,run.id)
    assert a['turn']['sends']==(0 if case=='no capacity' else 1)
    assert a['provider_pause']==(case=='pause')
    if case=='shape':
        assert isinstance(error.value,model.ResponseSchemaError)
        assert a['turn']==dict(sends=1,input_tokens=92,output_tokens=7,unsettled=0)
        assert not run.restricted
    elif case=='no capacity': assert a['last_send'] is None
    else:
        assert a['turn']['input_tokens']>92 and a['turn']['output_tokens']==model.settings('planner').output and run.restricted
        with pytest.raises(Stop): run.outbound()
    # New request can reserve after ordinary failure, but not explicit restrictions.
    next_run=local.run()
    if case=='pause':
        with pytest.raises(Stop,match='paused'):next_run.reserve_send(20,650)
    else: next_run.reserve_send(20,650)
    assert os.environ['DEEPSEEK_API_KEY'] not in str(a) + str(run.events)


def test_local_wire_continues_above_former_day_turn_and_role_limits(local,monkeypatch):
    # Only a private synthetic product DB; leave the operator's history alone.
    monkeypatch.setenv('BASEBALL_PRODUCT_DAILY_SENDS','1')
    with product.transaction() as c:
        c.executemany('INSERT INTO sends(request,input,output,state) VALUES(?,?,?,?)',
                      [('old',4000,400,'settled')]*101)
    policy=product.Limits.configured();run=policy.run()
    obj={'choices':[{'message':{'content':'{}'},'finish_reason':'stop'}],
         'usage':{'prompt_tokens':4000,'completion_tokens':10}}
    client=httpx.AsyncClient
    transport=httpx.MockTransport(lambda req:httpx.Response(200,stream=httpx.ByteStream(json.dumps(obj).encode())))
    monkeypatch.setattr(model.httpx,'AsyncClient',lambda **kw:client(transport=transport,**kw))
    async def send():
        for _ in range(12):await model.complete('planner','test',{'padding':'x'*10000},Plan,run)
    asyncio.run(send());s=product.status(policy,run.id)
    assert s['today_utc']['sends']==113 and s['turn']==dict(sends=12,input_tokens=48000,output_tokens=120,unsettled=0)


def test_interrupted_worker_closes_only_its_own_active_bounds(local):
    failed,other=local.run(),local.run()
    meter=failed.product_meter
    meter.reserve(25,60);meter.settle(22,43)
    meter.reserve(100,80);other.product_meter.reserve(2,3)
    product.interrupted(failed.id);product.interrupted(failed.id)
    with product.transaction() as c:
        assert c.execute('SELECT input,output,state FROM sends ORDER BY id').fetchall()==[
            (22,43,'settled'),(100,80,'model_transport_failure'),(2,3,'reserved')]
    status=product.status(local,failed.id)
    assert status['turn']=={'sends':2,'input_tokens':122,'output_tokens':123,'unsettled':1}
    assert status['model_bounds_today']=={'reserved':1,'closed_unknown':1}
    with pytest.raises(Stop):meter.settle(1,1)
    meter.failed('invalid_model_output')
    with product.transaction() as c:
        assert c.execute('SELECT state FROM sends WHERE id=?',(meter.pending,)).fetchone()==('model_transport_failure',)


def test_local_operator_file_selects_standalone_without_synthesizing_host_filters(local,monkeypatch):
    monkeypatch.setattr(os,'environ',{'HOME':os.environ['HOME'],'DEEPSEEK_API_KEY':'fixture','BASEBALL_CONFIRM_FAKE_IP':'0'})
    base=dict(os.environ)
    product.configure_sources();assert web.search.index()=='mwmbl' and not deepseek_web.enabled()
    path=product.directory()/'deepseek-tools.json';paths={'news.example':'/announcements/'}
    path.write_text(json.dumps({'standalone_tools':True,'fetch_paths':paths}));path.chmod(0o600)
    for override in [{'BASEBALL_PRODUCT_PROFILE':'cloud'},{'BASEBALL_WEB_ENABLED':'0'},
                     {'BASEBALL_SEARCH_INDEX':'mwmbl'},{'BASEBALL_DEEPSEEK_TOOLS':'0'},
                     {'BASEBALL_DEEPSEEK_CONTENT_HOSTS':'["other.example"]'},{'BASEBALL_DEEPSEEK_FETCH_PATHS':'{}'}]:
        monkeypatch.setattr(os,'environ',base|override);product.configure_sources()
        assert not deepseek_web.enabled() and not deepseek_web.content_hosts()
    monkeypatch.setattr(os,'environ',base.copy());product.configure_sources(archive_only=True)
    assert not deepseek_web.enabled()
    product.configure_sources();assert deepseek_web.enabled() and web.search.index()=='deepseek'
    assert not deepseek_web.content_hosts() and deepseek_web.fetch_paths()==paths
    assert 'BASEBALL_WEB_PUBLISHERS' not in os.environ and 'BASEBALL_DEEPSEEK_CONTENT_HOSTS' not in os.environ
    r=local.run()
    assert deepseek_web.allowed(r,'https://new.example/recap') and deepseek_web.allowed(r,'https://news.example/announcements/deal')
    assert not deepseek_web.allowed(r,'https://news.example/other/deal')
    assert not deepseek_web.content_request(r,'ball site:news.example',(),True)
    assert deepseek_web.content_request(r,'ball',(),True) and 'native_search' not in web.channels(r)
    assert not product.status(local)['research_tools']


@pytest.mark.parametrize('content,mode',[
    ('{"standalone_tools":true,"fetch_paths":{}}',0o644),('{}',0o600),
    ('{"standalone_tools":1,"fetch_paths":{}}',0o600),('{"standalone_tools":true,"fetch_paths":{"x.example":"/../"}}',0o600),
    ('{"standalone_tools":false,"standalone_tools":true,"fetch_paths":{}}',0o600),
    ('{"standalone_tools":true,"fetch_paths":{},"key":"no"}',0o600)])
def test_invalid_authorization_file_cannot_enable_search(local,monkeypatch,content,mode):
    path=product.directory()/'deepseek-tools.json';path.write_text(content);path.chmod(mode)
    with pytest.raises(Stop,match='private'):product.local_research()
    assert not deepseek_web.enabled()


def test_cloud_demo_limits_are_server_owned(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROFILE','cloud');monkeypatch.setenv('BASEBALL_PRODUCT_CONCURRENCY','2')
    limits=product.Limits.configured()
    assert limits.starts_per_hour==12 and limits.concurrency==2 and limits.daily_input_tokens==360000
    monkeypatch.setenv('BASEBALL_PRODUCT_DAILY_OUTPUT_TOKENS','0')
    with pytest.raises(Stop):product.Limits.configured()


def test_server_config_and_source_opt_in(local,monkeypatch):
    monkeypatch.delenv('BASEBALL_LOCAL_TOKEN',raising=False)
    product.credentials();assert 'BASEBALL_LOCAL_TOKEN' not in os.environ
    monkeypatch.delenv('DEEPSEEK_API_KEY')
    with pytest.raises(Stop,match='missing'): product.credentials()
    product.credentials(archive_only=True);assert not (product.directory()/'access-token').exists()
    f=product.directory()/'deepseek.key';f.write_text('operator-fixture\n');f.chmod(0o600)
    product.credentials();assert os.environ['DEEPSEEK_API_KEY']=='operator-fixture'
    monkeypatch.setenv('BASEBALL_PRODUCT_REPLAN_ROUNDS','abc')
    with pytest.raises(Stop,match='BASEBALL_PRODUCT_REPLAN_ROUNDS'): product.Limits.configured()
    monkeypatch.delenv('BASEBALL_WEB_ENABLED',raising=False);monkeypatch.setenv('BASEBALL_WIKI_CONTACT','foo@example.com')
    assert not web.available(local.run())
