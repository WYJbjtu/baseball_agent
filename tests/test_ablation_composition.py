"""Offline composition controls, real guarded fixture queries and synthetic provider responses."""
from copy import deepcopy

import pytest

from ballagent import model, presentation, product, product_composer, serving
from ballagent.runtime import Stop
from test_foundation import staged
from tools import ablation_composition as study


@pytest.fixture
def packet(staged, monkeypatch):
    monkeypatch.setenv('BASEBALL_ARCHIVE', str(staged))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED', '0')
    for key in serving.OFF:
        monkeypatch.setenv(key, '0')
    case = dict(question='Compare recorded counts by pitch classification.',
                queries=[dict(years=[2021], sql='SELECT pitch_type, COUNT(*) AS n FROM pitches '
                                              'GROUP BY pitch_type ORDER BY pitch_type')],
                reference='PRIVATE_GRADE_KEY')
    tables, case['packet_hash'] = study.materialize(case)
    case['snapshot'] = {k: dict(rows=t['rows'], digest=t['digest']) for k, t in tables.items()}
    return case


def test_equal_evidence_and_checked_compilation(packet, monkeypatch):
    sent = []

    async def respond(role, prompt, data, schema, run):
        assert role == 'composer' and 'PRIVATE_GRADE_KEY' not in prompt + str(data)
        if schema is product_composer.Proofread:
            return schema()
        assert schema is product_composer.Article
        sent.append((prompt, deepcopy(data)))
        return schema(answer='A measured count [1, 88].')

    monkeypatch.setattr(model, 'complete', respond)
    for variant in ('current', 'simple', 'bound'):
        run = product.Limits().run()
        out = study.execute(packet, variant, run)
        assert out['answer'].startswith('A measured count [1].')
        assert 'Evidence:' in out['answer'] and 't0' in out['answer']
        assert run.live is None and run.terminal_snapshot is None
        run.tables['t0']['rows'].clear()  # another run must not inherit this
    (full, a), (short, b), (bound, c) = sent
    assert full.startswith(product_composer.PROMPT) and short == bound
    assert full.partition(presentation.GUIDE)[2] == short.partition(presentation.GUIDE)[2]
    assert a['analysis_tables'] == b['analysis_tables'] == c['analysis_tables']
    assert 'cells_by_row' not in a and 'cells_by_row' not in b
    table, = c['analysis_tables']
    for i, record in enumerate(c['cells_by_row']):
        assert record == dict(ref='t0', citation=1, row=i, names={},
                              cells=dict(zip(table['columns'], table['rows'][i], strict=True)))


def test_typed_names_and_no_extra_rows():
    view = dict(ref='t0', citation=3, columns=['n', 'id'], rows=[[100, 200]], complete=True,
                directory_labels={'100': 'Count collision', '200': 'Player', '300': 'Hidden'})
    native = {'t0': dict(version=dict(dimensions=['id'], identity_columns={'id': 'batter'}))}
    row, = study.bind_rows({'analysis_tables': [view]}, native)
    assert row['names'] == {'id': 'Player'}
    for change in (dict(complete=False), dict(columns=['id', 'id'])):
        with pytest.raises(ValueError):
            study.bind_rows({'analysis_tables': [view | change]}, native)


def test_changed_packet_stops_before_model(packet, monkeypatch):
    monkeypatch.setattr(model, 'complete', lambda *_: pytest.fail('no send permitted'))
    bad = deepcopy(packet)
    bad['snapshot']['t0']['rows'][0][1] += 1
    with pytest.raises(ValueError, match='rows changed'):
        study.execute(bad, 'bound', product.Limits().run())
    with pytest.raises(ValueError, match='fixed evidence'):
        study.execute(dict(packet, packet_hash='x'), 'current', product.Limits().run())
    monkeypatch.setenv('BASEBALL_PG_ENABLED', '1')
    with pytest.raises(ValueError, match='disabled'):
        study.execute(packet, 'simple', product.Limits().run())


@pytest.mark.parametrize('exhausted', [True, False])
def test_only_settled_article_exhaustion_can_recover(packet, monkeypatch, exhausted):
    articles = []

    async def respond(role, prompt, data, schema, run):
        if schema is product_composer.Proofread:
            return schema()
        articles.append(run.recovering_role)
        if exhausted and len(articles) == 1:
            raise model.GenerationExhausted('model_schema_mismatch')
        if not exhausted:
            raise Stop('model_transport_failure')
        assert 'presentation_options_not_evidence' not in data
        return schema(answer='Recovered result [1].')

    monkeypatch.setattr(model, 'complete', respond)
    run = product.Limits().run()
    out = study.execute(packet, 'current', run)
    assert run.recovering_role is None
    assert articles == ([None, 'composer'] if exhausted else [None])
    assert ('Recovered result' in out['answer']) == exhausted
    assert sum(e['event'] == 'generation_recovery' for e in run.events) == int(exhausted)
