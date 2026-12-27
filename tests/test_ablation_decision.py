"""No operator data, credentials or model traffic."""
import asyncio
import json
from hashlib import sha256

import pytest

from ballagent import model, product, role_settings, serving
from test_foundation import staged
from tools import ablation, ablation_decision as probe
from tools.ablation_composition import materialize


def test_pin_and_unchanged_role_policy(monkeypatch, tmp_path):
    orig = role_settings.catalog()
    with ablation.policy(dict(model='F')):
        for role, config in role_settings.catalog().items():
            assert config == {**orig[role], 'model': 'deepseek-flash'}
    with ablation.policy(dict(model='P', thinking='enabled')):
        for config in role_settings.catalog().values():
            assert config['model'] == 'deepseek-v4-pro' and not config['images']
            assert config['effort'] == 'low' and not config['adaptive']
    assert role_settings.catalog() == orig
    with pytest.raises(ValueError):
        ablation.policy(dict(model='F', cap=128, experiment='A'))
    path = tmp_path / 'panel'
    path.write_text('[{"id":"abc"}]')
    manifest = tmp_path / 'manifest'
    job = dict(name='job', case='abc')
    frozen = dict(panel='panel', jobs=[job], sha256=sha256(path.read_bytes()).hexdigest())
    manifest.write_text(json.dumps(frozen))
    assert ablation.load(manifest)[1]['abc'] == {'id': 'abc'}
    manifest.write_text(json.dumps(dict(frozen, jobs=[job, job])))
    with pytest.raises(ValueError, match='invalid job'):
        ablation.load(manifest)
    path.write_text('[]')
    with pytest.raises(ValueError, match='panel changed'):
        ablation.load(manifest)


def test_case_core_and_reference_isolation(staged, monkeypatch):
    monkeypatch.setenv('BASEBALL_ARCHIVE', str(staged))
    for key in serving.OFF:
        monkeypatch.setenv(key, '0')
    case = dict(question='Compare groups of observed pitches.', fields={'pitch_type': 'type'},
                decisions=['Compare types'], kind='check', reference=dict(winner='PRIVATE_KEY'),
                queries=[dict(years=[2021], sql='SELECT pitch_type, COUNT(*) AS n FROM pitches '
                              'GROUP BY pitch_type ORDER BY pitch_type')])
    _, case['packet_hash'] = materialize(case)
    history = dict(question='Prior cohort', queries=[
        dict(years=[2021], sql='SELECT COUNT(*) AS n FROM pitches')])
    _, history['packet_hash'] = materialize(history)
    case['history'] = history
    packets = []
    for variant in ('compact', 'current', 'extended'):
        _, _, instructions, packet, _ = probe.prepare(case, variant, product.Limits().run())
        assert 'PRIVATE_KEY' not in instructions + str(packet)
        packets.append(packet)
    a, b, c = packets
    assert probe.core(a) == probe.core(b) == probe.core(c)
    assert len(json.dumps(a)) < len(json.dumps(b)) < len(json.dumps(c))
    assert 'archived_analyses_not_current' in c
    history['packet_hash'] = 'broken'
    with pytest.raises(ValueError, match='history'):
        probe.prepare(case, 'extended', product.Limits().run())


def test_sql_score_and_margin():
    q = dict(kind='sql', reference=[['A', 2, 5], ['B', 3, 4]])
    assert probe.score(q, {'rows': q['reference'][::-1]})['rows']
    assert not probe.score(q, {'rows': [['A', 2, 5]]})['rows']
    case = dict(kind='check', reference={'margin': 1.333333, 'winner': 'B'})
    assert probe.score(case, dict(decision=dict(margin=1.333))) == {'margin': True, 'winner': False}
    assert not probe.score(case, dict(decision=dict(margin=1.334)))['margin']


def test_subtasks_have_no_external_execution(staged, monkeypatch):
    monkeypatch.setenv('BASEBALL_ARCHIVE', str(staged))
    for key in serving.OFF:
        monkeypatch.setenv(key, '0')

    async def respond(role, prompt, data, schema, run):
        if role == 'semantic_interpreter':
            return schema(intent='inspect', depth='brief', outcome='counts', use_prior_subject=True)
        assert role == 'planner'
        return schema(research=True)
    monkeypatch.setattr(model, 'complete', respond)
    for kind, field in [('reading', 'continued'), ('plan', 'web')]:
        case = dict(kind=kind, question='What about this season?', earlier='Sample',
                    anchors=[dict(quote='this season', evidence='measurement')])
        run = product.Limits().run()
        result = asyncio.run(probe.execute(case, 'current', run))
        assert result['decision'][field] is True
        assert not run.research_rounds and not run.tables


def test_job_guards_and_stop_marker(tmp_path):
    job = dict(experiment='A', variant='single', model='F')
    case = dict(questions=['two', 'turns'])
    ablation.validate_job(job, case)
    for change in (dict(experiment='Z'), dict(variant='bad'), dict(model='production')):
        with pytest.raises(ValueError):
            ablation.validate_job(job | change, case)
    with pytest.raises(SystemExit), ablation.stop_on_exception(tmp_path):
        raise SystemExit('interrupted')
    assert (tmp_path / 'STOP').is_file()


def test_history_restricted_under_current_request(staged, monkeypatch):
    monkeypatch.setenv('BASEBALL_ARCHIVE', str(staged))
    for key in serving.OFF:
        monkeypatch.setenv(key, '0')
    case = dict(question='No Retrosheet. Compare pitch counts.', fields={}, decisions=[], kind='check',
                queries=[dict(years=[2021], sql='SELECT COUNT(*) AS n FROM pitches')])
    tables, case['packet_hash'] = materialize(case)
    case['history'] = dict(question='Other task', packet_hash='other')
    history = {'t0': dict(tables['t0'], version={'retrosheet': True})}
    monkeypatch.setattr(probe, 'materialize', lambda c: (history, 'other') if c == case['history']
                        else (tables, case['packet_hash']))
    with pytest.raises(ValueError, match='history'):
        probe.prepare(case, 'extended', product.Limits().run())
