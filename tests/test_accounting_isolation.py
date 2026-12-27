"""Synthetic concurrent failure boundaries. No live credentials or provider calls."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import time
from unittest.mock import Mock

import pytest

from ballagent import delivery, model, product
from ballagent.runtime import Stop


@pytest.fixture
def limits(monkeypatch):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING', 'research')
    return product.Limits()


def assigned(limits, provider='deepseek', role='composer'):
    run = limits.run()
    run.product_meter.dispatch = (provider, role, 'gpt-6.2-sol' if provider=='openai' else 'deepseek-flash')
    return run


def test_process_lock_survives_sibling_status_and_inspection(limits, monkeypatch):
    """Another process must not get a writer lock inside our reservation."""
    import subprocess
    import sys
    from ballagent import interactive

    product.status(limits)
    entered = Event()
    connect = product.sqlite3.connect
    def observe(*args, **kwargs):
        db = connect(*args, **kwargs)
        entered.set()
        return db

    attempt = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=0)
try:
    db.execute('BEGIN IMMEDIATE')
except sqlite3.OperationalError as e:
    if e.sqlite_errorcode != sqlite3.SQLITE_BUSY:
        raise
    print('busy')
else:
    db.rollback()
    print('acquired')
finally:
    db.close()
"""
    def writer():
        return subprocess.check_output([sys.executable, '-I', '-c', attempt, product.ledger_path()],
                                       text=True, timeout=5).strip()

    with ThreadPoolExecutor(1) as pool:
        with product.transaction(), monkeypatch.context() as m:
            assert interactive.inspect_usage()['openai']['estimated_nano']==0
            assert writer()=='busy'
            m.setattr(product.sqlite3, 'connect', observe)
            status = pool.submit(product.status, limits)
            assert entered.wait(2)
            assert writer()=='busy'
        assert status.result(timeout=3)['today_utc']['sends']==0
    assert writer()=='acquired'


@pytest.mark.parametrize('unsafe', ['permissions', 'symlink', 'hardlink'])
def test_ledger_checked_without_raw_descriptor(unsafe, limits):
    from ballagent import interactive
    path = product.directory()/'usage.sqlite3'
    other = path.with_suffix('.fixture')
    other.touch(mode=0o600)
    if unsafe=='permissions':
        path.touch()
        path.chmod(0o644)
    elif unsafe=='symlink':
        path.symlink_to(other)
    else:
        path.hardlink_to(other)
    with pytest.raises(Stop, match='unsafe product state file'):
        product.status(limits)
    with pytest.raises(Stop, match='unsafe product state file'):
        interactive.inspect_usage()
    assert other.stat().st_size==0


def test_rolled_back_reservation_does_not_own_reused_receipt(limits):
    failed = assigned(limits).product_meter
    with product.transaction() as c:
        c.execute("""CREATE TRIGGER abort_price BEFORE INSERT ON campaign
                     BEGIN SELECT RAISE(ABORT,'injected'); END""")
    with pytest.raises(Stop, match='accounting unavailable'):
        failed.reserve(100, 20)
    assert failed.pending is None and failed.receipt is None
    with product.transaction() as c:
        assert product.usage(c)['sends']==0
        c.execute('DROP TRIGGER abort_price')
    healthy = assigned(limits).product_meter
    healthy.reserve(100, 20)
    failed.timing(123)
    with product.transaction() as c:
        assert c.execute('SELECT send,latency_ms FROM campaign').fetchall()==[(healthy.pending,None)]


@pytest.mark.parametrize('status,fault', [(401,'timeout'), (429,'cancel'), (429,'quota'), (400,'key')])
def test_openai_hold_survives_broken_error_body(limits, monkeypatch, status, fault):
    import asyncio
    import httpx
    from ballagent.domain import Plan

    monkeypatch.setenv('BASEBALL_PRODUCT_MODEL','gpt-6.2-sol')
    monkeypatch.setenv('OPENAI_API_KEY','synthetic-fixture')
    calls = []
    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            assert product.status(limits)['openai_paused']
            yield b'{'
            if fault=='cancel':
                raise asyncio.CancelledError()
            raise httpx.ReadTimeout('synthetic failure')
    def reply(request):
        calls.append(request)
        if fault in ('timeout','cancel'):
            return httpx.Response(status,stream=Interrupted())
        code = 'insufficient_quota' if fault=='quota' else 'invalid_api_key'
        import json
        body = json.dumps(dict(error=dict(code=code,message='JSON input'))).encode()
        return httpx.Response(status,stream=httpx.ByteStream(body))

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(reply),**kw))
    run = limits.run()
    with pytest.raises(asyncio.CancelledError if fault=='cancel' else Stop):
        asyncio.run(model.complete('planner','Plan.',{},Plan,run))
    state = product.status(limits,run.id)
    assert len(calls)==state['turn']['unsettled']==1
    assert state['openai_paused'] and not state['deepseek_paused']
    assert state['campaign']['openai']['held_nano']>0
    with product.transaction() as c:
        (until,), = c.execute('SELECT until_utc FROM openai_holds').fetchall()
        assert until>time() if fault=='cancel' else until is None
    with pytest.raises(Stop,match='paused'):
        assigned(limits,'openai').reserve_send(100,50)
    assigned(limits,'deepseek').reserve_send(100,50)


