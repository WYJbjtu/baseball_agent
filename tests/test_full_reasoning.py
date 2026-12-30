"""Intercept real product requests, including short decisions and final edits."""
import asyncio
import json

import httpx
import pytest

from ballagent import agent, domain, editorial, interactive, lab, model, product, research, role_settings, semantic
from ballagent.product_composer import Article, Proofread, VisualRepair
from ballagent.telemetry import RATES
from test_interactive import configure


# Independent of the runtime settings. Each pair is DeepSeek / Sol.
OUTPUTS = {
    'semantic_interpreter': (8192, 2048),
    'orchestrator': (8192, 2048),
    'planner': (16384, 3072),
    'analytics': (24576, 12288),
    'web_research': (16384, 3072),
    'judge': (24576, 8192),
    'composer': (32768, 8192),
}


def synthetic_reply(body, answer):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    name = body['model']
    if name == 'gpt-6.2-sol':
        packet = dict(model=name, status='completed',
            output=[dict(type='message', role='assistant', content=[dict(type='output_text', text=text)])],
            usage=dict(input_tokens=80, output_tokens=64, total_tokens=144,
                       input_tokens_details=dict(cached_tokens=0), output_tokens_details=dict(reasoning_tokens=24)))
    else:
        usage = dict(prompt_tokens=80, completion_tokens=64, total_tokens=144, prompt_cache_hit_tokens=0,
                     completion_tokens_details=dict(reasoning_tokens=24))
        if body['stream']:
            chunks = [
                dict(model=name, choices=[dict(index=0, delta=dict(reasoning_content='hidden draft'))]),
                dict(model=name, choices=[dict(index=0, delta=dict(content=text), finish_reason='stop')]),
                dict(model=name, choices=[], usage=usage),
            ]
            wire = ''.join(f'data: {json.dumps(chunk)}\n\n' for chunk in chunks) + 'data: [DONE]\n\n'
            return httpx.Response(200, headers={'content-type':'text/event-stream'}, stream=httpx.ByteStream(wire.encode()))
        packet = dict(model=name, choices=[dict(finish_reason='stop', message=dict(content=text))], usage=usage)
    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(packet).encode()))


@pytest.mark.parametrize('profile', ['Light', 'Standard', 'Expert'])
@pytest.mark.parametrize('effort', ['Low', 'Medium', 'High'])
def test_research_contracts_on_wire(monkeypatch, profile, effort):
    configure(monkeypatch)
    run = product.Limits().run()
    view = interactive.prepare(run, profile, effort)
    # Neither a mutable UI copy nor a later operator override changes an admitted turn.
    view['roles']['planner']['model'] = 'wrong'
    monkeypatch.setenv('BASEBALL_PRODUCT_OUTPUT_PLANNER', '256')
    expert = profile == 'Expert'
    client = httpx.AsyncClient
    previews, expected = [], []
    if not expert:
        run.live = previews.append

    async def send(role, schema, answer, *, expert_low=False, **data):
        deepseek_cap, sol_cap = OUTPUTS[role]
        cap = sol_cap if expert else deepseek_cap
        expected.append((role, 'settled', 80, 64, 24))

        def reply(request):
            body = json.loads(request.content)
            if expert:
                assert str(request.url) == 'https://api.openai.com/v1/responses'
                assert body['model'] == 'gpt-6.2-sol' and body['store'] is False
                strategic = role in ('analytics', 'judge', 'composer')
                assert body['reasoning'] == {'effort':effort.lower() if strategic and not expert_low else 'low'}
                assert body['max_output_tokens'] == cap
                assert not {'thinking', 'reasoning_effort', 'max_tokens', 'tools'} & body.keys()
            else:
                assert str(request.url) == 'https://api.deepseek.com/chat/completions'
                pro = profile == 'Standard' and role in ('semantic_interpreter', 'planner', 'web_research')
                assert body['model'] == ('deepseek-v4-pro' if pro else 'deepseek-flash')
                assert body['max_tokens'] == cap
                assert body['thinking'] == {'type':'enabled'}
                assert body['reasoning_effort'] == {'Low':'low', 'Medium':'high', 'High':'max'}[effort]
                assert not {'temperature', 'top_p', 'reasoning', 'max_output_tokens', 'tools'} & body.keys()
                assert body['response_format'] == {'type':'text' if schema is Article else 'json_object'}
                assert body['stream'] is (schema is Article)
                if body['stream']:
                    assert body['stream_options'] == {'include_usage':True}
            # Inspect the actual reservation before the adapter sees any usage.
            with product.transaction() as c:
                reserved = c.execute('''SELECT role,model,state,input,output,bound_nano FROM sends JOIN campaign ON send=id
                                        WHERE request=? AND id=?''', (run.id, run.product_meter.pending)).fetchone()
            bound = len(request.content) + 512 + (4096 if expert else 0)
            assert reserved[:5] == (role, body['model'], 'reserved', bound, cap)
            if not expert:
                _, miss, output = RATES[body['model']]
                assert reserved[5] == 2 * (bound * miss + cap * output)
            return synthetic_reply(body, answer)

        monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: client(transport=httpx.MockTransport(reply), **kw))
        result = await model.complete(role, 'Decide.', data, schema, run)
        if schema is Article:
            assert result.answer == answer

    async def exercise():
        role_settings.activate(run.product_meter.selection)
        await send('semantic_interpreter', semantic.Interpretation,
                   dict(intent='Compare coverage', outcome='Find gaps', depth='By period'))
        await send('orchestrator', agent.Route, dict(action='plan'), phase='initialize')
        await send('planner', domain.Strategy, dict(retrieve=dict(fields=['game_pk'])))
        await send('planner', domain.Assignment, dict(analysis=True), format_errors=['missing field'])
        run.simple_analysis = True
        await send('analytics', lab.Action, dict(tool='inspect_schema', query='pitches'))
        run.analytical_feedback = True
        await send('analytics', lab.Action, dict(tool='inspect_artifact', input_artifacts=['t0']),
                   recent_tools=[dict(tool='inspect_schema')], expert_low=True)
        run.analytical_feedback = False
        await send('analytics', lab.Action, dict(tool='finish'), format_errors=['bad JSON'], expert_low=True)
        await send('web_research', research.Navigate, dict(action='inspect', document=0))
        await send('web_research', research.SelectPassages, dict(keep=[]))
        await send('judge', domain.BranchCheck, dict(direction=None))
        await send('judge', domain.TableReview, dict(findings={}), inspection_complete=True)
        await send('judge', domain.ProductVerdict, dict(findings={}), format_errors=['bad key'], expert_low=True)
        await send('composer', editorial.OrderChoice, dict(selector=None), selecting_order=True, expert_low=True)
        await send('composer', Article, 'First draft.', selected_order=dict(slots=[]))
        await send('composer', Article, 'Revision.', editorial_retry=['scope'], expert_low=True)
        await send('composer', Article, 'Short article.', article_only=True, expert_low=True)
        await send('composer', VisualRepair, dict(replacements=[]), failed_selections=[{}], expert_low=True)
        await send('composer', Proofread, dict(edits=[]), counts_to_trace=[3], within_card_only=[], expert_low=True)
        await send('composer', Article, 'With diagram.', requested_graphics=['field'])
        run.finalizing_for_capacity = True
        await send('composer', Article, 'Supported findings.', expert_low=True)
        run.finalizing_for_capacity = False
        run.finish_signal = asyncio.Event()
        run.finish_signal.set()
        with pytest.raises(model.FinalizationReserve):
            await model.complete('planner', 'Plan.', {}, domain.Strategy, run)
        await send('judge', domain.ProductVerdict, dict(findings={}), expert_low=True)
        await send('composer', Article, 'Final synthesis.', expert_low=True)

    asyncio.run(exercise())
    assert run.role_calls.keys() == OUTPUTS.keys()
    assert 'hidden draft' not in str((previews, run.events))
    with product.transaction() as c:
        settled = c.execute('''SELECT role,state,input,output,reasoning FROM sends JOIN campaign ON send=id
                               WHERE request=? ORDER BY send''', (run.id,)).fetchall()
    assert settled == expected


