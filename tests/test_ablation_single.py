"""Only synthetic data and local transports. Exercise the actual product scheduler."""
import asyncio
import json

import pytest

from ballagent import agent, delivery, domain, model, product
from ballagent.runtime import Stop
from tools.ablation_single import Investigator, Start, TableReview, single_agent
from test_research_desk import desk


def pin(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL', 'deepseek-flash')
    monkeypatch.setenv('BASEBALL_PG_ENABLED', '0')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_NATIVE_SEARCH', '0')


@pytest.mark.parametrize('first_batch', [None, 'analysis'])
def test_single_agent_sql_reuse_and_delivery(desk, monkeypatch, first_batch):
    pin(monkeypatch)
    run = product.Limits().run()
    calls = []
    question = 'Inspect the 2021 sample and count its rows.'
    original = delivery.ask

    async def respond(role, prompt, data, schema, r):
        assert r is run and 'one baseball investigator' in prompt
        calls.append(schema.__name__)
        if schema is Start:
            assert 'journal_not_evidence' not in data
            return schema(intent='Count rows', depth='Inspect', outcome='Sample count',
                          requirements=[dict(quote=question, evidence='measurement')],
                          route={'action': 'plan'}, first_batch=first_batch,
                          work_note={'anchors': {'period': '2021', 'measure': 'invented result'},
                                     'next_step': 'calculate'})
        journal = data['journal_not_evidence']
        assert journal['decisions'][0] == 'Start'
        assert 'private method' not in str(journal)
        assert journal['scope_anchors'] == {'period': '2021'}
        if role == 'composer':
            assert journal['goals'][0]['direct_support_in_view'] == ['t0']
            assert journal['attempted_methods'] == [dict(method='execute_sql', progress=True)]
        if role == 'planner':
            return schema(analysis=True, approach='private method')
        if role == 'analytics':
            return schema(tool='execute_sql', years=[2021], sql='SELECT COUNT(*) AS n FROM pitches',
                          complete_on_success=True)
        if role == 'judge':
            assert schema is TableReview and data['analysis_tables'][0]['rows'] == [[7]]
            return schema(findings={'o0': ['t0']},
                          next_move={'action': 'finalize', 'reason': 'sufficient_evidence'})
        assert role == 'composer' and 'finalize' in journal['decisions']
        assert data['analysis_tables'][0]['rows'] == [[7]]
        return schema(answer='Seven rows [1].')

    monkeypatch.setattr(model, 'complete', respond)
    with single_agent():
        result = asyncio.run(delivery.ask(question, root=desk, run=run))
    assert delivery.ask is original and result.startswith('Seven')
    assert calls == ['Start'] + ([] if first_batch else ['Strategy']) + ['Action', 'TableReview', 'Article']
    fused = ['route', 'first_batch', 'continuation'] if first_batch else ['route', 'continuation']
    assert [e['operation'] for e in run.events if e['event'] == 'investigator_fused'] == fused
    assert run.task.status == 'supported'


def test_unadmitted_results_cannot_short_circuit_repair(desk, monkeypatch):
    pin(monkeypatch)
    run = product.Limits().run()
    run.task.question = 'Obtain counts'
    run.task.add('counts', 'request clause', 'measurement')
    primary = Investigator(run)
    calls = []

    async def respond(role, prompt, data, schema, r):
        calls.append(role)
        if role == 'judge':
            return schema(findings={'o0': []},
                          next_move={'action': 'finalize', 'reason': 'sufficient_evidence'})
        return schema(action='plan', reason='change_strategy')

    monkeypatch.setattr(model, 'complete', respond)
    verdict = asyncio.run(primary('judge', '', {}, domain.TableReview, run))
    assert type(verdict) is domain.TableReview and 'next_move' not in verdict.model_fields_set
    decision = asyncio.run(primary('orchestrator', '', {'phase': 'batch assessed', 'can_replan': True},
                                   agent.Continuation, run))
    assert decision.action == 'plan' and calls == ['judge', 'orchestrator']
    with pytest.raises(Stop, match='cross turns'):
        asyncio.run(primary('judge', '', {}, domain.TableReview, product.Limits().run()))


def test_experiment_guards_and_wire_contract(desk, monkeypatch):
    pin(monkeypatch)
    assert 'next_move' in json.loads(model.role_contract(TableReview, True)[0])['properties']
    assert 'next_move' not in json.loads(model.role_contract(domain.TableReview, True)[0])['properties']
    for k, v in [('BASEBALL_PRODUCT_MODEL_PLANNER', 'deepseek-v4-pro'),
                 ('BASEBALL_PG_ENABLED', '1'), ('BASEBALL_DEEPSEEK_NATIVE_SEARCH', '1')]:
        with monkeypatch.context() as local:
            local.setenv(k, v)
            with single_agent(), pytest.raises(Stop, match='matched models'):
                asyncio.run(delivery.ask('Guard', root=desk, run=product.Limits().run()))


def test_fused_wire_is_metered_and_never_replays_transport_failure(desk, monkeypatch):
    import httpx
    from test_native_deepseek import reply, wire

    pin(monkeypatch)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic')
    run = product.Limits().run()
    sent = []

    def respond(request):
        body = json.loads(request.content)
        sent.append(body['response_format']['type'])
        assert body['model'] == 'deepseek-flash' and 'tools' not in body
        if len(sent) == 1:
            assert 'first_batch' in body['messages'][0]['content']
            reading = dict(intent='Define', depth='Short', outcome='Description', route=dict(action='explain'))
            return reply(dict(usage=dict(prompt_tokens=100, completion_tokens=60),
                              choices=[dict(finish_reason='stop', message=dict(content=json.dumps(reading)))]))
        raise httpx.ReadError('interrupted')

    wire(monkeypatch, respond)
    with single_agent():
        asyncio.run(delivery.ask('Explain the rules.', root=desk, run=run))
    assert sent == ['json_object', 'text']
    usage = product.status(run.limits, run.id)['turn']
    assert usage['sends'] == 2 and usage['unsettled'] == 1
    assert run.restricted
