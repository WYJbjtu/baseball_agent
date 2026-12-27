"""Synthetic responses through the shared foreground client and real temporary ledger."""
import asyncio
import json
import os
import threading

import httpx
import pytest

from ballagent import model, product, providers, responses, role_settings, telemetry
from ballagent.domain import Strict
from ballagent.product_composer import Article
from ballagent.runtime import Stop

SOL = 'gpt-6.2-sol'


class Choice(Strict):
    count: int
    eligible: bool = False


@pytest.fixture
def profile(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL',SOL)
    monkeypatch.setenv('OPENAI_API_KEY','example-secret')
    for flag in ('PG_ENABLED','DEEPSEEK_NATIVE_SEARCH','DEEPSEEK_TOOLS','FOUNDATION_NAMES','WIKI_ENABLED'):
        monkeypatch.setenv('BASEBALL_'+flag,'0')
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX','none')
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','')
    product.credentials()
    return product.Limits().run()


def mock(monkeypatch, reply):
    client = httpx.AsyncClient
    def make(**options):
        assert not options['trust_env'] and not options['follow_redirects']
        return client(transport=httpx.MockTransport(reply),**options)
    monkeypatch.setattr(httpx,'AsyncClient',make)


def packet():
    return dict(model=SOL+'-2026-10-10',status='completed',
        output=[dict(type='reasoning'),dict(type='message',role='assistant',
                content=[dict(type='output_text',text='{"count":4,"eligible":null}')])],
        usage=dict(input_tokens=100,output_tokens=30,total_tokens=130,
                   input_tokens_details=dict(cached_tokens=10,cache_write_tokens=20),
                   output_tokens_details=dict(reasoning_tokens=7)))


def decide(run):
    return model.complete('planner','Count.',{'question':'Four?'},Choice,run)


@pytest.mark.parametrize('mode', ['success','length','refusal','invalid','incomplete','timeout',
                                 'auth','rate','malformed','incorrect_model','unknown_cache','cancel'])
def test_accounting(monkeypatch,profile,mode):
    calls=[]
    def reply(req):
        calls.append(req)
        assert str(req.url)==responses.URL
        body=json.loads(req.content)
        assert 'example-secret' not in str(body)
        assert body['store'] is False and 'tools' not in body and 'background' not in body
        assert body['text']['format']['strict'] and body['reasoning']==dict(effort='low')
        obj=packet()
        if mode=='length':
            obj.update(output=[],status='incomplete',incomplete_details=dict(reason='max_output_tokens'))
            obj['usage']['output_tokens_details']['reasoning_tokens']=30
        if mode=='incomplete':obj.update(status='incomplete',incomplete_details=dict(reason='content_filter'))
        if mode=='refusal':obj['output'][1]['content']=[dict(type='refusal',refusal='declined')]
        if mode=='invalid':obj['output'][1]['content'][0]['text']='{"count":"x"}'
        if mode=='incorrect_model':obj['model']='gpt-6-luna'
        if mode=='unknown_cache':obj['usage'].pop('input_tokens_details')
        if mode=='malformed':obj.pop('usage')
        if mode=='timeout':raise httpx.ReadTimeout('example-secret')
        if mode=='cancel':raise asyncio.CancelledError()
        if mode in ('auth','rate'):
            return httpx.Response(401 if mode=='auth' else 429,stream=httpx.ByteStream(b'example-secret'))
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(obj).encode()))
    mock(monkeypatch,reply)
    if mode in ('success','unknown_cache'):
        assert asyncio.run(decide(profile))==Choice(count=4)
    else:
        expected={'length':model.GenerationExhausted,'invalid':model.ResponseSchemaError,
                  'cancel':asyncio.CancelledError}.get(mode,Stop)
        with pytest.raises(expected) as error:asyncio.run(decide(profile))
        if mode in ('refusal','incomplete'):
            assert str(error.value)=='model_'+mode and not isinstance(error.value,model.ResponseSchemaError)
        assert 'example-secret' not in str(error.value)
    assert len(calls)==1 and 'example-secret' not in str(profile.events)
    send,=telemetry.summary(profile)['model_sends']
    assert send['provider']=='openai' and send['effort']=='low'
    state=product.status(profile.limits)
    assert not state['provider_pause']
    assert state['openai_paused']==(mode in ('rate','auth'))
    totals=state['campaign']['openai']
    if mode in ('success','refusal','incomplete','length','invalid'):
        assert not totals['held_nano']
        assert send['response_model']==packet()['model']
        assert totals['estimated_nano']==send['estimated_nano_usd']==491000
    else:
        assert totals['held_nano']>0 and totals['estimated_nano'] is None
        assert send['estimated_nano_usd'] is None


def test_stream(profile,monkeypatch):
    def stream(req):
        assert json.loads(req.content)['stream']
        obj=packet()
        obj['output'][1]['content'][0]['text']='Hello'
        data=b'event: response.output_text.delta\ndata: {"type":"response.output_text.delta","delta":"Hello"}\n\n'
        data+=b'data: '+json.dumps(dict(type='response.completed',response=obj)).encode()+b'\n\n'
        return httpx.Response(200,headers={'content-type':'text/event-stream'},stream=httpx.ByteStream(data))
    mock(monkeypatch,stream)
    profile.live=lambda _:None
    assert asyncio.run(model.complete('composer','Hello',{},Article,profile)).answer=='Hello'
    assert any(e['event']=='answer_token' for e in profile.events)


