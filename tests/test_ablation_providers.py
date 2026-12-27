"""Offline cross-provider study controls. No external credentials, sealed cases or traffic."""
import json
import os
from hashlib import sha256

import pytest

from ballagent import model, product, product_composer, role_settings
from test_foundation import staged
from tools import ablation as runner, ablation_composition as fixed, ablation_scores


def test_storage_failure_keeps_claim_without_publishing_partial_data(tmp_path, monkeypatch):
    path = tmp_path / '0.json'
    runner.save_once(tmp_path / '0.id', 'existing')
    with monkeypatch.context() as m:
        def full(_):
            raise OSError('full')
        m.setattr(runner.os, 'fsync', full)
        with pytest.raises(OSError), runner.stop_on_exception(tmp_path):
            runner.save_once(path, '{}')
    assert (tmp_path / 'STOP').exists() and not path.exists()
    assert (tmp_path / '0.id').read_text() == 'existing'
    with pytest.raises(FileExistsError):
        runner.save_once(path, 'retry')
    with pytest.raises(FileExistsError):
        runner.save_once(tmp_path / '0.id', 'different')
    assert (tmp_path / '0.id').read_text() == 'existing'


def test_output_space_guard(tmp_path, monkeypatch):
    usage = runner.shutil.disk_usage(tmp_path)
    monkeypatch.setattr(runner.shutil, 'disk_usage', lambda _: usage._replace(free=1024))
    with pytest.raises(SystemExit, match='low output space'):
        runner.check_storage(tmp_path)


def test_common_model_selection_and_handoffs(monkeypatch):
    job = dict(model='F', variant='seven', roles={
        'planner': {'model': 'P', 'thinking': 'disabled'},
        'analytics': {'model': 'gpt-6.2-sol', 'effort': 'medium'},
        'composer': {'model': 'gpt-6.3-astra'}})
    with runner.policy(job), pytest.raises(model.Stop):
        role_settings.catalog()
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING', 'common')
    with runner.policy(job):
        cfg = role_settings.catalog()
        assert cfg['analytics']['provider'] == 'openai' and cfg['analytics']['effort'] == 'medium'
        assert cfg['planner']['model'] == 'deepseek-v4-pro'
        assert cfg['composer']['model'] == 'gpt-6.3-astra'
        assert cfg['judge']['provider'] == 'deepseek'
        assert runner.paused(dict(provider_pause=False, openai_paused=True))
    assert not runner.paused(dict(provider_pause=False, openai_paused=True))
    with runner.policy(dict(model='gpt-6-luna', effort='none', experiment='E', cap=256)):
        assert all(v['effort'] == 'none' for v in role_settings.catalog().values())
        assert role_settings.settings('composer').recovery == 'same'
    with runner.policy(dict(model='P', effort='low')):
        assert all(v['thinking'] == 'enabled' for v in role_settings.catalog().values())
    for bad in ({'composer': {'endpoint': 'unused'}}, {'unknown': {}},
                {'judge': {'model': 'unavailable'}}, {'planner': {'thinking': 'disabled', 'effort': 'max'}}):
        with pytest.raises((ValueError, model.Stop)):
            runner.policy(job | dict(roles=bad))
    assert runner.policy_label(job) != runner.policy_label(job | dict(roles={}))


def test_manifest_source_pin_and_credentials(monkeypatch):
    job = dict(case='c', model='gpt-6.2-sol', variant='seven', experiment='A')
    frozen = dict(processing='common', jobs=[job], seal='s', knowledge='k')
    cases = {'c': dict(questions=['Synthetic question'])}
    with pytest.raises(ValueError, match='source pin'):
        runner.preflight(frozen, cases)
    frozen['sources'] = dict(web=True, index='none', standalone=False)
    with monkeypatch.context() as m:
        m.setenv('OPENAI_API_KEY', 'offline-placeholder')
        m.setattr(runner.serving, 'describe', lambda r: dict(seal='s', knowledge_fingerprint='k',
                                                             native_search_enabled=False))
        with runner.policy(dict(model='production')):
            runner.preflight(frozen, cases)
            assert runner.sources() == frozen['sources']
            assert os.environ['BASEBALL_DEEPSEEK_NATIVE_SEARCH'] == os.environ['BASEBALL_PG_ENABLED'] == '0'
            assert 'DEEPSEEK_API_KEY' not in os.environ
    with runner.policy(dict(model='production')), pytest.raises(model.Stop, match='credential missing'):
        runner.preflight(frozen, cases)


