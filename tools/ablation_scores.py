"""Private, offline A/E blinding and paired counts.

blind([(manifest, result_directory), ...], new_directory) produces answers.json
and key.json. Only the first file goes to the grader, alongside the independent
rubric. Keep both files private. Use report(key, grades) after locking grades.
One grade per job including all turns. Use 2 for full, 1 for useful partial,
0 otherwise. Keep development and held-out reports separate.
"""
import base64
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from random import SystemRandom
from uuid import uuid4

from tools.ablation import load, policy_label


def _operations(record):
    metrics = record['metrics']
    sends = metrics['model_sends']
    tools = record.get('tools', [])
    totals = Counter({k: metrics.get(k, 0) for k in (
        'latency_ms', 'sql_executions', 'python_executions', 'replans', 'assessment_count',
        'generation_recoveries', 'schema_errors', 'model_errors', 'unpriced_sends',
        'estimated_model_nano_usd')})
    totals.update(
        observed_turns=1, model_sends=len(sends),
        extra_assessments=max(0, totals['assessment_count'] - 1),
        unreported_usage=sum('input_tokens' not in s or 'output_tokens' not in s for s in sends),
        unreported_reasoning=sum((s.get('thinking') == 'enabled' or s.get('provider') == 'openai') and 'reasoning_tokens' not in s for s in sends),
        source_tools=len(tools),
        unpriced_tools=sum(t.get('estimated_micro_usd') is None for t in tools),
        estimated_tools_micro_usd=sum(t.get('estimated_micro_usd') or 0 for t in tools))
    for field in ('input_tokens', 'output_tokens', 'reasoning_tokens'):
        totals[field] = sum(s.get(field) or 0 for s in sends)
    usage = record.get('usage')
    totals['ledger_missing'] = int(usage is None)
    if usage is not None:
        totals['ledger_mismatch'] = int(bool(usage['unsettled']) or usage['sends'] != len(sends)
                                        or any(usage[k] != totals[k] for k in ('input_tokens', 'output_tokens')))
    totals['setup_ms'] = metrics.get('timeline', {}).get('stage_ms', {}).get('packet_setup', 0)
    return totals


def _item(folder, job, case):
    turns = []
    ops = Counter()
    for index in range(len(case.get('questions', [None]))):
        path = folder / f'{index}.json'
        if not path.exists():
            ops['missing_turns'] += 1
            turns.append(dict(answer=None, presentation=None, python_executions=None))
            continue
        record = json.loads(path.read_bytes())
        result = record['result']
        ops.update(_operations(record))
        answer = result.get('answer', '')
        if job['experiment'] == 'E':
            answer = answer.partition('\n\nEvidence:\n')[0]
        if not answer.strip():
            ops['empty_answers'] += 1
        packet = result.get('presentation')
        if packet is not None:
            packet = {k: packet[k] for k in ('v', 'items') if k in packet}
        for digest, encoded in result.get('figures', {}).items():
            if sha256(base64.b64decode(encoded, validate=True)).hexdigest() != digest:
                raise ValueError('figure digest mismatch')
        turns.append(dict(answer=answer, presentation=packet, figures=result.get('figures', {}),
                          python_executions=record['metrics'].get('python_executions', 0)))
    if not turns:
        raise ValueError('empty conversation')
    return turns, ops


def continuation_pins(manifest, frozen, subsets):
    """Bind each job to the smallest unchanged continuation containing it."""
    expected = {job['name']: job for job in frozen['jobs']}
    blocks = {}
    for path in subsets:
        path = Path(path)
        subset, _ = load(path)
        if dict(subset, jobs=[]) != dict(frozen, jobs=[]):
            raise ValueError('changed study controls')
        names = frozenset(job['name'] for job in subset['jobs'])
        if (not names or not names < expected.keys() or names in blocks
                or any(expected.get(job['name']) != job for job in subset['jobs'])):
            raise ValueError('changed or duplicate continuation job')
        if any(names & other and not (names < other or other < names) for other in blocks):
            raise ValueError('partially overlapping continuation jobs')
        blocks[names] = sha256(path.read_bytes()).hexdigest()
    # After another pause, only unclaimed jobs can move to a child block.
    # Require its exact receipt pin even if the caller listed it first.
    bindings = {}
    for names in sorted(blocks, key=len, reverse=True):
        bindings.update(dict.fromkeys(names, blocks[names]))
    return bindings


