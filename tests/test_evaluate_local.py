import asyncio
import pytest
from tools import evaluate_local as ev


@pytest.mark.parametrize('event,turns', [({'event':'http_status','role':'planner','status':429},1),
    ({'event':'model_refusal','role':'planner'},1),
    ({'event':'web_stop','refused':True,'stage':'discovery'},1),
    ({'event':'read_stop','reason':'article indicates restricted content'},1),
    ({'event':'final','reason':'assessed'},2)])
def test_live_sample_checks_each_finished_turn(event,turns,monkeypatch):
    launched=[]
    def deliver(q,run,*,previous,cancel=None):
        assert previous is None  # second launch must be an independent thread
        launched.append(q); run.memory={'synthetic':True}
        run.event(event['event'],**{k:v for k,v in event.items() if k!='event'})
        return 'fixture'
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture-no-transport')
    monkeypatch.setattr(ev.delivery,'deliver',deliver)
    monkeypatch.setattr(ev.access,'CAMPAIGN_HELD',False)  # in-memory app with no real delivery
    with monkeypatch.context() as mp:
        for key in ('BASEBALL_LOCAL_TOKEN','BASEBALL_WEB_ENABLED','BASEBALL_PG_ENABLED'): mp.setenv(key,'')
        asyncio.run(ev.sample(['First?','','Second?'],web=True,inspect=True))
    assert launched==['First?','Second?'][:turns]