def test_headroom_survives_an_unpriced_send_and_blocks_discretionary_work(monkeypatch):
    configure(monkeypatch, deepseek=30)
    run = product.Limits().run()
    interactive.prepare(run, 'Standard', 'High')
    meter = run.product_meter
    # A later failure in another turn leaves $0.204 available. No replay or
    # release of its $0.096 bound to make the next operation affordable.
    prior = product.Limits().run().product_meter
    prior.dispatch = ('deepseek', 'composer', 'deepseek-flash')
    prior.reserve(200000, 30000)
    prior.failed('model_transport_failure')
    monkeypatch.setenv('BASEBALL_PRODUCT_OUTPUT_COMPOSER', '128')
    meter.dispatch = ('deepseek', 'analytics', 'deepseek-flash')
    with pytest.raises(interactive.InteractiveLimit):
        meter.reserve(1000, 24576, run=run)
    with pytest.raises(interactive.InteractiveLimit):
        product.reserve_tool(run.id, 'fetch', 'fixture', run=run)
    assert not meter.pending and not product.status(run.limits, run.id)['turn']['sends']
    # Review and writing can still consume their respective shares.
    for role, cap in [('judge', 24576), ('composer', 32768)]:
        meter.dispatch = ('deepseek', role, 'deepseek-flash')
        meter.reserve(200000, cap, run=run)
        meter.details = dict(price=10000, status='stop')
        meter.settle(20, 5)
    usage = interactive.inspect_usage()['deepseek']
    assert usage['held_nano'] == 96_000_000 and usage['estimated_nano'] == 20_000
    assert usage['limit_nano'] == 300_000_000


@pytest.mark.parametrize('failure', ['cancel', 'timeout', 'cooldown'])
def test_unknown_usage_keeps_entire_thinking_bound(monkeypatch, failure):
    configure(monkeypatch)
    run = product.Limits().run()
    interactive.prepare(run, 'Standard', 'High')
    wires = []

    def interrupt(request):
        body = json.loads(request.content)
        assert body['model'] == 'deepseek-v4-pro' and body['max_tokens'] == 16384
        assert body['thinking'] == {'type':'enabled'} and body['reasoning_effort'] == 'max'
        wires.append(len(request.content))
        if failure == 'cancel':
            raise asyncio.CancelledError
        if failure == 'timeout':
            raise httpx.ReadTimeout('test')
        return httpx.Response(429, headers={'retry-after':'60'}, stream=httpx.ByteStream(b'{}'))

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: client(transport=httpx.MockTransport(interrupt), **kw))

    async def exercise():
        role_settings.activate(run.product_meter.selection)
        with pytest.raises(asyncio.CancelledError if failure == 'cancel' else model.Stop):
            await model.complete('planner', 'Plan.', {}, domain.Strategy, run)

    asyncio.run(exercise())
    size, = wires
    state = product.status(run.limits, run.id)
    assert state['turn']['unsettled'] == 1 and run.restricted
    assert state['interactive']['deepseek']['held_nano'] == 1320 * (size + 512) + 3960 * 16384
    assert bool(state['model_pause_until']) == (failure == 'cooldown')
    assert not any(e['event'] == 'generation_recovery' for e in run.events)
