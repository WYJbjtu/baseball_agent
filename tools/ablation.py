"""Opt-in private study runner. Run as python -m tools.ablation with a reviewed manifest."""
import argparse
import asyncio
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import threading
from unittest.mock import patch

from ballagent import agent, delivery, model, product, role_settings, serving, stores, telemetry, visual_delivery

MODELS = {'F': 'deepseek-flash', 'P': 'deepseek-v4-pro'}
WORKER = delivery._worker


def dump(value):
    return json.dumps(value, ensure_ascii=False, default=str, separators=(',', ':'))


def worker(pipe, question, run, previous, *, treatment, stop):
    """Install the treatment in this spawn child only. Keep the normal delivery watchdog."""
    original = model.complete

    async def observe(role, prompt, data, schema, run):
        if stop.exists():
            raise model.Stop('cancelled')
        # Keep diagnostic shape and user anchors, never envelopes, reasoning or page text.
        allowed = ('question', 'objective', 'requirements', 'reading_not_evidence', 'selected_user_scope',
                   'review_gaps', 'projection_limited', 'previous_attempts', 'requested_graphics',
                   'steps_left', 'admitted_refs', 'resolved_time_windows', 'suggested_output_refs_not_approval')
        run.event('study_view', role=role, contract=schema.__name__, size=len(dump(data).encode()),
                  fields=list(data), anchors={k: data[k] for k in allowed if k in data},
                  available=list(run.tables), visible=[v.get('ref') for v in data.get('analysis_tables', [])])
        return await original(role, prompt, data, schema, run)

    if treatment == 'seven':
        context = patch.object(delivery, 'ask', partial(agent.ask, call=observe))
    else:
        from tools.ablation_single import single_agent
        if treatment not in {'single', 'split_opening', 'split_review'}:
            raise ValueError('unknown architecture')
        context = single_agent(fuse_start=treatment != 'split_opening', fuse_review=treatment != 'split_review')
    with patch.object(model, 'complete', observe), context:
        WORKER(pipe, question, run, previous)


def policy(job):
    if job['model'] == 'production':
        pins = {}
    else:
        pins = {'BASEBALL_PRODUCT_MODEL': MODELS[job['model']]}
    if job.get('thinking'):
        for role in role_settings.DEFAULTS:
            pins['BASEBALL_PRODUCT_THINKING_' + role.upper()] = job['thinking']
            pins['BASEBALL_PRODUCT_EFFORT_' + role.upper()] = 'low'
    if 'cap' in job:
        if job['experiment'] != 'E':
            raise ValueError('Only composition stress tests may change output')
        pins.update(BASEBALL_PRODUCT_OUTPUT_COMPOSER=str(job['cap']), BASEBALL_PRODUCT_RECOVERY_COMPOSER='direct')
    return patch.dict(os.environ, pins)


def load(manifest):
    frozen = json.loads(manifest.read_bytes())
    payload = (manifest.parent / frozen['panel']).read_bytes()
    if sha256(payload).hexdigest() != frozen['sha256']:
        raise ValueError('panel changed')
    cases = json.loads(payload)
    lookup = {case['id']: case for case in cases}
    if len(lookup) != len(cases):
        raise ValueError('duplicate cases')
    names = set()
    for job in frozen['jobs']:
        name = job['name']
        if name in names or not re.fullmatch('[a-zA-Z0-9_-]+', name) or job['case'] not in lookup:
            raise ValueError('invalid job')
        names.add(name)
    return frozen, lookup


def sources():
    return dict(web=os.getenv('BASEBALL_WEB_ENABLED') == '1', index=os.getenv('BASEBALL_SEARCH_INDEX'),
                standalone=os.getenv('BASEBALL_DEEPSEEK_TOOLS') == '1')


def figures(run):
    # Mirror the separate API path for eligible raster attachments. These do
    # not appear in presentation.items. Never export a local-only intermediate.
    from ballagent.artifacts import figure
    memory = run.memory or {}
    result = {}
    for view in memory.get('analytical_focus', {}).get('tables', []):
        tab = memory.get('native_tables', {}).get(view['ref'])
        if view.get('figure') and tab and (meta := figure(tab)):
            if meta != view['figure']:
                raise ValueError('figure receipt mismatch')
            result[meta['sha256']] = tab['png']
    return result


def preflight(frozen):
    if any(k.startswith('BASEBALL_PRODUCT_') for k in os.environ):
        raise ValueError('use clean local defaults')
    for key in serving.OFF:
        if os.environ.setdefault(key, '0') != '0':
            raise ValueError('disabled source required')
    product.credentials()
    if product.status(product.Limits.configured())['provider_pause']:
        raise SystemExit('provider paused')
    product.configure_sources()
    if frozen.get('sources', sources()) != sources():
        raise ValueError('source policy changed')
    limits = product.Limits.configured()
    current = serving.describe(limits.run())
    if (not current.get('seal') or current['seal'] != frozen['seal']
            or current['knowledge_fingerprint'] != frozen['knowledge'] or current['native_search_enabled']):
        raise ValueError('serving mismatch')
    return limits