@pytest.mark.parametrize('failure', ['auth','rate','tool_account','openai'])
def test_provider_hold_blocks_only_affected_account(limits, failure):
    blocked = 'openai' if failure=='openai' else 'deepseek'
    healthy = 'deepseek' if blocked=='openai' else 'openai'
    if failure=='tool_account':
        op = product.reserve_tool('tool', 'search', 'pin')
        product.note_tool(op, dict(scope='account', kind='balance', status=402), 'pin')
    else:
        meter = assigned(limits, blocked).product_meter
        meter.reserve(100, 50)
        if failure=='rate':
            meter.failed('model_cooldown', until=time()+120)
        else:
            meter.failed('provider_access_restriction', pause=True)
    state = product.status(limits)
    assert state[blocked+'_paused'] and not state[healthy+'_paused']
    with pytest.raises(Stop, match='paused'):
        assigned(limits, blocked).reserve_send(100, 50)
    assigned(limits, healthy).reserve_send(100, 50)
    if failure in ('auth','tool_account'):
        with pytest.raises(Stop, match='paused'):
            product.reserve_tool('new', 'fetch', 'different')
    with product.transaction() as c:
        c.execute("INSERT INTO restriction VALUES ('legacy')")
    for provider in ('openai','deepseek'):
        with pytest.raises(Stop, match='paused'):
            assigned(limits, provider).reserve_send(100, 50)


def test_queued_settlement_and_finish_now_do_not_create_another_dispatch(limits,monkeypatch):
    done, stopped = assigned(limits), assigned(limits, role='analytics')
    stopped.finish_signal = Event()
    done.reserve_send(100, 50)
    meter = done.product_meter
    meter.details = dict(price=2000,status='stop')
    # Ensure both threads reach SQLite while another writer holds the lock
    # beyond the former one-second timeout.
    waiting = [Event(), Event()]
    connect = product.sqlite3.connect
    def observed(*args,**kwargs):
        db = connect(*args,**kwargs)
        if not waiting[0].is_set():
            waiting[0].set()
        else:
            waiting[1].set()
        return db
    with ThreadPoolExecutor(2) as pool:
        with product.transaction(), monkeypatch.context() as m:
            m.setattr(product.sqlite3, 'connect', observed)
            settlement = pool.submit(meter.settle, 100, 5)
            assert waiting[0].wait(2)
            dispatch = pool.submit(stopped.reserve_send, 30, 10)
            assert waiting[1].wait(2)
            stopped.finish_signal.set()
            with pytest.raises(TimeoutError):
                settlement.result(timeout=1.1)
        settlement.result(timeout=3)
        with pytest.raises(model.FinalizationReserve):
            dispatch.result(timeout=3)
    assert product.status(limits)['today_utc']==dict(sends=1,input_tokens=100,output_tokens=5,unsettled=0)
    assert stopped.finishing()


def test_low_space_stops_new_dispatch_but_allows_existing_settlement(limits,monkeypatch):
    import shutil
    active = assigned(limits)
    active.reserve_send(100, 50)
    usage = shutil.disk_usage(product.directory())
    monkeypatch.setattr(shutil, 'disk_usage', lambda _:usage._replace(free=100))
    with pytest.raises(Stop, match='storage low'):
        product.reserve_tool('other', 'search', 'new')
    with pytest.raises(Stop, match='storage low'):
        assigned(limits, 'openai').reserve_send(100, 50)
    active.product_meter.details = dict(price=500,status='stop')
    active.product_meter.settle(100, 5)
    assert product.status(limits)['today_utc']['unsettled']==0


def test_lost_worker_and_cleanup_failure_preserve_answer_and_all_bounds(limits,monkeypatch):
    failed, other = assigned(limits), assigned(limits, 'openai')
    failed.reserve_send(100, 50)
    other.reserve_send(200, 25)
    ctx, reader = Mock(), Mock()
    ctx.Pipe.return_value = reader, Mock()
    proc = ctx.Process.return_value
    proc.pid, proc.exitcode = 1, 1
    proc.is_alive.return_value = False
    monkeypatch.setattr(delivery, 'get_context', lambda _:ctx)
    packet = ('Assessed result',{'observations':[]},[],(False,None,None,()))
    reader.recv.side_effect = [('snapshot',packet), EOFError()]
    monkeypatch.setattr(product, 'interrupted', Mock(side_effect=Stop('product accounting unavailable')))
    assert delivery.deliver('Synthetic question',failed).splitlines()[0]=='Assessed result'
    assert failed.memory == {'observations':[]}
    assert any(e['event']=='interruption_accounting_unavailable' for e in failed.events)
    assert product.status(limits)['model_bounds_today']==dict(reserved=2,closed_unknown=0)
    other.product_meter.details = dict(price=500,status='stop')
    other.product_meter.settle(15, 8)
    assert product.status(limits, other.id)['turn']['unsettled']==0
    assert product.status(limits, failed.id)['turn']['unsettled']==1