def blind(sources, directory, *, continuations=None):
    """Enumerate the frozen schedule, including missing results. Do not glob receipts."""
    continuations = {Path(k): v for k, v in (continuations or {}).items()}
    answers, key = [], {}
    seen = set()
    for manifest, results in sources:
        manifest = Path(manifest)
        frozen, cases = load(manifest)
        pin = sha256(manifest.read_bytes()).hexdigest()
        bindings = continuation_pins(manifest, frozen, continuations.get(manifest, ()))
        for job in frozen['jobs']:
            if job['experiment'] not in ('A', 'E'):
                continue
            name = job['name']
            if (pin, name) in seen:
                raise ValueError('duplicate scheduled job')
            seen.add((pin, name))
            folder = Path(results) / name
            receipt = folder / 'job.json'
            if receipt.exists():
                saved = json.loads(receipt.read_bytes())
                if saved['manifest'] != bindings.get(name, pin) or saved['job'] != job:
                    raise ValueError('job does not match manifest')
            case = cases[job['case']]
            turns, ops = _item(folder, job, case)
            if ops['observed_turns'] and not receipt.exists():
                raise ValueError('missing job receipt')
            token = uuid4().hex
            answers.append(dict(id=token, case=job['case'], turns=turns))
            arm = policy_label(job)
            key[token] = dict(manifest=bindings.get(name, pin), name=name, experiment=job['experiment'], case=job['case'],
                              answerable=case.get('answerable'), arm=job.get('arm', arm),
                              case_pin=sha256(json.dumps(case, sort_keys=True).encode()).hexdigest(),
                              split=case.get('split'), policy=arm,
                              repeat=job.get('repeat', job.get('rep')), operations=ops)
    if not answers:
        raise ValueError('no A/E jobs')
    SystemRandom().shuffle(answers)
    directory = Path(directory)
    directory.mkdir(mode=0o700)
    for filename, data in [('key.json', key), ('answers.json', answers)]:
        path = directory / filename
        with path.open('x', encoding='utf8') as f:
            path.chmod(0o600)
            json.dump(data, f, ensure_ascii=False, indent=2)


def _rates(values):
    counts = Counter(values)
    n = sum(counts.values())
    useful = counts[1] + counts[2]
    return dict(n=n, full=counts[2], partial=counts[1], failure=counts[0], useful=useful,
                full_rate=counts[2] / n if n else None, useful_rate=useful / n if n else None,
                thresholds_met=(5 * counts[2] >= 4 * n and 10 * useful >= 9 * n) if n else None)


def _pairs(left, right):
    common = left.keys() & right.keys()
    by_case = defaultdict(Counter)
    overall = Counter(win=0, loss=0, tie=0)
    for cell in common:
        delta = left[cell] - right[cell]
        result = 'win' if delta > 0 else 'loss' if delta < 0 else 'tie'
        overall[result] += 1
        by_case[cell[0]][result] += 1
    return dict(overall, n=len(common), left_only=len(left) - len(common),
                right_only=len(right) - len(common), by_case=dict(sorted(by_case.items())))