def validate_job(job, case):
    block = job['experiment']
    variants = {'A': {'seven', 'single', 'split_opening', 'split_review'},
                'B': {'compact', 'current', 'extended'}, 'E': {'current', 'simple', 'bound'}}
    if block not in variants or job['variant'] not in variants[block]:
        raise ValueError('unknown study treatment')
    if job.get('thinking') not in (None, 'enabled', 'disabled'):
        raise ValueError('invalid reasoning policy')
    if block == 'A':
        qs = case['questions']
        if not isinstance(qs, list) or not qs or not all(isinstance(q, str) and q.strip()
                and q.isprintable() and len(q.encode()) <= 2400 for q in qs):
            raise ValueError('invalid conversation')
        if job['variant'] != 'seven' and job['model'] not in MODELS:
            raise ValueError('investigator requires a shared model')
    elif 'questions' in case or not case['question'].strip():
        raise ValueError('expected single fixed task')
    if block == 'B':
        if case['kind'] not in {'sql', 'plan', 'reading', 'check'}:
            raise ValueError('unrecognized task')
        if case['kind'] != 'check' and job['variant'] != 'current':
            raise ValueError('context variants require check packets')
    with policy(job):
        role_settings.catalog()


@contextmanager
def stop_on_exception(target):
    try:
        yield
    except BaseException:
        (target / 'STOP').touch()
        raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--live', action='store_true', required=True)
    args = parser.parse_args()
    target = args.directory
    target.mkdir(mode=0o700, exist_ok=True)
    if target.is_symlink() or target.stat().st_mode & 0o077 or target.stat().st_uid != os.geteuid():
        raise ValueError('private output directory required')
    if (target / 'STOP').exists():
        raise SystemExit('study paused')
    frozen, cases = load(args.manifest)
    for job in frozen['jobs']:
        validate_job(job, cases[job['case']])
    limits = preflight(frozen)
    cancelled = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: cancelled.set())

    def guard():
        if cancelled.is_set() or (target / 'STOP').exists() or product.status(limits)['provider_pause']:
            raise SystemExit('study paused')

    # Component trials have no delivery worker. Allow an in-flight request to
    # settle after cancellation, but suppress any subsequent model call.
    send = model.complete

    async def controlled(*args, **kwargs):
        guard()
        return await send(*args, **kwargs)

    for job in frozen['jobs']:
        guard()
        name = job['name']
        dest = target / name
        dest.mkdir(mode=0o700)  # claim before first send, including crash and interrupted paths
        case = cases[job['case']]
        print('start', name, flush=True)
        history = stores.ConversationStore()
        with stop_on_exception(target), policy(job):
            (dest / 'job.json').write_text(dump(dict(job=job, roles=role_settings.catalog(), sources=sources(),
                manifest=sha256(args.manifest.read_bytes()).hexdigest(), refused=sorted(delivery._refused_sources))))
            for i, question in enumerate(case.get('questions', [None])):
                guard()
                run = limits.run()
                run.diagnostics = True
                (dest / f'{i}.id').write_text(run.id)
                if job['experiment'] == 'A':
                    with patch.object(delivery, '_worker', partial(worker, treatment=job['variant'], stop=target / 'STOP')):
                        answer = delivery.deliver(question, run, previous=history.get(name),
                                                  progress=lambda _: None, cancel=cancelled)
                    history.commit(name, question, run)
                    result = dict(answer=answer, presentation=run.presentation, figures=figures(run),
                                  visuals=visual_delivery.report(run))
                else:
                    try:
                        if job['experiment'] == 'E':
                            from tools.ablation_composition import execute
                            with patch.object(model, 'complete', controlled):
                                result = execute(case, job['variant'], run)
                        else:
                            from tools.ablation_decision import execute
                            with patch.object(model, 'complete', controlled):
                                result = asyncio.run(execute(case, job['variant'], run))
                    except model.Stop as exc:
                        result = dict(error=str(exc))
                    product.record_turn(run)
                metrics = telemetry.summary(run)
                state = product.status(limits, run.id)
                tools = state['research_tools']
                (dest / f'{i}.json').write_text(dump(dict(result=result, metrics=metrics, events=run.events,
                                                         usage=state['turn'], tools=tools)))
                print('end', name, i, metrics['latency_ms'], len(metrics['model_sends']), metrics['stop'], flush=True)
                if (state['turn']['unsettled'] or metrics['model_errors'] or state['provider_pause']
                        or any(t['state'] == 'unknown' or t['estimated_micro_usd'] is None for t in tools)):
                    raise SystemExit('check settlement before any further work')


if __name__ == '__main__':
    main()
