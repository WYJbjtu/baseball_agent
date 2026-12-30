"""Provider-specific backpressure; temporary product/host directories and fake HTTP only."""
import asyncio
from email.utils import formatdate
import json

import httpx
import pytest

from ballagent import access, deepseek_web, model, product, source_http, tool_policy, web
from ballagent.domain import TableReview
from ballagent.runtime import Stop
from test_native_deepseek import HOST, URL, reply, tools, wire
from test_research_desk import desk

DS = source_http.DEEPSEEK


@pytest.fixture
def clock(monkeypatch):
    seconds = [1_800_000_000]
    for m in (access, model, product):
        monkeypatch.setattr(m, 'time', lambda: seconds[0])
    return seconds


@pytest.mark.parametrize('reason', ['budget','finish'])
def test_predispatch_stop_never_marks_an_unrelated_tool_lease(tools,monkeypatch,clock,reason):
    from threading import Event
    from ballagent import interactive

    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('OPENAI_API_KEY','synthetic')
    path = product.directory()/'interactive.json'
    def allow(cents):
        path.write_text(json.dumps(dict(research=True,deepseek_cents=cents,openai_cents=200)))
        path.chmod(0o600)
    allow(0 if reason=='budget' else 10)
    interactive.prepare(tools,'Expert')
    calls=[]
    def server(req):
        calls.append(req.url.path)
        return reply({'results':[]})
    wire(monkeypatch,server)
    with monkeypatch.context() as m:
        if reason=='finish':
            tools.finish_signal=Event()
            m.setattr(product,'guard_storage',tools.finish_signal.set)  # interruption inside the transaction
        with pytest.raises(deepseek_web.ToolFailure if reason=='budget' else model.FinalizationReserve):
            asyncio.run(deepseek_web.search('first',tools,()))
    assert not calls and not access.receipt(DS).get('held')
    assert not product.status(tools.limits,tools.id)['research_tools']
    assert any(e['event']=='tool_budget_stop' for e in tools.events)==(reason=='budget')
    allow(30)  # Cover Light's larger thinking budgets and finalization reserve.
    sibling = tools.limits.run()
    interactive.prepare(sibling,'Light')
    assert not asyncio.run(deepseek_web.search('independent',sibling,()))
    assert calls==['/v1/tools/search']


def test_killed_standalone_attempt_expires_without_replay_or_refund(tools, monkeypatch, clock):
    calls = []
    def serve(req):
        calls.append(req.url.path)
        if len(calls)==1:raise asyncio.CancelledError
        return reply({'results':[]})
    wire(monkeypatch,serve)
    with pytest.raises(asyncio.CancelledError):asyncio.run(deepseek_web.search('first',tools,()))
    product.interrupted(tools.id)
    assert access.receipt(DS)['held'] and not access.receipt(DS,'fetch')['held']
    clock[0]+=61
    assert web.available(product.Limits().run())==['web'] and len(calls)==1
    assert not asyncio.run(deepseek_web.search('new question',product.Limits().run(),()))
    row,=product.status(tools.limits,tools.id)['research_tools']
    assert row['estimated_micro_usd'] is row['status'] is None
    assert row['state']=='unknown' and row['disposition']=='interrupted' and row['utc']
    assert len(calls)==2


