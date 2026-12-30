"""No network, live credentials, archived responses or operator budget."""
import asyncio
import json

import httpx
import pytest

from ballagent import api, delivery, interactive, model, product, role_settings, responses
from ballagent.domain import Strict
from ballagent.runtime import Stop


class Pick(Strict):
    count: int


def configure(monkeypatch, deepseek=200, openai=300):
    monkeypatch.setenv('DEEPSEEK_API_KEY','fake-desk-credential')
    monkeypatch.setenv('OPENAI_API_KEY','fake-desk-credential')
    answers=iter(['yes',str(deepseek),str(openai)])
    monkeypatch.setattr('builtins.input',lambda _:next(answers))
    interactive.setup()
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    interactive.configure()


@pytest.mark.parametrize('profile',role_settings.PROFILES)
@pytest.mark.parametrize('effort',role_settings.EFFORTS)
def test_role_wires(monkeypatch,profile,effort):
    configure(monkeypatch)
    run=product.Limits().run()
    selection=interactive.prepare(run,profile,effort)
    assert selection['processing']=='research'
    wires=[]
    def reply(request):
        body=json.loads(request.content)
        assert 'fake-desk-credential' not in str(body)
        wires.append(body)
        if str(request.url)==responses.URL:
            packet=dict(model='gpt-6.2-sol',status='completed',
                output=[dict(type='message',role='assistant',content=[dict(type='output_text',text='{"count":2}')])],
                usage=dict(input_tokens=40,output_tokens=8,total_tokens=48,
                           input_tokens_details={'cached_tokens':0,'cache_write_tokens':0},
                           output_tokens_details={'reasoning_tokens':3}))
        else:
            packet=dict(model=body['model'],choices=[dict(finish_reason='stop',message=dict(content='{"count":2}'))],
                        usage=dict(prompt_tokens=40,completion_tokens=8,total_tokens=48,prompt_cache_hit_tokens=0))
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(packet).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    async def exercise():
        role_settings.activate(run.product_meter.selection)
        for role in role_settings.DEFAULTS:
            data={'pick':True} if role=='judge' else {'conflicts_not_findings':['disagreement']} if role=='composer' else {}
            assert (await model.complete(role,'Decide.',data,Pick,run)).count==2
            body=wires[-1]
            strategic=role in ('analytics','judge','composer')
            if profile=='Expert':
                assert body['model']=='gpt-6.2-sol' and not body['store']
                assert body['reasoning']=={'effort':effort.lower() if strategic else 'low'}
                assert 'thinking' not in body and 'reasoning_effort' not in body
            else:
                pro=profile=='Standard' and role in ('semantic_interpreter','planner','web_research')
                assert body['model']==('deepseek-v4-pro' if pro else 'deepseek-flash')
                assert body['thinking']=={'type':'enabled'}
                assert body['reasoning_effort']=={'Low':'low','Medium':'high','High':'max'}[effort]
            assert body['model']==selection['roles'][role]['model']
        await model.complete('analytics','Repair.',{'format_errors':['bad input']},Pick,run)
        if profile=='Expert':assert wires[-1]['reasoning']['effort']=='low'
        else:
            assert wires[-1]['thinking']=={'type':'enabled'}
            assert wires[-1]['reasoning_effort']==selection['roles']['analytics']['effort']
    assert not wires
    asyncio.run(exercise())
    state=product.status(run.limits,run.id)
    assert len(wires)==8 and state['turn']['unsettled']==0
    key='openai' if profile=='Expert' else 'deepseek'
    assert state['interactive'][key]['estimated_nano']>0
    assert not state['campaign'][key]['sends']