def report(key, grades, *, answerable=None):
    """Combine disjoint batch keys before scoring. Pair repeats by explicit ID,
    otherwise by occurrence in schedule order. W/L/T are from the left arm.
    Missing jobs score zero. Require an explicit grade for every observed job.
    Unreported usage stays flagged and is not imputed from reserved bounds.
    """
    if grades.keys() - key.keys():
        raise ValueError('unknown blind ID')
    seen, order = set(), Counter()
    scores = defaultdict(lambda: defaultdict(dict))
    availability, pins, splits, policies = {}, {}, {}, {}
    operations = defaultdict(Counter)
    for token, job in key.items():
        identity = (job['manifest'], job['name'])
        if identity in seen:
            raise ValueError('duplicate job across batches')
        seen.add(identity)
        experiment, arm, case = job['experiment'], job['arm'], job['case']
        if splits.setdefault(experiment, job['split']) != job['split']:
            raise ValueError('separate reports required for different splits')
        if pins.setdefault((experiment, case), job['case_pin']) != job['case_pin']:
            raise ValueError('inconsistent case definition')
        if policies.setdefault((experiment, arm), job['policy']) != job['policy']:
            raise ValueError('inconsistent arm policy')
        group = (experiment, arm, case)
        order[group] += 1
        repeat = job['repeat'] if job['repeat'] is not None else order[group]
        cell = (case, repeat)
        rows = scores[experiment][arm]
        if cell in rows:
            raise ValueError('duplicate paired cell')
        eligible = (answerable or {}).get(case, job['answerable'])
        if eligible is not None and type(eligible) is not bool:
            raise ValueError('answerable must be boolean or unknown')
        if availability.setdefault((experiment, case), eligible) != eligible:
            raise ValueError('inconsistent answerability')
        ops = job['operations']
        operations[experiment, arm].update(ops)
        absent = ops.get('observed_turns', 0) == ops.get('empty_answers', 0)
        grade = grades.get(token, 0 if absent else None)
        if isinstance(grade, dict):
            grade = grade.get('score')
        if type(grade) is not int or grade not in (0, 1, 2):
            raise ValueError('missing or invalid grade for ' + token)
        if (absent and grade) or ((ops.get('missing_turns') or ops.get('empty_answers')) and grade == 2):
            raise ValueError('incomplete job cannot receive this grade')
        rows[cell] = grade

    result = {}
    for experiment, arms in scores.items():
        quality, pairs = {}, []
        for arm, rows in arms.items():
            eligible = [s for (case, _), s in rows.items() if availability[experiment, case] is True]
            unknown = sum(availability[experiment, case] is None for case, _ in rows)
            quality[arm] = dict(all=_rates(rows.values()), answerable=_rates(eligible),
                                unknown_answerability=unknown, limited=len(rows) - len(eligible) - unknown)
        for left, right in combinations(sorted(arms), 2):
            pairs.append(dict(left=left, right=right, **_pairs(arms[left], arms[right])))
        result[experiment] = dict(quality=quality, pairs=pairs,
                                  operations={arm: dict(operations[experiment, arm]) for arm in arms})
    return result


def probe_report(sources, *, continuations=None):
    """Score B/C by kind. Supply one split and packet definition per case.
    Evaluate a representation-changing follow-up separately. A missing decision
    fails every required field. An invalid receipt is an audit error.
    """
    from tools.ablation_decision import score

    rows = defaultdict(lambda: defaultdict(dict))
    totals = defaultdict(Counter)
    ops = defaultdict(Counter)
    splits, cases, cores = set(), {}, {}
    continuations = {Path(k): v for k, v in (continuations or {}).items()}
    for manifest, results in sources:
        manifest = Path(manifest)
        schedule, lookup = load(manifest)
        pin = sha256(manifest.read_bytes()).hexdigest()
        bindings = continuation_pins(manifest, schedule, continuations.get(manifest, ()))
        for job in schedule['jobs']:
            if job['experiment'] != 'B':
                continue
            case = lookup[job['case']]
            kind = case['kind']
            splits.add(case.get('split'))
            if len(splits) > 1 or cases.setdefault(case['id'], case) != case:
                raise ValueError('changed split or case')
            if not case['reference']:
                raise ValueError('empty reference')
            arm = policy_label(job)
            cell = (case['id'], job['repeat'])
            if cell in rows[kind][arm]:
                raise ValueError('duplicate paired cell')
            folder = Path(results) / job['name']
            record, receipt = folder / '0.json', folder / 'job.json'
            if record.exists() or receipt.exists():
                if not receipt.is_file():
                    raise ValueError('missing receipt')
                saved = json.loads(receipt.read_bytes())
                if saved['manifest'] != bindings.get(job['name'],pin) or saved['job'] != job:
                    raise ValueError('changed job')
            if record.exists():
                entry = json.loads(record.read_bytes())
                ops[kind, arm].update(_operations(entry))
                result = entry['result']
                if kind == 'check':
                    digests = [e['core'] for e in entry['events'] if e['event'] == 'study_packet']
                    if len(digests) != 1 or cores.setdefault(case['id'], digests[0]) != digests[0]:
                        raise ValueError('comparison core mismatch')
            else:
                ops[kind, arm]['missing_turns'] += 1
                result = {}
            fields = score(case, result)
            totals[kind, arm].update(fields)
            rows[kind][arm][cell] = int(all(fields.values()))
    return {kind: dict(
        arms={arm: dict(n=len(cells), passed=sum(cells.values()), fields=dict(totals[kind, arm]),
                        operations=dict(ops[kind, arm])) for arm, cells in arms.items()},
        pairs=[dict(left=a, right=b, **_pairs(arms[a], arms[b])) for a, b in combinations(sorted(arms), 2)]
    ) for kind, arms in rows.items()}
