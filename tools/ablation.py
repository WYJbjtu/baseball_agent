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
import shutil
import signal
import threading
from unittest.mock import patch

from ballagent import agent, delivery, model, product, providers, role_settings, serving, stores, telemetry, visual_delivery

MODELS = {'F': 'deepseek-flash', 'P': 'deepseek-v4-pro'}
WORKER = delivery._worker


def dump(value):
    return json.dumps(value, ensure_ascii=False, default=str, separators=(',', ':'))


def check_storage(target):
    # An early warning, not a reservation against concurrent use of the volume.
    if shutil.disk_usage(target).free < 64 * 1024**2:
        raise SystemExit('study paused for low output space')


def save_once(path, value):
    """Publish only complete private receipts. Preserve a failed write for inspection."""
    pending = path.with_name('.' + path.name + '.pending')
    with pending.open('xb') as stream:
        stream.write(value.encode('utf-8'))
        stream.flush()
        os.fsync(stream.fileno())
    os.link(pending, path)  # atomic, never replaces a prior receipt
    pending.unlink()
    sync_directory(path.parent)


def sync_directory(path):
    directory = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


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


def _model(pin):
    name = MODELS.get(pin, pin)
    providers.provider(name)  # no user-selected endpoints or fallback aliases
    return name


def policy(job):
    """Apply only reviewed model/effort pins. Never use a manifest as an environment file."""
    pins = {}
    if job['model'] != 'production':
        pins['BASEBALL_PRODUCT_MODEL'] = _model(job['model'])
    roles = job.get('roles', {})
    if not isinstance(roles, dict) or roles.keys() - role_settings.DEFAULTS.keys():
        raise ValueError('unknown role allocation')
    for role in role_settings.DEFAULTS:
        options = roles.get(role, {})
        if not isinstance(options, dict) or options.keys() - {'model', 'thinking', 'effort'}:
            raise ValueError('unexpected role option')
        if 'model' in options:
            pins['BASEBALL_PRODUCT_MODEL_' + role.upper()] = _model(options['model'])
        thinking = options.get('thinking', job.get('thinking'))
        effort = options.get('effort', job.get('effort'))
        if thinking is not None:
            if thinking not in ('enabled', 'disabled') or thinking == 'disabled' and effort is not None:
                raise ValueError('invalid thinking pin')
            pins['BASEBALL_PRODUCT_THINKING_' + role.upper()] = thinking
            if effort is None:
                effort = 'low'
        elif effort is not None:
            # A DeepSeek effort on a normally direct role must enable reasoning.
            name = pins.get('BASEBALL_PRODUCT_MODEL_' + role.upper(), pins.get('BASEBALL_PRODUCT_MODEL'))
            if name not in providers.OPENAI:
                pins['BASEBALL_PRODUCT_THINKING_' + role.upper()] = 'enabled'
        if effort is not None:
            pins['BASEBALL_PRODUCT_EFFORT_' + role.upper()] = effort
    if 'cap' in job:
        if job['experiment'] != 'E' or type(job['cap']) is not int:
            raise ValueError('Only composition stress tests may change output')
        name = pins.get('BASEBALL_PRODUCT_MODEL_COMPOSER', pins.get('BASEBALL_PRODUCT_MODEL'))
        recovery = 'same' if name in providers.OPENAI else 'direct'
        pins.update(BASEBALL_PRODUCT_OUTPUT_COMPOSER=str(job['cap']), BASEBALL_PRODUCT_RECOVERY_COMPOSER=recovery)
    return patch.dict(os.environ, pins)


def policy_label(job):
    label = '/'.join(str(job[k]) for k in ('variant', 'model', 'thinking', 'effort', 'cap') if k in job)
    if job.get('roles'):
        label += '/' + json.dumps(job['roles'], sort_keys=True, separators=(',', ':'))
    return label