def test_finish_now(profile,monkeypatch):
    profile.finish_signal=threading.Event()
    async def stall(req):
        profile.finish_signal.set()
        await asyncio.sleep(5)
    mock(monkeypatch,stall)
    with pytest.raises(model.FinalizationReserve,match='finish_now'):asyncio.run(decide(profile))
    assert product.status(profile.limits)['campaign']['openai']['held_nano']>0


def test_cap_and_credentials(monkeypatch,profile):
    monkeypatch.delenv('OPENAI_API_KEY')
    with pytest.raises(Stop,match='missing'):product.credentials()
    path=product.directory()/'openai.key'
    path.write_text('example-secret\n')
    path.chmod(0o644)
    with pytest.raises(Stop,match='unsafe'):product.credentials()
    path.chmod(0o600)
    product.credentials()
    monkeypatch.setenv('BASEBALL_OPENAI_LIMIT_CENTS','90')
    a=profile.product_meter
    b=profile.limits.run().product_meter
    a.dispatch=b.dispatch=('openai','planner',SOL)
    a.reserve(30000,2000)
    with pytest.raises(model.FinalizationReserve):b.reserve(30000,2000)
    product.interrupted(a.request)
    with pytest.raises(model.FinalizationReserve):b.reserve(30000,2000)
    monkeypatch.setenv('BASEBALL_OPENAI_LIMIT_CENTS','901')
    with pytest.raises(Stop):product.credentials()


def test_mixed_policy(profile,monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_JUDGE','deepseek-flash')
    assert role_settings.settings('judge').provider=='deepseek'
    with pytest.raises(Stop,match='DEEPSEEK'):product.credentials()
    monkeypatch.setenv('BASEBALL_PRODUCT_EFFORT_PLANNER','none')
    with pytest.raises(Stop):role_settings.settings('planner')
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_PLANNER','gpt-6-luna')
    assert role_settings.settings('planner').effort=='none'
    monkeypatch.setenv('BASEBALL_PRODUCT_PROVIDER_PLANNER','deepseek')
    with pytest.raises(Stop):role_settings.settings('planner')
    monkeypatch.delenv('BASEBALL_PRODUCT_PROCESSING')
    with pytest.raises(Stop):role_settings.settings('analytics')


def test_schema_and_image():
    from ballagent.domain import TableReview
    cfg=role_settings.RoleSettings(SOL,'native','low',2048,24000,1,{},'off',False,'openai')
    assert responses.strict_format(model.role_contract(TableReview,True)[0])==dict(type='json_object')
    body=json.loads(responses.request(cfg,'test',[dict(text='question'),dict(image_url=dict(url='data:image/png;base64,AAA'))],dict(type='text'),False))
    assert body['input'][0]['content'][1]['type']=='input_image'
    assert providers.cost('gpt-6-luna',100,0,100,0)==1000
    assert providers.cost(SOL,272001,1,0,0)==272001*4000+15000
    with pytest.raises(Stop):providers.cost(SOL,10,0,5,6)


def test_sql_process_environment(monkeypatch,profile):
    from ballagent import duck_worker
    monkeypatch.setenv('DEEPSEEK_API_KEY','dummy')
    profile.emit=lambda _:None
    class Checked(Exception):pass
    def launch(*args,env,close_fds,**kwargs):
        assert close_fds and set(env)=={'OPENBLAS_NUM_THREADS','OMP_NUM_THREADS'}
        raise Checked()
    monkeypatch.setattr(duck_worker.subprocess,'Popen',launch)
    with pytest.raises(Checked):duck_worker.run_query(profile,'artifacts')


def test_two_formats_one_request(monkeypatch,profile):
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_JUDGE','deepseek-flash')
    monkeypatch.setenv('DEEPSEEK_API_KEY','other-example')
    seen=[]
    def reply(req):
        seen.append(str(req.url))
        if str(req.url)==responses.URL:
            assert req.headers['Authorization']=='Bearer example-secret'
            obj=packet()
        else:
            assert req.headers['Authorization']=='Bearer other-example'
            obj=dict(choices=[dict(finish_reason='stop',message=dict(content='{"count":4}'))],
                     usage=dict(prompt_tokens=100,completion_tokens=12,prompt_cache_hit_tokens=0))
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(obj).encode()))
    mock(monkeypatch,reply)
    value=asyncio.run(decide(profile))
    assert asyncio.run(model.complete('judge','Check.',value.model_dump(),Choice,profile))==value
    assert seen==[responses.URL,model.URL]
    status=product.status(profile.limits)
    assert all(p['sends']==1 and p['estimated_nano'] for p in status['campaign'].values())


def test_map_contract_has_explicit_json_instruction():
    from ballagent.domain import Strategy
    fmt=responses.strict_format(model.role_contract(Strategy,True)[0])
    cfg=role_settings.RoleSettings(SOL,'native','low',2048,24000,1,{},'off',False,'openai')
    req=json.loads(responses.request(cfg,'Return JSON','question',fmt,False))
    assert fmt['type']=='json_object' and req['input'][0]['role']=='developer'
    assert 'JSON' in req['input'][0]['content']
    assert req['input'][-1]['content']=='question'