def test_disconnect_after_headers_keeps_status_and_unknown_cost(tools,monkeypatch,clock):
    class LostBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{'
            raise asyncio.CancelledError
    wire(monkeypatch,lambda req:httpx.Response(200,headers={'content-type':'application/json'},stream=LostBody()))
    with pytest.raises(asyncio.CancelledError):asyncio.run(deepseek_web.search('baseball',tools,()))
    product.interrupted(tools.id)
    row,=product.status(tools.limits,tools.id)['research_tools']
    assert row['status']==200 and row['state']=='unknown' and row['estimated_micro_usd'] is None
    assert row['disposition']=='interrupted' and access.receipt(DS)['held']
    clock[0]+=61
    assert not access.receipt(DS)['held']


def test_no_automatic_legacy_clearance(tools,clock):
    root=access.directory();root.mkdir(mode=0o700,exist_ok=True)
    path=root/DS;path.write_text('{"held":"incomplete attempt"}');path.chmod(0o600)
    clock[0]+=86400
    assert 'legacy' in web.host_limitation(DS,tools) and access.receipt(DS,'fetch')['held']
    with pytest.raises(Stop,match='held'):asyncio.run(deepseek_web.search('baseball',tools,()))
    assert not product.status(tools.limits,tools.id)['research_tools']


@pytest.mark.parametrize('status,kind',[(401,'authentication'),(402,'balance'),(403,'restriction')])
def test_account_restrictions_are_not_rate_timers(tools,monkeypatch,clock,status,kind):
    wire(monkeypatch,lambda req:reply({'error':{'code':'provider_error','message':'SECRET DETAIL'}},status))
    with pytest.raises(Stop):asyncio.run(deepseek_web.search('baseball',tools,()))
    clock[0]+=86400
    state=access.receipt(DS)
    assert state['held'] and state['kind']==kind and state['code']=='provider_error'
    assert access.receipt(DS,'fetch').get('held')==(status in (401,402))
    ledger=product.status(tools.limits,tools.id)
    assert ledger['provider_pause']==(status in (401,402))
    assert 'SECRET DETAIL' not in str((state,tools.events,ledger))
    row,=ledger['research_tools']
    assert row['provider_code']=='provider_error' and row['estimated_micro_usd']==0


@pytest.mark.parametrize('status,kind,seconds',[(429,'rate_limit',60),(408,'transient',30),(503,'transient',30),(504,'transient',30)])
def test_temporary_response_blocks_only_future_same_operation_until_due(tools,monkeypatch,clock,status,kind,seconds):
    calls=[]
    def server(req):
        calls.append(req.url.path)
        return reply({'error':{'code':'busy'}},status)
    wire(monkeypatch,server)
    _,reason=asyncio.run(web.search_collection('baseball',tools,'web'))
    assert reason and access.receipt(DS)['kind']==kind
    assert not access.receipt(DS,'fetch')['held'] and not product.status(tools.limits)['provider_pause']
    assert not any(e.get('refused') for e in tools.events)
    clock[0]+=seconds-1
    assert not web.available(product.Limits().run())
    clock[0]+=2
    assert web.available(product.Limits().run())==['web'] and not web.available(tools)
    assert len(calls)==1


@pytest.mark.parametrize('pause',['150',formatdate(1_800_000_150,usegmt=True),'unknown'])
def test_retry_after_is_a_floor_and_malformed_pause_requires_review(tools,monkeypatch,clock,pause):
    def server(req):
        r=reply({},429);r.headers['retry-after']=pause;return r
    wire(monkeypatch,server)
    asyncio.run(web.search_collection('baseball',tools,'web'))
    clock[0]+=149
    assert access.receipt(DS)['held']
    clock[0]+=2
    assert access.receipt(DS)['held']==(pause=='unknown')


def test_invalid_input_requires_a_change_not_disabling_search(tools,monkeypatch,clock):
    calls=[]
    def server(req):
        calls.append(req.url.path)
        if len(calls)==1:return reply({'error':{'code':'invalid_request_error'}},400)
        return reply({'results':[]})
    wire(monkeypatch,server)
    for _ in range(2):
        with pytest.raises(deepseek_web.QueryError):asyncio.run(deepseek_web.search('baseball',tools,()))
    assert web.available(tools)==['web'] and len(calls)==1
    clock[0]+=2
    assert not asyncio.run(deepseek_web.search('baseball trade',tools,()))
    rows=product.status(tools.limits,tools.id)['research_tools']
    assert [r['state'] for r in rows]==['empty','failed'] and all(r['estimated_micro_usd']==0 for r in rows)
    assert not access.receipt(DS)['held']


@pytest.mark.parametrize('status',[403,404])
def test_one_denied_fetch_cannot_close_the_publisher_or_search(tools,monkeypatch,clock,status):
    calls=[];other=URL+'-different'
    def server(req):
        clock[0]+=2;calls.append(req.url.path)
        if req.url.path=='/robots.txt':
            return httpx.Response(200,headers={'content-type':'text/plain'},stream=httpx.ByteStream(b'User-agent: *\nAllow: /'))
        if req.url.path.endswith('search'):return reply({'results':[dict(title='Report',url=u,content='') for u in (URL,other)]})
        if json.loads(req.content)['url']==URL:return reply({'error':{'code':'page_unavailable'}},status)
        return reply({'title':'Second','content':'A separate announcement.'})
    wire(monkeypatch,server)
    # The actual allocator also enforces delay between robots and Fetch.
    async def wait(delay):clock[0]+=delay
    monkeypatch.setattr(access.asyncio,'sleep',wait)
    asyncio.run(web.discovery('baseball',tools,'web'))
    assert asyncio.run(web.read_document(0,tools,'event',[]))[1]
    assert not tools.web_closed and not access.receipt(DS,'fetch')['held']
    assert not any(e.get('refused') for e in tools.events)
    assert web.available(tools)==['web'] and not deepseek_web.allowed(product.Limits().run(),URL)
    assert not asyncio.run(web.read_document(1,tools,'event',[]))[1]
    assert calls.count('/v1/tools/fetch')==2 and calls.count('/robots.txt')==2
    assert access.receipt(HOST)=={'held':False,'last_http_status':200}
    assert not deepseek_web.allowed(product.Limits().run(),URL)  # successful sibling didn't lift it
    last,bad,_=product.status(tools.limits,tools.id)['research_tools']
    assert last['state']=='result' and bad['scope']=='document' and bad['status']==status


def test_model_cooldown_is_not_a_permanent_provider_restriction(tools,monkeypatch,clock):
    wire(monkeypatch,lambda req:httpx.Response(429,headers={'Retry-After':'15'}))
    with pytest.raises(Stop,match='paused'):asyncio.run(model.complete('judge','test',{},TableReview,tools))
    assert product.status(tools.limits)['provider_pause'] and not access.receipt(DS).get('held')
    clock[0]+=16
    assert not product.status(tools.limits)['provider_pause']
    assert product.status(tools.limits,tools.id)['turn']['unsettled']==1


def test_explicit_account_error_in_ok_envelope_preserves_hold_and_unknown_bill(tools,monkeypatch,clock):
    wire(monkeypatch,lambda req:reply({'error':{'code':'insufficient_balance'}}))
    with pytest.raises(Stop,match='account availability'):asyncio.run(deepseek_web.search('baseball',tools,()))
    clock[0]+=86400
    assert access.receipt(DS,'fetch')['held'] and product.status(tools.limits)['provider_pause']
    row,=product.status(tools.limits,tools.id)['research_tools']
    assert row['status']==200 and row['scope']=='account' and row['estimated_micro_usd'] is None


def test_damaged_account_stop_is_not_an_expired_lease(tools,clock):
    root=access.directory();root.mkdir(mode=0o700,exist_ok=True)
    path=root/DS;path.write_text('{"tools":{"fetch":{"kind":"balance","scope":"account"}}}');path.chmod(0o600)
    assert access.receipt(DS)['held']
    with pytest.raises(Stop,match='invalid shared source allocation'):asyncio.run(deepseek_web.search('baseball',tools,()))
    assert not product.status(tools.limits,tools.id)['research_tools']


def test_error_metadata_only_has_bounded_code():
    assert tool_policy.error_code(b'{"error":{"message":"secret","code":"expired_key"}}')=='expired_key'
    assert not tool_policy.error_code(b'{"error":{"code":"https://bad.example/user"}}')
    assert not tool_policy.error_code(b'{"error":{"code":"ok","code":"other"}}')
