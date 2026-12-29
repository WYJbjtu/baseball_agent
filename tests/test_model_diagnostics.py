"""Exercise the wire boundary, local turn ledger and browser projection together, offline."""
import asyncio
import json

import httpx
import pytest

from ballagent import api, model, product, telemetry
from ballagent.domain import Plan
from ballagent.product_composer import Article
from ballagent.runtime import Stop
from test_openai import mock
from test_research_desk import desk
from test_workbench_lineage import sql, workbench


def failed_send(monkeypatch, reply, *, stream=False, run=None):
    monkeypatch.setenv('DEEPSEEK_API_KEY','private_credential')
    run=run or product.Limits().run()
    role='composer' if stream else 'orchestrator'
    if stream:run.live=lambda _:pytest.fail('error was previewed')
    calls=[]
    def handle(req):
        calls.append(req.url)
        return reply()
    mock(monkeypatch,handle)
    with pytest.raises(Stop) as stop:
        asyncio.run(model.complete(role,'private_instructions',{'question':'private_question'},
                                   Article if stream else Plan,run))
    assert len(calls)==1 and run.restricted
    product.record_turn(run)
    with product.transaction() as db:
        metrics=json.loads(db.execute('SELECT metrics FROM turn_metrics WHERE request=?',(run.id,)).fetchone()[0])
    activity=api.activity(run)
    assert 'private_' not in json.dumps([run.events,metrics,activity,str(stop.value)])
    assert 'model_sends' not in activity['metrics']
    diagnostic,=[e for e in activity['trace'] if e['event']=='model_failure']
    send,=metrics['model_sends']
    assert diagnostic['provider']==send['provider']=='deepseek'
    assert diagnostic['role']==send['role']==role
    assert diagnostic['model']==send['model']=='deepseek-flash'
    assert diagnostic['kind']==send['failure_kind']
    for key in ('http_status','provider_code','provider_type'):
        assert diagnostic.get(key)==send.get(key)
    assert send['estimated_nano_usd'] is None
    state=product.status(run.limits,run.id)
    assert state['turn']['unsettled']==state['turn']['sends']==1
    return diagnostic,state


@pytest.mark.parametrize('status,code,state',[
    (400,'context_length_exceeded','model_http_error'),
    (401,'invalid_api_key','provider_access_restriction'),
    (402,'insufficient_balance','provider_access_restriction'),
    (429,'rate_limit_exceeded','model_cooldown'),
    (503,'server_error','model_http_error'),
])
def test_http_status_and_code_are_independent_of_accounting(monkeypatch,status,code,state):
    def reply():
        body=dict(error=dict(code=code,type='api_error',message='private_question private_credential',
                             param='private_evidence'),extra='private_field')
        return httpx.Response(status,headers={'x-note':'private_header'},stream=httpx.ByteStream(json.dumps(body).encode()))
    diagnostic,usage=failed_send(monkeypatch,reply)
    assert diagnostic['kind']=='http' and diagnostic['http_status']==status
    assert diagnostic['provider_code']==code and diagnostic['provider_type']=='api_error'
    assert usage['last_send']['state']==state
    assert usage['provider_pause']==(status in (401,402,429))


@pytest.mark.parametrize('body',[
    b'<html>private_html</html>', b'{"error":"private_text"}', b'{"error":{"code":1234567}}',
    b'{"error":{"code":"private_credential","type":"private_evidence"}}',
    b'{"error":{"code":"private_value","code":"server_error"}}',
    b'{"error":{"code":"server_error"}}'+b' '*32768, b'['*1200,
])
def test_untrusted_codes_and_unusable_bodies_leave_status_intact(monkeypatch,body):
    diagnostic,_=failed_send(monkeypatch,lambda:httpx.Response(502,stream=httpx.ByteStream(body)))
    assert diagnostic['http_status']==502
    assert 'provider_code' not in diagnostic and 'provider_type' not in diagnostic


def test_error_body_read_cannot_erase_a_status_or_pause(monkeypatch):
    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"error":'
            raise httpx.ReadTimeout('private_url')
    diagnostic,usage=failed_send(monkeypatch,lambda:httpx.Response(429,stream=Broken()))
    assert diagnostic['kind']=='http' and diagnostic['http_status']==429
    assert usage['provider_pause'] and usage['last_send']['state']=='model_cooldown'