def load(manifest):
    frozen = json.loads(manifest.read_bytes(), object_pairs_hook=model.unique_object)
    payload = (manifest.parent / frozen['panel']).read_bytes()
    if sha256(payload).hexdigest() != frozen['sha256']:
        raise ValueError('panel changed')
    cases = json.loads(payload, object_pairs_hook=model.unique_object)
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


def paused(state):
    # The legacy provider_pause flag describes DeepSeek. Older shared
    # snapshots have no scoped flag, so treat them conservatively.
    if state['provider_pause'] and 'deepseek_paused' not in state:
        return True
    return any(state.get(cfg['provider']+'_paused', False)
               for cfg in role_settings.catalog().values())


def preflight(frozen, cases):
    if any(k.startswith('BASEBALL_PRODUCT_') for k in os.environ):
        raise ValueError('use clean local defaults')
    if frozen.get('processing', 'existing') not in ('existing', 'common', 'research'):
        raise ValueError('invalid processing policy')
    if frozen.get('processing') == 'research':
        if frozen.get('study')!='substitution-v1' or not frozen.get('sources'):
            raise ValueError('explicit research study and sources required')
        os.environ.update(BASEBALL_PRODUCT_PROCESSING='research', BASEBALL_PRODUCT_STUDY=frozen['study'])
    if frozen.get('processing') == 'common':
        if frozen.get('sources') != dict(web=True, index='none', standalone=False):
            raise ValueError('common processing requires the restricted source pin')
        os.environ['BASEBALL_PRODUCT_PROCESSING'] = 'common'
    for key in serving.OFF:
        if os.environ.setdefault(key, '0') != '0':
            raise ValueError('disabled source required')
    if not frozen['jobs']:
        raise ValueError('empty manifest')
    limits = product.Limits.configured()
    state = product.status(limits)
    available = False
    for job in frozen['jobs']:
        validate_job(job, cases[job['case']])
        with policy(job):
            product.credentials()
            if not paused(state):
                available = True
    if not available:
        raise SystemExit('provider paused')
    product.configure_sources()
    if frozen.get('sources', sources()) != sources():
        raise ValueError('source policy changed')
    if providers.research() and frozen['sources']['standalone']:
        from ballagent import deepseek_web
        if not deepseek_web.enabled():
            raise ValueError('standalone research unavailable')
    current = serving.describe(limits.run())
    if (not current.get('seal') or current['seal'] != frozen['seal']
            or current['knowledge_fingerprint'] != frozen['knowledge'] or current['native_search_enabled']):
        raise ValueError('serving mismatch')
    if providers.research():
        if (sorted(current.get('relations',[]))!=sorted(frozen['relations']) or not current['directory_ids']
                or not current['pitch_fields'] or not current.get('retrosheet_dates')):
            raise ValueError('incomplete research environment')
        from ballagent import sandbox
        if sandbox.health()['state']!='verified isolated interpreter':
            raise ValueError('isolated Python unavailable')
    return limits


def validate_job(job, case):
    block = job['experiment']
    variants = {'A': {'seven', 'single', 'split_opening', 'split_review'},
                'B': {'compact', 'current', 'extended'}, 'E': {'current', 'simple', 'bound', 'ordinary'}}
    if block not in variants or job['variant'] not in variants[block]:
        raise ValueError('unknown study treatment')
    if job.get('thinking') not in (None, 'enabled', 'disabled'):
        raise ValueError('invalid reasoning policy')
    if block == 'A':
        qs = case['questions']
        if not isinstance(qs, list) or not qs or not all(isinstance(q, str) and q.strip()
                and q.isprintable() and len(q.encode()) <= 2400 for q in qs):
            raise ValueError('invalid conversation')
        if job['variant'] != 'seven' and (job['model'] not in MODELS or job.get('roles')):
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


class InvestigationStopped(Exception):
    """A claimed conversation cannot continue. Never resume or replay its sends."""