def test_controls_and_switching(monkeypatch):
    configure(monkeypatch)
    seen=[]
    def worker(q,run,previous=None,**kw):
        seen.append((run.product_meter.selection,previous))
        run.memory={'question':q,'observations':[]}
        return 'Answer'
    monkeypatch.setattr(delivery,'deliver',worker)
    async def exercise():
        url='http://'+api.HOST
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.create_app()),base_url=url,
                headers={'X-Baseball-Desk':'1','Origin':url}) as c:
            page=await c.get('/')
            assert 'id="preferences" hidden' not in page.text and 'fake-desk-credential' not in page.text
            for arg in [dict(profile='Pro'),dict(effort='max'),dict(model='gpt-6-luna'),dict(processing='research'),
                        dict(endpoint='any'),dict(secret='value'),dict(limit=10),dict(profile=None)]:
                assert (await c.post('/api/ask',json={'question':'Test',**arg})).status_code==422
            assert not seen
            thread=None
            for profile in ('Standard','Expert','Light'):
                message={'question':profile,'thread':thread}
                if thread:message.update(profile=profile,effort='High')
                answer=(await c.post('/api/ask',json=message)).json()
                assert answer['configuration']['profile']==profile
                assert answer['usage']['minimum_nano']=={'Light':214886400,'Standard':238018560,'Expert':800000001}
                if thread:assert answer['thread']==thread
                thread=answer['thread']
            assert seen[0][0].effort=='Medium' and seen[1][0].effort=='High'
            assert seen[2][1]['question']=='Expert'
            monkeypatch.setenv('BASEBALL_PRODUCT_MODEL_PLANNER','gpt-6-luna')
            assert 'id="preferences" hidden' in (await c.get('/')).text
            assert (await c.post('/api/ask',json=message)).status_code==409
            answer=(await c.post('/api/ask',json={'question':'Test'})).json()
            assert answer['configuration']['profile'] is None
            assert answer['configuration']['roles']['planner']['model']=='gpt-6-luna'
    asyncio.run(exercise())


def test_permission_and_budget_are_independent(monkeypatch):
    with pytest.raises(Stop,match='permission'):interactive.prepare(product.Limits().run(),'Expert')
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    with pytest.raises(Stop,match='credential'):interactive.prepare(product.Limits().run(),'Expert')
    monkeypatch.setenv('OPENAI_API_KEY','synthetic')
    with pytest.raises(Stop,match='interactive limit'):interactive.prepare(product.Limits().run(),'Expert')
    configure(monkeypatch,openai=100)
    old=product.Limits().run().product_meter
    old.dispatch=('openai','composer','gpt-6.2-sol')
    old.reserve(100000,1000)
    old.failed('model_transport_failure')
    with pytest.raises(Stop,match='interactive limit'):interactive.prepare(product.Limits().run(),'Expert')
    configure(monkeypatch,openai=300)
    monkeypatch.setenv('BASEBALL_OPENAI_LIMIT_CENTS','5')
    with pytest.raises(Stop,match='cumulative'):interactive.prepare(product.Limits().run(),'Expert')
    state=product.status(product.Limits())
    assert state['interactive']['openai']['held_nano']==260_000_000
    assert state['interactive']['openai']['estimated_nano']==0
    assert state['today_utc']['sends']==1
    run=product.Limits().run()
    interactive.prepare(run)
    op=product.reserve_tool(run.id,'search','fixture')
    assert product.status(run.limits)['interactive']['deepseek']['held_nano']==750000
    product.settle_tool(op,200,'result',10,750)
    assert product.status(run.limits)['interactive']['deepseek']['estimated_nano']==750000


def test_read_only_inspection_and_unpriced_legacy_bounds(monkeypatch):
    configure(monkeypatch)
    product.Limits().run().product_meter.reserve(4000,600)
    with product.transaction() as c:
        c.execute('DROP TABLE interactive_requests')
    assert interactive.inspect_usage()['deepseek']['legacy_bound_nano']==2*(4000*660+600*1980)
    assert product.status(product.Limits())['interactive']['deepseek']['legacy_unpriced']==1
    with pytest.raises(Stop,match='missing from ledger'):
        product.reserve_tool('missing','fetch','pin',interactive_turn=True)


def test_budget_denial_does_not_consume_existing_context(monkeypatch):
    configure(monkeypatch,openai=0)
    def worker(q,run,previous=None,**kw):
        run.memory={'question':q,'observations':[]}
        if previous:assert previous['question']=='First'
        return 'Safe'
    monkeypatch.setattr(delivery,'deliver',worker)
    async def exercise():
        url='http://'+api.HOST
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.create_app()),base_url=url,
                headers={'X-Baseball-Desk':'1','Origin':url}) as c:
            thread=(await c.post('/api/ask',json={'question':'First'})).json()['thread']
            follow={'question':'Continue','thread':thread}
            denial=await c.post('/api/ask',json=dict(follow,profile='Expert'))
            assert denial.status_code==503 and 'interactive limit' in denial.json()['error']
            assert (await c.post('/api/ask',json=follow)).json()['thread']==thread
    asyncio.run(exercise())