def test_research_standalone_pin_requires_enabled_client(monkeypatch):
    from ballagent import addresses, deepseek_web, sandbox
    monkeypatch.setenv('OPENAI_API_KEY', 'offline-placeholder')
    monkeypatch.setenv('BASEBALL_DEEPSEEK_TOOLS', '1')
    monkeypatch.setenv('BASEBALL_SEARCH_INDEX', 'deepseek')
    monkeypatch.setattr(addresses, 'prepare', lambda _: None)
    monkeypatch.setattr(sandbox, 'health', lambda: dict(state='verified isolated interpreter'))
    monkeypatch.setattr(runner.serving, 'describe', lambda _: dict(seal='s', knowledge_fingerprint='k',
        native_search_enabled=False, relations=['pitches', 'logs'], directory_ids=1, pitch_fields=1,
        retrosheet_dates=['2021']))
    job = dict(case='c', model='gpt-6.2-sol', variant='seven', experiment='A')
    frozen = dict(processing='research', study='substitution-v1', jobs=[job], seal='s', knowledge='k',
                  sources=dict(web=True, index='deepseek', standalone=True), relations=['pitches', 'logs'])
    cases = {'c': dict(questions=['Synthetic question'])}
    with runner.policy(job | dict(model='production')), pytest.raises(ValueError, match='standalone research'):
        runner.preflight(frozen, cases)
    path = product.directory() / 'deepseek.key'
    path.write_text('offline-tool-fixture\n')
    path.chmod(0o600)
    with runner.policy(job | dict(model='production')):
        runner.preflight(frozen, cases)
        with runner.policy(job):
            product.credentials()
            assert deepseek_web.enabled() and runner.sources() == frozen['sources']


def test_ordinary_isolation_and_measure_cache(staged, monkeypatch):
    monkeypatch.setenv('BASEBALL_ARCHIVE', str(staged))
    for key in runner.serving.OFF:
        monkeypatch.setenv(key, '0')
    case = dict(question='Compare classifications.', require_comparisons=True,
                queries=[dict(years=[2021], sql='SELECT pitch_type, COUNT(*) AS n FROM pitches '
                                              'WHERE pitch_type IS NOT NULL GROUP BY pitch_type ORDER BY pitch_type')])
    _, case['packet_hash'] = fixed.materialize(case)
    received = []

    async def respond(role, prompt, data, schema, run):
        if schema is product_composer.Proofread:
            return schema()
        received.append(data['analysis_tables'][0])
        return schema(answer='A comparison [1].')

    monkeypatch.setattr(model, 'complete', respond)
    events = []
    for v in ['ordinary', 'current']:
        run = product.Limits().run()
        fixed.execute(case, v, run)
        events.extend(e for e in run.events if e['event'] == 'article_input')
    assert len(received) == 2 and 'checked_comparisons' not in received[0]
    assert events[0]['cells'] == events[1]['cells']
    assert events[0]['comparisons'] == 0 and events[1]['comparisons'] > 0
    before = fixed._measure.cache_info().misses
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING', 'common')
    with pytest.raises((ValueError, model.Stop)):
        fixed.materialize(case)
    assert fixed._measure.cache_info().misses == before + 1


def test_explicit_efforts_survive_probe_scoring(tmp_path):
    panel = json.dumps([dict(id='sample', kind='reading', reference={'continued': True})]).encode()
    (tmp_path / 'panel').write_bytes(panel)
    path = tmp_path / 'manifest'
    jobs = [dict(name=x, case='sample', model='gpt-6.2-sol', repeat=1, variant='current', experiment='B',
                 effort=x) for x in ['low', 'medium']]
    path.write_text(json.dumps(dict(panel='panel', sha256=sha256(panel).hexdigest(), jobs=jobs)))
    result = ablation_scores.probe_report([(path, tmp_path)])['reading']
    assert set(result['arms']) == {'current/gpt-6.2-sol/low', 'current/gpt-6.2-sol/medium'}
    assert result['pairs'][0]['tie'] == 1


def test_reconcile_keeps_unknown_outside_reported_tokens(tmp_path,monkeypatch):
    import json
    from hashlib import sha256
    from ballagent import product,providers
    from tools.provider_reconcile import reconcile
    def save(path,value):
        path.write_text(json.dumps(value))
        return sha256(path.read_bytes()).hexdigest()
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    job=dict(case='one',name='trial',model='gpt-6.2-sol',variant='current',experiment='B',repeat=1)
    digest=save(tmp_path/'panel',[dict(id='one',question='Test')])
    info=dict(processing='common',panel='panel',sha256=digest,sources={},jobs=[job])
    manifest=tmp_path/'plan'
    pin=save(manifest,info)
    dest=tmp_path/'trial'
    dest.mkdir()
    save(dest/'job.json',dict(manifest=pin,job=job,roles={'planner':dict(model=job['model'])},sources={}))
    run=product.Limits().run()
    run.product_meter.dispatch=('openai','planner',job['model'])
    run.product_meter.reserve(1000,200)
    run.product_meter.failed('model_transport_failure')
    (dest/'0.id').write_text(run.id)
    send=dict(provider='openai',model=job['model'],role='planner',pricing_version=providers.VERSION)
    trace=dict(metrics=dict(model_sends=[send],latency_ms=100,schema_errors=0),usage=dict(sends=1),tools=[])
    save(dest/'0.json',trace)
    stats=reconcile(manifest,tmp_path)
    assert stats['unknown_usage']==1 and stats['held_nano']==4500000 and 'input' not in stats
    send['settled']=True
    save(dest/'0.json',trace)
    with pytest.raises(ValueError,match='accounting'):reconcile(manifest,tmp_path)
