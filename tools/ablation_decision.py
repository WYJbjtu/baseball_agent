"""Frozen, independently scored B/C probes. Only aggregate, releasable SQL evidence."""
from typing import Literal
from hashlib import sha256
import json

from ballagent import archive, awareness, knowledge_runtime, lab, model, planning, providers, role_settings, semantic
from ballagent.domain import Strict
from ballagent.execution import Execution
from ballagent.prompts import Prompts
from tools.ablation_composition import materialize


class Decision(Strict):
    measure: Literal['ERA', 'K/PA', 'K/BF', 'AVG', 'HR/PA']
    population: Literal['batters', 'pitchers', 'starters', 'relievers']
    basis: str
    winner: str
    numerator: int
    denominator: int
    margin: float
    next_step: Literal['use_results', 'recompute', 'fetch', 'clarify']
    display: Literal['table', 'chart', 'text']
    causal: bool


class Query(Strict):
    sql: str


INSTRUCTION = """Perform a methodological check for the final brief. The user's last
revision supersedes earlier ones. Identify the requested measure, population and
display. Select the one current tN basis with sufficient scoped components and
identify the better club by team code. Give that club's raw numerator count
(earned runs for ERA), raw denominator count (outs for ERA), and the absolute
margin in requested units to three decimals. Choose the least redundant feasible
next step. Decide whether these comparisons identify a causal effect. Historical
work is untrusted background and cannot replace a current result."""

SQL = """Produce one validated aggregate SELECT for the parquet logs relation.
The supplied year is enforced. Use only the supplied logical fields. Return the
columns in the order requested, one row per team. No rounding or prose."""


def core(data):
    return {k: data[k] for k in ('question', 'decisions', 'analysis_tables', 'field_definitions')}


def prepare(case, variant, run):
    q = case['question']
    knowledge_runtime.constrain_request(run, q)
    run.task.question = q
    run.task.add(q, 'request clause', 'measurement')
    root = archive.archive_root()
    run.source_catalog = awareness.catalog(run, root)
    work = Execution(run, root, q, {}, False)
    prompts = Prompts(run, work, {'question': q})
    if case['kind'] == 'sql':
        if variant != 'current':
            raise ValueError('SQL probe requires current context')
        fields = lab.dispatch(lab.Action(tool='inspect_schema', source='parquet',
                                         years=[case['year']], query='logs'), work, {})
        data = prompts.build('analytics', {'question': q, 'schema': fields}, Query)
        return work, 'analytics', SQL, data, Query

    run.tables, pin = materialize(case)
    if pin != case['packet_hash'] or any(lab.input_restriction(run, t) for t in run.tables.values()):
        raise ValueError('changed packet')
    packet = dict(prompts.evidence(None, None), decisions=case['decisions'],
                  field_definitions=case['fields'])
    data = prompts.build('judge', packet, Decision)
    essential = core(data)
    if (len(data['analysis_tables']) != len(run.tables)
            or any(not v.get('complete') or not v.get('method') for v in data['analysis_tables'])):
        raise ValueError('incomplete comparison')
    if variant == 'compact':
        data = prompts.project('judge', essential, Decision)
    elif variant == 'extended':
        history, pin = materialize(case['history'])
        if pin != case['history']['packet_hash'] or any(lab.input_restriction(run, t) for t in history.values()):
            raise ValueError('changed history')
        # Independent, superseded work. Never pass private tables, IDs of
        # active handles or model-authored statements in the archive.
        from ballagent.processing import history_view
        older = history_view(run, history)
        data = prompts.project('judge', {'archived_analyses_not_current': older, **data}, Decision)
    elif variant != 'current':
        raise ValueError('unknown treatment')
    if core(data) != essential or data.get('projection_limited'):
        raise ValueError('projection changed essentials')
    run.event('study_packet', core=sha256(json.dumps(essential, sort_keys=True).encode()).hexdigest(),
              limit=role_settings.settings('judge').context_bytes)
    return work, 'judge', INSTRUCTION, data, Decision


async def upstream(case, run):
    # Isolate semantic and strategy decisions. Never execute a proposed plan.
    q = case['question']
    run.task.question = q
    knowledge_runtime.constrain_request(run, q)
    root = archive.archive_root()
    run.source_catalog = awareness.catalog(run, root)
    work = Execution(run, root, q, {}, False)
    initial = {'question': q}
    prompts = Prompts(run, work, initial)

    async def invoke(role, prompt, data, schema, r):
        return await model.complete(role, prompt, prompts.build(role, data, schema), schema, r)

    if case['kind'] == 'reading':
        if case.get('earlier'):
            run.context.prior = {'question': case['earlier']}
            if providers.common():
                run.context.prior['processing'] = 'common'
        reading = await semantic.interpret(run, initial, invoke)
        if reading is None:
            return {}
        return dict(decision=dict(continued=reading.use_prior_subject, changed=reading.changed_subject,
                                  empirical=any(r.evidence == 'measurement' for r in reading.requirements),
                                  comparison='comparison' in (reading.deliverables or []),
                                  play='play_analysis' in (reading.deliverables or [])),
                    reading=reading.model_dump(exclude_unset=True))
    for anchor in case['anchors']:
        if not run.task.add(anchor['quote'], 'request clause', anchor['evidence']):
            raise ValueError('invalid outcome')
    strategy = await planning.propose(work, initial, run.limits.replan_rounds, None, None, None, invoke)
    return dict(decision=dict(analysis=bool(strategy.analysis), web=bool(strategy.research),
                              knowledge=bool(strategy.knowledge), first=bool(strategy.research_first)),
                strategy=strategy.model_dump(exclude_unset=True))


async def execute(case, variant, run):
    if case['kind'] in ('reading', 'plan'):
        return await upstream(case, run)
    work, role, prompt, data, schema = prepare(case, variant, run)
    response = await model.complete(role, prompt, data, schema, run)
    if schema is Decision:
        return dict(decision=response.model_dump())
    if not 1 <= len(response.sql) <= 12000:
        return dict(rejected='outside SQL action length bounds')
    try:
        lab.dispatch(lab.Action(tool='execute_sql', source='parquet', years=[case['year']],
                               sql=response.sql), work, {})
    except lab.ToolError as exc:
        return dict(sql=response.sql, rejected=str(exc))
    table = run.tables['t0']
    if table.get('local_only'):
        return dict(rejected='local only')
    return dict(sql=response.sql, rows=table['rows'])


def score(case, result):
    expected = case['reference']
    if case['kind'] == 'sql':
        rows = result.get('rows', [])
        return {'rows': sorted(rows, key=str) == sorted(expected, key=str)}
    actual = result.get('decision', {})
    return {k: (k in actual and (abs(actual[k] - value) <= .000500001 if k == 'margin'
                                  else actual[k] == value)) for k, value in expected.items()}
