"""Dev-only transition, with synthetic registration/corpus, mock model and no live state."""
import json
import pytest

from ballagent.runtime import Stop
from tools import rag_development as dev
from test_rag_campaign import inputs, reply, transport


def test_inspected_turn_only_and_shared_meter(inputs,tmp_path,monkeypatch):
    qs,_,_=inputs;qs=qs[:2];reg={'head':'fixture'}
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(tmp_path/'knowledge.sqlite3'));monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    def server(req):
        d=json.loads(json.loads(req.content)['messages'][1]['content'])
        s=dev.read_json(b.path);assert s['status']=='active' and s['pending']==[len(req.content)+512,650]
        if 'phase' in d:return reply({'action':'plan' if d['phase']=='initialize' else 'finalize','reason':'evidence_ready','use_prior_subject':True})
        if 'request_parts' in d:return reply({'knowledge':{'query':'OBP'},'no_alternative':True})
        if 'passages' in d:return reply({'findings':{'o0':['p0']}})
        return reply({})
    transport(monkeypatch,server);b=dev.DevLedger(tmp_path,reg,2,register=True)
    dev.run_one(tmp_path,b,1,qs);assert b.state['status']=='paused' and not (tmp_path/'turn-2-events.jsonl').exists()
    with pytest.raises((Stop,FileExistsError)):dev.DevLedger(tmp_path,reg,2,register=True)
    with pytest.raises(FileNotFoundError):dev.run_one(tmp_path,b,2,qs)
    with pytest.raises(Stop):dev.run_one(tmp_path,b,1,qs)
    first=b.state['charged'].copy();out=dev.read_json(tmp_path/'turn-1-outcome.jsonl');assert out['usage']==first and 'HBP' in out['answer']
    receipt={'turn':1,'decision':'continue','receipts':b.state['receipts'][0],'clearance':'fixture'};p=tmp_path/'inspect-1.json'
    with dev.common.output(p) as f:dev.common.record(f,receipt|{'turn':2})
    with pytest.raises(Stop):dev.run_one(tmp_path,b,2,qs)
    p.write_text(json.dumps(receipt));b=dev.DevLedger(tmp_path,reg,2);dev.run_one(tmp_path,b,2,qs)
    events=[json.loads(l) for l in (tmp_path/'turn-2-events.jsonl').read_text().splitlines()];assert any(e['event']=='reuse_citation' for e in events)
    assert b.state['status']=='complete' and b.state['charged'][0]>first[0] and b.state['pending'] is None
    with pytest.raises(Stop):dev.run_one(tmp_path,b,2,qs)


@pytest.mark.parametrize('axis',[0,1,2])
def test_successor_limits_denial_and_ambiguous_send(tmp_path,axis):
    b=dev.DevLedger(tmp_path,{'head':'pin'},4,register=True);b.claim(1,None)
    b.state['charged'][axis]=dev.LIMITS[axis];b.save();prior=b.state.copy()
    with pytest.raises(Stop,match='budget exhausted'):b.reserve(1,1)
    assert b.state==prior
    b.state['charged'][axis]-=1;b.reserve(1,1)
    loaded=dev.DevLedger(tmp_path,{'head':'pin'},4);assert loaded.state['pending']==[1,1] and loaded.state['charged'][axis]==dev.LIMITS[axis]
    with pytest.raises(Stop):loaded.claim(1,None)
    with pytest.raises(Stop):dev.DevLedger(tmp_path,{'head':'another'},4)


def test_not_a_renewable_continuation_clock(monkeypatch):
    saved=dict(expires=1900.,clock_domain=['this boot','this namespace'],memory=None,context={'request':'x'},preferences=[])
    monkeypatch.setattr(dev,'clock_domain',lambda:saved['clock_domain'])
    for now in (999,1900,1901):
        with pytest.raises(Stop):dev.restore_conversation(dev.ConversationStore(lambda:now),saved)
    store=dev.ConversationStore(lambda:1899)
    assert dev.restore_conversation(store,saved)['conversation_context']['request']=='x' and store.expiry['dev']==1900
    for changed in (['another boot','this namespace'],['this boot','another namespace']):
        monkeypatch.setattr(dev,'clock_domain',lambda:changed)
        with pytest.raises(Stop):dev.restore_conversation(store,saved)


def test_not_a_generic_predecessor_or_clearance(tmp_path):
    (tmp_path/'state').mkdir(mode=0o700);p=tmp_path/'state/ledger.json';p.write_text('{}');p.chmod(0o600)
    with pytest.raises(Stop):dev.predecessor(tmp_path)
    with pytest.raises(Stop):dev.clearance()