def test_summary_failure_after_delivery(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(delivery,'deliver',lambda *args,**kwargs:'Already delivered')
    def unavailable(*args):raise Stop('product accounting unavailable')
    monkeypatch.setattr(product,'status',unavailable)
    async def exercise():
        url='http://'+api.HOST
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.create_app()),base_url=url,
                headers={'X-Baseball-Desk':'1','Origin':url}) as c:
            result=(await c.post('/api/ask',json={'question':'Test'})).json()
            assert result['answer']=='Already delivered' and result['usage']['unavailable']
    asyncio.run(exercise())


@pytest.mark.parametrize('exact',[True,False])
def test_editorial_selection_is_a_quote_not_a_new_finding(exact):
    from ballagent import answer, continuity, product_composer
    run=product.Limits().run()
    run.assessment=answer.Assessed([],[],[],[])
    run.explanation=True
    choice='Choose the second alignment against this shift.'
    text='First alternative. '+('Background. '*100)+choice+(' Discussion.'*70)
    async def edit(role,prompt,packet,schema,r):
        return schema(decision_kind='selection',decision_quote=choice if exact else 'Undelivered claim')
    packet=dict(check_decision=True,counts_to_trace=[],within_card_only=[])
    assert asyncio.run(product_composer.proofread(run,text,packet,edit))==text
    run.delivered_summary=text[:780]+' … '+text[-410:]
    run.event('composition',inline_citations=[])
    continuity.capture(run)
    saved=run.context.editorial_decision
    assert choice not in saved['delivered_excerpt']
    assert ('editorial_choice' in saved)==exact
    if exact:assert saved['editorial_choice']['quote']==choice
    assert not run.assessment.refs


def test_research_permission_does_not_raise_spending_limits(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','existing')
    monkeypatch.delenv('BASEBALL_PRODUCT_PROCESSING')
    def grant():
        answers=iter(['yes','keep','keep'])
        monkeypatch.setattr('builtins.input',lambda _:next(answers))
        before=interactive.inspect_usage()
        interactive.setup()
        interactive.configure()
        assert interactive.inspect_usage()==before
    grant()
    assert interactive.policy()==interactive.Policy(True,'legacy-uncapped',0)
    configure(monkeypatch,deepseek=0,openai=55)
    grant()
    assert interactive.policy()==interactive.Policy(True,0,55)
    with pytest.raises(ValueError):
        interactive.Policy(True,0,'legacy-uncapped')


@pytest.mark.parametrize('profile',['Standard','Expert'])
def test_planner_can_commission_independent_measurement_on_wire(monkeypatch,profile):
    from ballagent.domain import Strategy, Assignment
    configure(monkeypatch)
    run=product.Limits().run()
    selected=interactive.prepare(run,profile,'High')
    def reply(request):
        body=json.loads(request.content)
        answer='{"independent_outcome":"o1"}'
        if profile=='Expert':
            fmt=body['text']['format']
            if fmt['type']=='json_schema':
                assert 'independent_outcome' in fmt['schema']['properties']
            else:
                assert '"independent_outcome"' in body['instructions']
            packet=dict(model=body['model'],status='completed',
                output=[dict(type='message',role='assistant',content=[dict(type='output_text',text=answer)])],
                usage=dict(input_tokens=40,output_tokens=8,total_tokens=48,
                           input_tokens_details={'cached_tokens':0,'cache_write_tokens':0},
                           output_tokens_details={'reasoning_tokens':3}))
        else:
            assert '"independent_outcome"' in body['messages'][0]['content']
            packet=dict(model=body['model'],choices=[dict(finish_reason='stop',message=dict(content=answer))],
                        usage=dict(prompt_tokens=40,completion_tokens=8,total_tokens=48,prompt_cache_hit_tokens=0))
        return httpx.Response(200,stream=httpx.ByteStream(json.dumps(packet).encode()))
    client=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    async def exercise():
        role_settings.activate(run.product_meter.selection)
        for schema in (Strategy, Assignment):
            plan=await model.complete('planner','Plan.',{'potential_independent_measurements':{'o1':'Count.'}},schema,run)
            assert plan.independent_outcome=='o1'
    asyncio.run(exercise())
    product.record_turn(run)
    with product.transaction() as c:
        metrics=c.execute('SELECT metrics FROM turn_metrics WHERE request=?',(run.id,)).fetchone()[0]
        assert json.loads(metrics)['configuration']==selected
        assert 'fake-desk-credential' not in metrics
