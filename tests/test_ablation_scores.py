"""Synthetic schedules with mixed turns, missing jobs and separate review batches."""
from hashlib import sha256
import json

import pytest

from tools.ablation_scores import blind, continuation_pins, report


def write(path, value):
    data = json.dumps(value).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()


def batch(tmp, arm, missing=False):
    root = tmp / arm
    root.mkdir()
    jobs = [dict(name=arm + str(i), case=i, variant=arm, model='F', experiment=e)
            for i, e in enumerate(('A', 'A', 'E'))]
    panel = write(root / 'cases', [dict(id=0, questions=['one', 'two'], answerable=True),
                                   dict(id=1, questions=['three'], answerable=False), dict(id=2)])
    pin = write(root / 'schedule', dict(panel='cases', sha256=panel, jobs=jobs))
    for i, job in enumerate(jobs):
        if missing and i == 1:
            continue
        folder = root / job['name']
        folder.mkdir()
        write(folder / 'job.json', dict(manifest=pin, job=job))
        presentation = dict(request='trace-id', items=[{'kind': 'chart'}], v=1)
        metrics = dict(model_sends=[dict(thinking='enabled', input_tokens=10, output_tokens=4,
                                         reasoning_tokens=3)], latency_ms=9, python_executions=1)
        answer = 'A claim\n\nEvidence:\nA fact'
        for turn in range(2 if i == 0 and not missing else 1):
            write(folder / f'{turn}.json', dict(metrics=metrics, events=['private trace'],
                  result=dict(answer=answer, presentation=presentation)))
    return root / 'schedule', root


def files(tmp, arm, missing=False):
    dest = tmp / (arm + '-review')
    blind([batch(tmp, arm, missing)], dest)
    return [json.loads((dest / name).read_text()) for name in ('answers.json', 'key.json')]


def test_blind_schedule(tmp_path):
    answers, key = files(tmp_path, 'experimental')
    assert len(key) == len(answers) == 3
    assert not any(word in json.dumps(answers) for word in ('experimental', 'private trace', 'trace-id'))
    assert all(set(x) == {'case', 'id', 'turns'} and x['id'] in key for x in answers)
    by_case = {x['case']: x['turns'] for x in answers}
    assert len(by_case[0]) == 2 and 'Evidence:' in by_case[0][1]['answer']
    assert by_case[2] == [dict(answer='A claim', presentation=dict(v=1, items=[{'kind': 'chart'}]),
                               figures={}, python_executions=1)]
    assert (tmp_path / 'experimental-review' / 'key.json').stat().st_mode & 0o077 == 0


def test_merge_and_denominators(tmp_path):
    _, a = files(tmp_path, 'a')
    _, b = files(tmp_path, 'b', missing=True)
    grades = {uid: dict(score=2 if x['case'] != 1 else 0) for uid, x in a.items()}
    grades.update({uid: 1 for uid, x in b.items() if x['case'] != 1})
    result = report(a | b, grades, answerable={2: True})
    q = result['A']['quality']['b/F']
    assert q['all']['n'] == 2 and q['all']['useful_rate'] == .5 and q['limited'] == 1
    assert q['answerable']['partial'] == 1 and q['answerable']['failure'] == 0
    assert result['E']['quality']['a/F']['all']['thresholds_met']
    pair, = result['A']['pairs']
    assert pair['win'] == pair['tie'] == 1 and pair['loss'] == 0 and pair['n'] == 2
    assert pair['by_case'][0] == {'win': 1}
    ops = result['A']['operations']
    assert ops['b/F']['missing_turns'] == 2
    assert ops['a/F']['input_tokens'] == 30 and ops['a/F']['output_tokens'] == 12
    assert ops['a/F']['reasoning_tokens'] == 9 and ops['a/F']['latency_ms'] == 27
    with pytest.raises(ValueError, match='incomplete'):
        report(a | b, grades | {next(iter(b)): 2})
    with pytest.raises(ValueError, match='invalid grade'):
        report(a | b, {})


def test_unpaired_jobs_and_explicit_repeats(tmp_path):
    _, a = files(tmp_path, 'a')
    _, b = files(tmp_path, 'b')
    b[next(iter(b))]['repeat'] = 2
    result = report(a | b, {uid: 2 for uid in a | b})
    pair, = result['A']['pairs']
    assert pair['left_only'] == pair['right_only'] == pair['n'] == 1
    assert result['E']['quality']['a/F']['answerable']['full_rate'] is None
    with pytest.raises(ValueError, match='duplicate job'):
        report(a | {'another': next(iter(a.values()))}, {uid: 1 for uid in a})


def test_refuse_mismatched_panels_and_unreceipted_turns(tmp_path):
    _, a = files(tmp_path, 'left')
    _, b = files(tmp_path, 'right')
    grade = dict.fromkeys(a | b, 2)
    token = next(iter(b))
    b[token]['split'] = 'dev'
    with pytest.raises(ValueError, match='splits'):
        report(a | b, grade)
    b[token].update(split=None, case_pin='other')
    with pytest.raises(ValueError, match='case definition'):
        report(a | b, grade)
    manifest, data = batch(tmp_path, 'x')
    (data / 'x0' / 'job.json').rename(data / 'unbound')
    with pytest.raises(ValueError, match='receipt'):
        blind([(manifest, data)], tmp_path / 'invalid')