@contextmanager
def isolate(dest, interruptions):
    try:
        yield
    except (InvestigationStopped, model.Stop) as exc:
        if isinstance(exc, model.Stop) and str(exc) != 'product accounting unavailable':
            raise  # Unclassified configuration or accounting failure.
        save_once(dest / 'INTERRUPTED.json', dump(dict(reason=str(exc))))
        interruptions.append(dest.name)
        print('interrupted', dest.name, str(exc), flush=True)


def save_turn(dest, i, result, run, limits):
    metrics = telemetry.summary(run)
    packet = dict(result=result, metrics=metrics, events=run.events)
    try:
        state = product.status(limits, run.id)
    except model.Stop:
        # Preserve the terminal answer under a distinct name. It cannot
        # masquerade as a reconciled receipt. Every next job must pass
        # its own ledger preflight and each dispatch still reserves first.
        save_once(dest / f'{i}.terminal.json', dump(packet))
        raise InvestigationStopped('accounting unavailable') from None
    tools = state['research_tools']
    usage = state['turn']
    save_once(dest / f'{i}.json', dump(dict(**packet, usage=usage, tools=tools)))
    sends = len(metrics['model_sends'])
    print('end', dest.name, i, metrics['latency_ms'], sends, metrics['stop'], flush=True)
    if usage['sends'] < sends:
        raise SystemExit('missing mandatory ledger receipts')
    if (usage['unsettled'] or metrics['model_errors'] or usage['sends'] != sends
            or any(t['state']=='unknown' or t['estimated_micro_usd'] is None for t in tools)):
        raise InvestigationStopped('check unsettled usage')
    if metrics['stop'] in ('worker_unavailable', 'worker_error', 'deadline', 'cancelled'):
        raise InvestigationStopped('worker interrupted')
    if paused(state):
        raise InvestigationStopped('provider paused')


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
    limits = preflight(frozen, cases)
    cancelled = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: cancelled.set())

    def guard():
        check_storage(target)
        if cancelled.is_set() or (target / 'STOP').exists():
            raise SystemExit('study paused')
        return not paused(product.status(limits))

    # Component trials have no delivery worker. Allow an in-flight request to
    # settle after cancellation, but suppress any subsequent model call.
    send = model.complete

    async def controlled(*args, **kwargs):
        if not guard():
            raise model.Stop('provider paused')
        return await send(*args, **kwargs)

    interruptions = []
    for job in frozen['jobs']:
        name = job['name']
        with policy(job):
            if not guard():
                print('unclaimed', name, 'provider paused', flush=True)
                interruptions.append(name)
                continue
        dest = target / name
        dest.mkdir(mode=0o700)  # claim before first send, including crash and interrupted paths
        case = cases[job['case']]
        print('start', name, flush=True)
        history = stores.ConversationStore()
        with stop_on_exception(target), isolate(dest, interruptions), policy(job):
            sync_directory(target)  # persist the claim before any request
            product.credentials()  # load a scoped local file again after restoring the preflight environment
            save_once(dest / 'job.json', dump(dict(job=job, roles=role_settings.catalog(), sources=sources(),
                manifest=sha256(args.manifest.read_bytes()).hexdigest(), refused=sorted(delivery._refused_sources))))
            for i, question in enumerate(case.get('questions', [None])):
                if not guard():
                    raise InvestigationStopped('provider paused')
                run = limits.run()
                run.diagnostics = True
                save_once(dest / f'{i}.id', run.id)
                if job['experiment'] == 'A':
                    with patch.object(delivery, '_worker', partial(worker, treatment=job['variant'], stop=target / 'STOP')):
                        answer = delivery.deliver(question, run, previous=history.get(name),
                                                  progress=lambda _: None, cancel=cancelled)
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
                    try:
                        product.record_turn(run)
                    except model.Stop:
                        run.event('turn_metrics_unavailable')
                save_turn(dest, i, result, run, limits)
                if job['experiment']=='A':
                    history.commit(name, question, run)
    if interruptions:
        raise SystemExit(f'{len(interruptions)} interrupted or unclaimed jobs; inspect before continuing')


if __name__ == '__main__':
    main()
