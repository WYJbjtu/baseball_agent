"""Exercise the actual request serializer, streamed response path and send ledger offline."""
import asyncio
import json

import httpx
import pytest

from ballagent import model
from ballagent.domain import Plan
from ballagent.runtime import Run, Stop


@pytest.mark.parametrize('case', ['ok','redirect','budget','size','usage','bad_json','filter','refusal'])
def test_wire(monkeypatch,case):
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-placeholder')
    seen=[]
    def reply(request):
        seen.append(request)
        if case=='redirect': return httpx.Response(307, headers={'Location':'https://not-an-allowed-host.test/'})
        content=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':'{"lookups":[]}'}}],
                            'usage':{'prompt_tokens':42,'completion_tokens':9999 if case=='usage' else 6}}).encode()
        if case=='size': content=b' ' * 65000
        if case=='bad_json': content=b'{}'
        if case=='filter':content=b'{"choices":[{"finish_reason":"content_filter"}]}'
        if case=='refusal':content=b'{"choices":[{"finish_reason":"stop","message":{"refusal":"declined"}}]}'
        return httpx.Response(200,stream=httpx.ByteStream(content))
    client=httpx.AsyncClient
    monkeypatch.setattr(model.httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    run=Run(sends_left=0 if case=='budget' else 1)
    turn=model.complete('planner','json',{'question':'test'},Plan,run)
    if case=='ok': assert asyncio.run(turn)==Plan(lookups=[])
    else:
        with pytest.raises(Stop): asyncio.run(turn)
    assert any(e['event']=='model_refusal' for e in run.events)==(case in ('filter','refusal'))
    assert len(seen)==(0 if case=='budget' else 1)
    if seen:
        assert str(seen[0].url)==model.URL and seen[0].method=='POST'
        assert json.loads(seen[0].content)['max_tokens']==model.OUTPUT and run.sends_left==0
    assert 'test-placeholder' not in str(run.events)


def test_interpretation_wire_policy_accounting_and_isolation(monkeypatch,tmp_path):
    from ballagent import product, progress, role_settings, telemetry
    from ballagent.domain import Strict
    class Meaning(Strict):
        intent: str

    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-placeholder')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROFILE','local')
    role='semantic_interpreter'
    default=role_settings.settings(role)
    assert default.model=='deepseek-v4-pro' and not default.images and default.recovery=='off'
    assert default.parameters()=={'thinking':{'type':'enabled'},'reasoning_effort':'high'}
    assert progress.milestone({'event':'role','role':role})
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL','deepseek-flash')
    assert role_settings.settings(role).model=='deepseek-flash'
    for key,value in [('MODEL','deepseek-v4-pro'),('THINKING','enabled'),('EFFORT','low'),('OUTPUT','1024')]:
        monkeypatch.setenv('BASEBALL_PRODUCT_'+key+'_SEMANTIC_INTERPRETER',value)
    seen=[]
    def reply(request):
        seen.append(json.loads(request.content))
        response={'choices':[{'finish_reason':'stop','message':{'content':'{"intent":"private scope"}'}}],
                  'usage':{'prompt_tokens':42,'completion_tokens':12,'prompt_cache_hit_tokens':8}}
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(response).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(model.httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    run=product.Limits().run();run.diagnostics=True
    def interpret(r):return asyncio.run(model.complete(role,'interpret',{'question':'private question'},Meaning,r))
    assert interpret(run).intent=='private scope'
    with pytest.raises(Stop,match='unauthorized model role'):interpret(Run())
    body,=seen
    assert body['model']=='deepseek-v4-pro' and body['max_tokens']==1024 and 'tools' not in body
    assert body['thinking']=={'type':'enabled'} and body['reasoning_effort']=='low'
    assert 'private' not in str(run.events)
    assert product.status(run.limits,run.id)['turn']=={'sends':1,'input_tokens':42,'output_tokens':12,'unsettled':0}
    metrics=telemetry.summary(run);send,=metrics['model_sends']
    assert send['role']==role and send['estimated_nano_usd']>0 and send['settled']
    assert metrics['timeline']['stage_ms']['model_'+role]==send['latency_ms']
    monkeypatch.setenv('BASEBALL_PRODUCT_OUTPUT_SEMANTIC_INTERPRETER','0')
    with pytest.raises(Stop,match='OUTPUT'):role_settings.settings(role)


def test_failed_replan_cannot_send_judge_to_same_endpoint(monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-placeholder')
    from ballagent import agent, web
    client=httpx.AsyncClient; sent=[]
    def respond(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content']); sent.append(data)
        if 'phase' in data:
            return httpx.Response(200,stream=httpx.ByteStream(json.dumps({'usage':{'prompt_tokens':60,'completion_tokens':15},'choices':[{'finish_reason':'stop','message':{'content':'{"action":"plan","reason":"dependent_work"}'}}]}).encode()))
        if 'passages' in data:
            assert data['passages'][0]['text']=='Original evidence.'
            return httpx.Response(429)
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps({'usage':{'prompt_tokens':60,'completion_tokens':30},
            'choices':[{'finish_reason':'stop','message':{'content':'{"source":"crossref","search":"grounds","revisit":true}'}}]}).encode()))
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(respond),**kw))
    async def original(*args,**kw):return args[1].retain([web.Passage('Ledger','https://books.example/ledger',0,'Original evidence.')]),None
    monkeypatch.setattr(web,'research',original); monkeypatch.setattr(web,'available',lambda run:['crossref'])
    run=Run(); final=asyncio.run(agent.ask('Who paid?',root=None,run=run))
    assert len(sent)==3 and run.events[-1]['reason']=='model_http_error' and 'Original evidence' not in final
    assert [e['role'] for e in run.events if e['event']=='model_send']==['orchestrator','planner','judge']