def test_preserve_delivered_figures_only():
    import base64
    from types import SimpleNamespace
    from ballagent.artifacts import figure
    from tools.ablation import figures
    encoded = base64.b64encode(b'0' * 24).decode()
    table = dict(png=encoded)
    view = dict(ref='t0', figure=figure(table))
    state = SimpleNamespace(memory=dict(analytical_focus=dict(tables=[view]), native_tables={'t0': table}))
    assert figures(state) == {view['figure']['sha256']: encoded}
    table['local_only'] = True
    assert figures(state) == {}
    table['local_only'] = False
    view['figure']['sha256'] = 'different'
    with pytest.raises(ValueError, match='receipt'):
        figures(state)


def test_grade_continued_schedule_once(tmp_path):
    original, root = batch(tmp_path, 'a', missing=True)
    plan = json.loads(original.read_bytes())
    job = plan['jobs'][-1]
    next_block = root / 'pending'
    pin = write(next_block, dict(plan, jobs=[job]))
    write(root / 'a2' / 'job.json', dict(manifest=pin, job=job))
    review = tmp_path / 'review'
    with pytest.raises(ValueError, match='match manifest'):
        blind([(original, root)], review)
    blind([(original, root)], review, continuations={original: [next_block]})
    key = json.loads((review / 'key.json').read_bytes())
    assert len(key) == 3 and sum(j['manifest'] == pin for j in key.values()) == 1
    assert sum(j['operations'].get('missing_turns', 0) for j in key.values()) == 2
    write(next_block, dict(plan, jobs=[dict(job, model='P')]))
    with pytest.raises(ValueError, match='continuation job'):
        blind([(original, root)], tmp_path / 'invalid', continuations={original: [next_block]})


@pytest.mark.parametrize('reverse', [False, True])
def test_nested_continuations_require_the_innermost_receipt(tmp_path, reverse):
    original, root = batch(tmp_path, 'a')
    plan = json.loads(original.read_bytes())
    first, second = root / 'first', root / 'second'
    outer = write(first, dict(plan, jobs=plan['jobs'][1:]))
    inner = write(second, dict(plan, jobs=plan['jobs'][2:]))
    jobs = plan['jobs']
    write(root / 'a1' / 'job.json', dict(manifest=outer, job=jobs[1]))
    write(root / 'a2' / 'job.json', dict(manifest=inner, job=jobs[2]))
    blocks = [second, first] if reverse else [first, second]
    review = tmp_path / 'review'
    blind([(original, root)], review, continuations={original: blocks})
    key = json.loads((review / 'key.json').read_bytes())
    assert len(key) == 3
    assert {v['name']: v['manifest'] for v in key.values()} == {
        'a0': sha256(original.read_bytes()).hexdigest(), 'a1': outer, 'a2': inner}
    write(root / 'a2' / 'job.json', dict(manifest=outer, job=jobs[2]))
    with pytest.raises(ValueError, match='match manifest'):
        blind([(original, root)], tmp_path / 'invalid', continuations={original: blocks})


def test_continuation_sets_must_be_disjoint_or_strictly_nested(tmp_path):
    original, root = batch(tmp_path, 'a')
    plan = json.loads(original.read_bytes())
    jobs = plan['jobs']
    first, second = root / 'first', root / 'second'
    outer = write(first, dict(plan, jobs=jobs[:2]))
    sibling = write(second, dict(plan, jobs=jobs[2:]))
    assert continuation_pins(original, plan, [first, second]) == {
        'a0': outer, 'a1': outer, 'a2': sibling}
    for invalid in (jobs, [], jobs[1:], jobs[1::-1], [dict(jobs[0], model='P')]):
        write(second, dict(plan, jobs=invalid))
        with pytest.raises(ValueError, match='continuation job'):
            continuation_pins(original, plan, [first, second])
    write(second, dict(plan, jobs=jobs[:1], processing='common'))
    with pytest.raises(ValueError, match='changed study controls'):
        continuation_pins(original, plan, [first, second])


def test_score_components_and_preserve_missing(tmp_path):
    from tools.ablation_scores import probe_report
    panel = write(tmp_path / 'cases', [dict(id='c', kind='check', reference={'basis': 't0', 'margin': 1.25})])
    jobs = [dict(name=v + str(rep), case='c', variant=v, repeat=rep, model='P', experiment='B',
                 thinking='disabled') for v in ('current', 'compact') for rep in (1, 2)]
    manifest = tmp_path / 'schedule'
    pin = write(manifest, dict(panel='cases', sha256=panel, jobs=jobs))
    for j in jobs[:-1]:
        folder = tmp_path / j['name']
        folder.mkdir()
        write(folder / 'job.json', dict(manifest=pin, job=j))
        record = dict(metrics=dict(model_sends=[]), events=[dict(event='study_packet', core='same')],
                      result=dict(decision=dict(basis='t0', margin=1.25)))
        write(folder / '0.json', record)
    result = probe_report([(manifest, tmp_path)])['check']
    arm = result['arms']['compact/P/disabled']
    assert arm['n'] == 2 and arm['passed'] == 1 and arm['fields']['basis'] == 1
    assert arm['operations']['missing_turns'] == 1
    pair, = result['pairs']
    assert pair['loss'] == 1 and pair['by_case']['c'] == {'loss': 1, 'tie': 1}
    record['events'][0]['core'] = 'other'
    write(folder / '0.json', record)
    with pytest.raises(ValueError, match='core mismatch'):
        probe_report([(manifest, tmp_path)])
