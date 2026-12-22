"""Ordinary development consumes attempts, not passing answers."""
import pytest
from ballagent.runtime import Stop
from tools.mvp_dev import CAPS, PER_TURN, Ledger


def test_single_allocation_survives_interruption(tmp_path, monkeypatch):
    monkeypatch.setattr('tools.mvp_dev.common.git',lambda cmd,a,b:a)
    ledger=Ledger(tmp_path,'review',True); ledger.claim('review'); ledger.reserve(500,650)
    reopened=Ledger(tmp_path,'review'); assert reopened.state['pending']==[500,650]
    with pytest.raises(Stop): reopened.claim('review')
    with pytest.raises(FileExistsError): Ledger(tmp_path,'review',True)
    assert reopened.state['charged']==[1,500,650]


@pytest.mark.parametrize('case',['enum','length','refusal','usage','duplicate usage','pause','text refusal','json refusal'])
def test_successor_completion_boundary(tmp_path,monkeypatch,case):
    import json
    import httpx
    from tools import mvp_dev as dev
    from test_rag_campaign import transport

    monkeypatch.setattr(dev.common,'git',lambda cmd,a,b:a)
    for key in ('WEB_ENABLED','PG_ENABLED','KNOWLEDGE_ENABLED','KNOWLEDGE_DB'):
        monkeypatch.setenv('BASEBALL_'+key,'test')  # restore process env after isolated-launcher seam
    monkeypatch.setattr(dev.knowledge_runtime,'ready',lambda r:True)
    ledger=Ledger(tmp_path,'review',True)
    def server(request):
        assert Ledger(tmp_path,'review').state['pending']==[len(request.content)+512,650]
        usage={'prompt_tokens':121,'completion_tokens':21,'total_tokens':142 if case!='usage' else 120}
        msg={'content':'{"action":"plan","reason":"invalid"}'}
        if case=='refusal':msg['refusal']='private refusal'
        if case=='text refusal':msg['content']='I cannot fulfill this request.'
        if case=='json refusal':msg['content']='{"refusal":"cannot fulfill request"}'
        data={'usage':usage,'choices':[{'message':msg,'finish_reason':'length' if case=='length' else 'stop'}]}
        raw=json.dumps(data).encode()
        if case=='duplicate usage':
            raw=raw.replace(b'"prompt_tokens": 121', b'"prompt_tokens": 900, "prompt_tokens": 121')
        return httpx.Response(200,stream=httpx.ByteStream(raw),headers={'retry-after':'1'} if case=='pause' else {})
    transport(monkeypatch,server)
    if case in ('enum','length'):
        dev.execute(tmp_path,ledger,'review','What is the example?')
        reopened=Ledger(tmp_path,'review')
        assert reopened.state['charged']==[1,121,21] and reopened.state['status']=='awaiting_inspection' and reopened.state['pending'] is None
        outcome=json.loads((tmp_path/'turn-1-outcome.jsonl').read_text());assert outcome['answer'] and outcome['terminal']=='model_schema_mismatch'
        events=[json.loads(line)['event'] for line in (tmp_path/'turn-1-events.jsonl').read_text().splitlines()]
        assert events.index('model_usage')<events.index('model_settled')<events.index('schema_error')<events.index('final')
        receipt=reopened.state['receipts'][0]['outcome']
        for head,after in [('review',receipt),('repair',None),('repair','wrong')]:
            with pytest.raises(Stop):reopened.claim(head,after)
        dev.execute(tmp_path,reopened,'repair','What is the example?',receipt)
        assert reopened.state['status']=='complete' and reopened.state['charged']==[2,242,42]
        with pytest.raises(Stop):reopened.claim('again',receipt)
    else:
        with pytest.raises(dev.common.CampaignHalt): dev.execute(tmp_path,ledger,'review','What is the example?')
        assert ledger.state['status']=='held'
        if case in ('text refusal','json refusal'):
            assert ledger.state['charged']==[1,121,21] and ledger.state['pending'] is None
        else:
            assert ledger.state['charged']==[1,*ledger.state['pending']]
        with pytest.raises(Stop):Ledger(tmp_path,'review').claim('review')
        assert not (tmp_path/'turn-1-outcome.jsonl').exists()


@pytest.mark.parametrize('at',range(3))
@pytest.mark.parametrize('cap', [PER_TURN,CAPS])
def test_each_cap_checked_before_send(tmp_path,monkeypatch,at,cap):
    monkeypatch.setattr('tools.mvp_dev.common.git',lambda cmd,a,b:a)
    ledger=Ledger(tmp_path,'review',True); ledger.claim('review'); ledger.state['charged'][at]=cap[at]
    with pytest.raises(Stop):ledger.reserve(500,650)
    assert ledger.state['pending'] is None


def test_second_turn_no_carryover(tmp_path,monkeypatch):
    monkeypatch.setattr('tools.mvp_dev.common.git',lambda cmd,a,b:a)
    ledger=Ledger(tmp_path,'review',True)
    ledger.state.update(completed=1, receipts=[{'outcome':'inspected'}], status='awaiting_inspection',charged=[1,120,21])
    ledger.claim('new-review','inspected')
    ledger.reserve(36_000,650);ledger.settle(36_000,200)
    with pytest.raises(Stop):ledger.reserve(1,1)
    assert ledger.state['charged']==[2,36_120,221] and ledger.state['pending'] is None
