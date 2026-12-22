import asyncio
from types import SimpleNamespace
import json
import httpx
import pytest
from ballagent import access,model,source_http,web
from ballagent.domain import Plan
from ballagent.runtime import Run,Stop
from tools import cognitive_campaign as campaign


def test_hold_independent_of_capture_path(tmp_path):
    with pytest.raises(SystemExit,match='held before traffic'):campaign.launch(tmp_path/'missing',tmp_path/'other',False,1)
    assert list(tmp_path.iterdir())==[] and 'crossref' not in web.available(Run())
    r=Run()
    with pytest.raises(Stop,match='external access hold'):
        asyncio.run(source_http.get('api.crossref.org','/works',{},'discovery',r,('application/json',)))
    assert not r.events and r.web_left==8


def test_shared_window_across_workers_and_persistent_restriction(monkeypatch):
    clock=[0.];monkeypatch.setattr(access,'time',lambda:clock[0]);host='approved.example'
    async def check():
        async with access.allocation(host,Run()) as record:
            with pytest.raises(Stop,match='busy'):
                async with access.allocation(host,Run()):pytest.fail('concurrent allocation')
            record(200,{'x-rate-limit-limit':'1','x-rate-limit-interval':'30s'})
        with pytest.raises(Stop,match='window unavailable'):
            async with access.allocation(host,Run()):pytest.fail('burst')
        clock[0]=31
        async with access.allocation(host,Run()) as record:record(429,{'retry-after':'120'})
        clock[0]=999999
        with pytest.raises(Stop,match='held'):
            async with access.allocation(host,Run()):pytest.fail('timed release')
    asyncio.run(check())


@pytest.mark.parametrize('role,quota',[('orchestrator',4),('planner',3),('analytics',2),('web_research',4),('judge',4),('composer',1)])
def test_actual_serializer_role_limits(monkeypatch,role,quota):
    sent=[];monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    def reply(req):
        sent.append(req);return httpx.Response(200,stream=httpx.ByteStream(json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{}'}}],'usage':{'prompt_tokens':1,'completion_tokens':1}}).encode()))
    client=httpx.AsyncClient;monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    r=Run()
    async def check():
        for _ in range(quota):await model.complete(role,'Fixture',{},Plan,r)
        state=(r.sends_left,r.tokens_left)
        with pytest.raises(Stop,match='role_budget'):await model.complete(role,'Fixture',{},Plan,r)
        assert len(sent)==quota and (r.sends_left,r.tokens_left)==state
    asyncio.run(check())