@pytest.mark.parametrize('status,kind,state',[
    (200,'timeout','model_transport_failure'),
    (429,'http','model_cooldown'),
    (503,'http','model_http_error'),
])
def test_deadline_after_headers_reports_one_failure(monkeypatch,status,kind,state):
    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{'
            await asyncio.sleep(10)
    run=product.Limits(model_seconds=.1).run()
    diagnostic,usage=failed_send(monkeypatch,lambda:httpx.Response(status,stream=Slow()),run=run)
    assert diagnostic['kind']==kind and diagnostic['http_status']==status
    assert usage['last_send']['state']==state


def test_accounting_classification_is_separate_from_provider_code(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL','gpt-6.2-sol')
    monkeypatch.setenv('OPENAI_API_KEY','private_credential')
    run=product.Limits().run()
    error=dict(code='invalid_request_error',message='JSON input private_question')
    mock(monkeypatch,lambda req:httpx.Response(400,json={'error':error}))
    with pytest.raises(Stop):
        asyncio.run(model.complete('planner','Plan.',{},Plan,run))
    send,=telemetry.summary(run)['model_sends']
    assert send['failure']=='api_json_input_error' and send['provider_code']=='invalid_request_error'
    item,=[e for e in api.activity(run)['trace'] if e['event']=='model_failure']
    assert item['provider']=='openai' and item['http_status']==400
    assert 'private_' not in str(run.events) and 'api_json_input_error' not in str(item)


@pytest.mark.parametrize('stream',[True,False])
def test_provider_error_inside_success_response(monkeypatch,stream):
    def reply():
        body=b'{"error":{"code":"private_value","type":"invalid_request_error","message":"private_text"}}'
        if stream:
            return httpx.Response(200,headers={'content-type':'text/event-stream'},
                                  stream=httpx.ByteStream(b'data: '+body+b'\n\n'))
        return httpx.Response(200,stream=httpx.ByteStream(body))
    diagnostic,usage=failed_send(monkeypatch,reply,stream=stream)
    assert diagnostic['kind']=='provider' and diagnostic['http_status']==200
    assert diagnostic['provider_type']=='invalid_request_error' and 'provider_code' not in diagnostic
    assert not usage['provider_pause']


@pytest.mark.parametrize('exception,kind',[
    (httpx.ConnectError,'connection'),(httpx.ConnectTimeout,'timeout'),(httpx.ReadTimeout,'timeout'),
    (TimeoutError,'timeout'),(httpx.RemoteProtocolError,'transport'),
])
def test_transport_failure_has_no_invented_http_status(monkeypatch,exception,kind):
    def reply():raise exception('private_url private_credential')
    diagnostic,usage=failed_send(monkeypatch,reply)
    assert diagnostic['kind']==kind and 'http_status' not in diagnostic and 'provider_code' not in diagnostic
    assert usage['last_send']['state']=='model_transport_failure'


def test_access_and_capacity_are_independent_of_later_failure(desk,monkeypatch):
    from ballagent import lab, sql_tools
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    work=workbench(desk)
    detail=sql(work,'SELECT release_speed AS speed_key, COUNT(*) AS n FROM pitches GROUP BY 1')
    one=sql(work,'SELECT game_pk, AVG(release_speed) AS mean_speed FROM pitches GROUP BY 1')
    run=work.run
    assert detail['rows'] and one['rows'] and not any(t['local_only'] for t in run.tables.values())
    with pytest.raises(sql_tools.ResultBoundary,match='LIMIT and OFFSET'):
        sql(work,'SELECT a.release_speed FROM pitches a CROSS JOIN pitches b CROSS JOIN pitches c '
                 'CROSS JOIN pitches d CROSS JOIN pitches e')
    assert list(run.tables)==['t0','t1']
    # A separately restricted parent must remain opaque under further computations.
    lab.register(dict(run.tables['t0'],local_only=True),work,{})
    child=sql(work,'SELECT COUNT(*) AS n FROM t2','artifacts')
    assert 'rows' not in child and 'aggregate' not in child['access']
    expected={'t2':'restricted source or input','t3':'restricted source or input'}
    assert telemetry.summary(run)['artifacts']['local_only']==expected
    failed_send(monkeypatch,lambda:httpx.Response(500),run=run)
    activity=api.activity(run)
    assert {e['ref']:e['reason'] for e in activity['trace'] if e.get('access')=='local only'}==expected
    boundary,=[e for e in activity['trace'] if e['event']=='result_unregistered']
    assert boundary['stage']=='capacity' and boundary['remedy']=='size'
    assert activity['metrics']['artifacts']['local_only']==expected
    assert all(s not in str(activity) for s in ('release_speed','game_pk','90.0','SELECT'))


def test_projection_and_visual_limits_do_not_flag_registered_detail(desk):
    work=workbench(desk)
    sql(work,'SELECT release_speed FROM pitches LIMIT 1')
    run=work.run
    run.event('inspection_omitted',role='judge',reason='context_capacity',pages=[{'ref':'t0'}])
    run.event('visual_skipped',reason='players t0: metric column not found')
    view=api.activity(run)
    assert [e['stage'] for e in view['trace'] if 'stage' in e]==['context capacity','presentation']
    assert not view['analytical_results'][0]['local_only']
    assert view['visuals']['rejected']==['players t0: metric column not found']
    assert 'metric column not found' not in str(view['trace'])
