from time import monotonic
from unittest.mock import Mock

from ballagent import delivery

from ballagent.delivery import deliver
from ballagent.runtime import Run


def test_deadline_leaves_a_user_visible_answer(monkeypatch):
    monkeypatch.delenv('DEEPSEEK_API_KEY',raising=False)
    start=monotonic(); run=Run(seconds=0.10)
    assert 'stopped' in deliver('Any baseball result?',run)
    assert monotonic()-start < 2 and run.events[-1]['reason']=='deadline'


def test_retain_only_explicit_refusal_between_delivery_workers(monkeypatch):
    monkeypatch.setattr(delivery,'_refused_sources',set())
    ctx=Mock(); reader=Mock(); ctx.Pipe.return_value=(reader,Mock()); ctx.Process.return_value.pid=None
    monkeypatch.setattr(delivery,'get_context',lambda _:ctx)
    reader.recv.side_effect=[('event',{'event':'web_stop','refused':True,'provider':'nps'}),
                             ('event',{'event':'web_stop','refused':False,'provider':'crossref'}),
                             ('answer',('limited',None,[],(False,None,None,()))),('answer',('ok',None,[],(False,None,None,())))]
    assert deliver('first',Run())=='limited'
    next_run=Run(); assert deliver('next',next_run)=='ok' and next_run.web_closed=={'nps'}


def test_final_composition_watchdog_snapshot_is_request_local(monkeypatch):
    ctx=Mock();reader=Mock();ctx.Pipe.return_value=(reader,Mock());ctx.Process.return_value.pid=None
    monkeypatch.setattr(delivery,'get_context',lambda _:ctx)
    projection={'observations':[{'player_id':123}]};reader.poll.side_effect=[True,False,False]
    reader.recv.return_value=('snapshot',('Already assessed.',projection,projection['observations'],(True,None,(),())))
    first=Run();assert deliver('first',first)=='Already assessed.'
    assert first.context.local_material_excluded and first.context.publisher_scope==()
    assert first.memory==projection and first.events[-1]['reason']=='deadline'
    second=Run();assert 'Already assessed' not in deliver('second',second) and not second.memory
