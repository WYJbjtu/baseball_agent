"""Interleaved study outcomes. No live models, stored questions or serving inputs."""
from hashlib import sha256
import json
import sys

import pytest

from ballagent import product, role_settings
from ballagent.runtime import Stop
from tools import ablation


@pytest.mark.parametrize('fault', ['transport','worker','rate','accounting'])
def test_ordinary_fault_preserves_results_and_healthy_conversations(tmp_path,monkeypatch,fault):
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    monkeypatch.setenv('BASEBALL_PRODUCT_STUDY','substitution-v1')
    limits = product.Limits()
    manifest = tmp_path/'suite'
    panel = json.dumps([dict(id=k,questions=[k+'-one',k+'-two'])
                        for k in ('affected','independent','sibling')]).encode()
    (tmp_path/'questions').write_bytes(panel)
    jobs = [dict(experiment='A',variant='seven',case=k,name=k,model=m)
            for k,m in [('affected','F'),('independent','gpt-6.2-sol'),('sibling','F')]]
    manifest.write_text(json.dumps(dict(panel='questions',sha256=sha256(panel).hexdigest(),jobs=jobs)))
    output = tmp_path/'receipts'
    monkeypatch.setattr(sys, 'argv', ['ablation',str(manifest),str(output),'--live'])
    monkeypatch.setattr(ablation.signal, 'signal', lambda *_:None)
    monkeypatch.setattr(ablation.os, 'umask', lambda _:None)
    monkeypatch.setattr(ablation, 'preflight', lambda *_:limits)
    monkeypatch.setattr(product, 'credentials', lambda:None)
    requests = []
    status = product.status
    def fail_once(limits,request=None):
        if fault=='accounting' and request and request==requests[0][1]:
            raise Stop('product accounting unavailable')
        return status(limits,request)
    monkeypatch.setattr(product,'status',fail_once)

    def delivered(question,run,**kwargs):
        requests.append((question,run.id))
        if fault=='worker' and len(requests)==1:
            run.event('final',reason='worker_error')
            return 'Checkpoint'
        cfg = role_settings.settings('composer')
        meter = run.product_meter
        meter.dispatch = (cfg.provider,'composer',cfg.model)
        run.reserve_send(100, 50)
        run.event('model_send',role='composer',provider=cfg.provider,model=cfg.model,max_output=50)
        if len(requests)==1 and fault in ('transport','rate'):
            if fault=='rate':
                meter.failed('model_cooldown',until=product.time()+120)
            else:
                meter.failed('model_transport_failure')
        else:
            meter.details = dict(price=500,status='stop')
            meter.settle(10,5)
            run.event('model_settled',role='composer')
        return 'Completed work'

    monkeypatch.setattr(ablation.delivery, 'deliver', delivered)
    with pytest.raises(SystemExit, match='interrupted or unclaimed'):
        ablation.main()
    assert not (output/'STOP').exists()
    affected = output/'affected'
    assert (affected/'INTERRUPTED.json').exists() and not (affected/'1.id').exists()
    receipt = affected/('0.terminal.json' if fault=='accounting' else '0.json')
    assert json.loads(receipt.read_text())['result']['answer']==('Checkpoint' if fault=='worker' else 'Completed work')
    assert not list(output.rglob('*.pending'))
    expected = ['affected-one','independent-one','independent-two']
    if fault=='rate':
        assert not (output/'sibling').exists()
    else:
        expected.extend(['sibling-one','sibling-two'])
    assert [q for q,_ in requests]==expected
    assert len(set(r for _,r in requests))==len(expected)
    assert json.loads((output/'independent'/'1.json').read_text())['usage']['unsettled']==0
    assert bool(status(limits)['substitution']['held_nano'])==(fault in ('transport','rate'))


def test_lost_mandatory_reservation_still_stops_all_lanes(tmp_path):
    limits = product.Limits()
    run = limits.run()
    run.event('model_send',role='composer',model='deepseek-flash',max_output=20)
    dest = tmp_path/'lost'
    dest.mkdir()
    with (pytest.raises(SystemExit, match='missing mandatory'),
          ablation.stop_on_exception(tmp_path), ablation.isolate(dest, [])):
        ablation.save_turn(dest,0,dict(answer='Preserve'),run,limits)
    assert (tmp_path/'STOP').exists() and (dest/'0.json').exists()