@pytest.mark.parametrize('kind', ['answer','snapshot'])
def test_complete_packet_at_watchdog_boundary(limits,monkeypatch,kind):
    run = assigned(limits)
    ctx, reader = Mock(), Mock()
    ctx.Pipe.return_value = reader, Mock()
    ctx.Process.return_value.pid = None
    monkeypatch.setattr(delivery, 'get_context', lambda _:ctx)
    monkeypatch.setattr(run, 'remaining', Mock(side_effect=[1.,Stop('deadline')]))
    reader.recv.return_value = (kind, ('Complete result',None,[],(False,None,None,())))
    assert delivery.deliver('Test',run).splitlines()[0]=='Complete result'


def synthetic_worker(pipe, question, run, previous):
    """Run the real delivery child with a synthetic ask and no network transport."""
    import os
    from ballagent import role_settings
    from ballagent.answer import Assessed

    async def fixture(request, *, run, previous, root):
        cfg = role_settings.settings('composer')
        meter = run.product_meter
        meter.dispatch = (cfg.provider, 'composer', cfg.model)
        run.reserve_send(100, 50)
        run.assessment = Assessed(['Earlier finding'],[],[],[])
        run.terminal_snapshot('Earlier finding')
        if request in ('cancel','finish'):
            run.live(dict(type='ready'))
            if not run.finish_signal.wait(timeout=10):
                raise TimeoutError('missing interrupt')
            meter.failed('finish_now')
            meter.dispatch = (cfg.provider, 'analytics', cfg.model)
            try:
                run.reserve_send(100, 50)
            except model.FinalizationReserve:
                return 'Finished from earlier finding'
            raise AssertionError('acquisition continued after Finish Now')
        previous.wait(timeout=15)  # both providers have durable bounds
        if request=='crash':
            os._exit(17)
        meter.details = dict(price=1000,status='stop')
        meter.settle(10, 5)
        run.explanation = True
        run.delivered_summary = 'Keep the first option.'
        run.event('composition',inline_citations=[])
        return cfg.model

    delivery.ask = fixture
    delivery._worker(pipe, question, run, previous)


def test_concurrent_spawned_workers_keep_other_turn_and_snapshot(limits,monkeypatch):
    from multiprocessing import get_context
    from ballagent import interactive,role_settings

    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture')
    monkeypatch.setenv('OPENAI_API_KEY','fixture')
    path = product.directory()/'interactive.json'
    path.write_text('{"research":true,"deepseek_cents":100,"openai_cents":200}')
    path.chmod(0o600)
    failed, healthy = limits.run(), limits.run()
    interactive.prepare(failed, 'Light', 'Low')
    interactive.prepare(healthy, 'Expert', 'High')
    assert role_settings.settings('composer').model=='deepseek-flash'
    monkeypatch.setattr(delivery, '_worker', synthetic_worker)
    barrier = get_context('spawn').Barrier(2)
    with ThreadPoolExecutor(2) as pool:
        crash = pool.submit(delivery.deliver, 'crash', failed, previous=barrier)
        answer = pool.submit(delivery.deliver, 'normal', healthy, previous=barrier)
        assert crash.result(timeout=30).splitlines()[0]=='Earlier finding'
        assert answer.result(timeout=30)=='gpt-6.2-sol'
    assert role_settings.settings('composer').model=='deepseek-flash'
    assert not failed.context.editorial_decision
    assert healthy.context.editorial_decision['delivered_excerpt']=='Keep the first option.'
    assert any(e['event']=='worker_lost' and e['exit_code']==17 for e in failed.events)
    with product.transaction() as c:
        totals = interactive.summary(c)
    assert totals['deepseek']['held_nano']==2*((100+512)*150+50*600)
    assert totals['openai']['estimated_nano']==1000 and not totals['openai']['held_nano']
    assert product.status(limits)['model_bounds_today']==dict(reserved=0, closed_unknown=1)


@pytest.mark.parametrize('action', ['cancel','finish'])
def test_spawned_worker_interruption_keeps_checkpoint_without_further_acquisition(limits,monkeypatch,action):
    monkeypatch.setattr(delivery, '_worker', synthetic_worker)
    run = limits.run()
    cancel, finish = Event(), Event()
    def interrupt(packet):
        if packet['type']=='ready':
            (cancel if action=='cancel' else finish).set()
    result = delivery.deliver(action, run, cancel=cancel, finish_now=finish, progress=interrupt)
    if action=='cancel':
        assert result.splitlines()[0]=='Earlier finding'
        assert any(e['event']=='final' and e['reason']=='cancelled' for e in run.events)
    else:
        assert result=='Finished from earlier finding'
    usage = product.status(limits,run.id)
    assert usage['turn']['sends']==usage['turn']['unsettled']==1
    assert usage['model_bounds_today']==dict(reserved=0, closed_unknown=1)
