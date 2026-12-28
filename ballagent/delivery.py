"""A killable request worker: native file I/O and DNS aren't bounded by asyncio alone."""
import asyncio
from datetime import UTC, datetime
from multiprocessing import get_context
from threading import Lock

from .progress import milestone

from .agent import ask, exact, finish
from .archive import archive_root
from .domain import Ranking, Scope
from .runtime import Run, Stop


# Session/server lifetime, fixed collection names only. No durable user state.
_refused_sources: set[str] = set()
_last_pg = None  # server/CLI lifetime; a guarded read outcome, never credentials


def _worker(pipe, request, run, previous):
    if run.product_meter and getattr(run.product_meter, 'selection', None):
        from . import role_settings
        role_settings.activate(run.product_meter.selection)
    # Native tool lanes can report timings concurrently. Never interleave
    # Connection frames; only the parent writes to a browser.
    lock=Lock()
    def send(kind, value):
        with lock:pipe.send((kind,value))
    run.emit = lambda event: send('event',event)
    if run.finish_signal is not None:run.live=lambda value: send('live',value)
    if run.product_meter:run.event('worker_started')
    def packet(text):
        c = run.context
        material=run.assessment
        from .source_http import PROVIDERS
        from .retrosheet import SOURCE
        links=[{'url':p.url,'title':p.title,'local_record':bool(p.knowledge) or p.fetched_from==SOURCE,**({'provider':PROVIDERS[p.fetched_from]} if p.fetched_from in PROVIDERS else {})} for i,p in enumerate(run.passages)
               if material and p.url in text and (f'p{i}' in material.refs or i in material.disputed)]
        return (text,run.memory,run.published,(c.local_material_excluded,c.required_collection,c.publisher_scope,run.required_publishers,c.named_logs,c.exclude_logs,c.publisher_only,c.local_source,c.editorial_decision,c.delivered_proposal),links,run.presentation,run.task.visuals)
    def checkpoint(text):
        with run.timing('assessment_checkpoint'):
            # Store the assessed state at the same instant as the native
            # packet. A later, incomplete extension must not supply its status.
            send('snapshot',packet(text)+(dict(requirements=run.task.terminal_view(run.external_prerequisite),
                open=[(run.task.offset(g),len(g)) for g in run.task.gaps],
                useful=bool(run.assessment and (run.assessment.refs or run.assessment.unreviewed)),
                composed=any(e['event']=='composition' for e in run.events)),))
    run.terminal_snapshot=checkpoint
    try:
        args = {'root': archive_root(), 'run': run}
        answer = exact(request, **args) if isinstance(request,(Scope,Ranking)) else asyncio.run(ask(request, previous=previous, **args))
        if run.product_meter:
            from .continuity import capture
            try:
                capture(run)
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                run.context.editorial_decision = None
                run.event('decision_capture_unavailable')
        send('answer',packet(answer))
    except Exception as exc:
        import traceback
        location=[(frame.name,frame.lineno) for frame in traceback.extract_tb(exc.__traceback__) if '/ballagent/' in frame.filename][-4:]
        run.event('error',kind_name=type(exc).__name__,**({'frames':location} if run.diagnostics else {}))
        pipe.send(('failure','worker_error'))
    finally:
        pipe.close()


def deliver(request: str | Scope | Ranking, run: Run, *, previous=None, cancel=None, progress=None, finish_now=None) -> str:
    global _last_pg
    run.web_closed.update(_refused_sources.copy())
    run.last_pg=_last_pg
    ctx = get_context('spawn')
    reader, writer = ctx.Pipe(duplex=False)
    if progress is not None or finish_now is not None:run.finish_signal=ctx.Event()
    signalled=False
    if run.product_meter:run.event('worker_launch')
    def unpack(packet):
        text,run.memory,run.published,scope,*links = packet
        run.answer_links=links[0] if links else []
        run.presentation=links[1] if len(links)>1 else None
        run.task.visuals=links[2] if len(links)>2 else []
        c = run.context
        c.local_material_excluded,c.required_collection,c.publisher_scope,run.required_publishers = scope[:4]
        c.named_logs = len(scope)>4 and scope[4]
        c.exclude_logs = len(scope)>5 and scope[5]
        c.publisher_only = len(scope)>6 and scope[6]
        c.local_source = scope[7] if len(scope)>7 else None
        c.editorial_decision = scope[8] if len(scope)>8 else None
        c.delivered_proposal = scope[9] if len(scope)>9 else None
        return text
    snapshot=None;interrupted=False
    proc = ctx.Process(target=_worker, args=(writer, request, run, previous), daemon=True)
    try:
        proc.start()
        writer.close()
        while True:
            if cancel is not None and cancel.is_set():raise Stop('cancelled')
            if finish_now is not None and not signalled and finish_now.is_set():
                run.finish_signal.set();signalled=True
            seconds=max(0,run.remaining()-0.25)
            wait=min(seconds,.1) if cancel is not None or finish_now is not None else seconds
            if not reader.poll(wait):
                if wait<seconds:continue
                break
            kind, value = reader.recv()
            # Once received, record a refusal even if its arrival coincided
            # with the watchdog. An incomplete worker is not clearance to retry.
            if kind=='event':
                run.events.append(value)
                if value['event'] in ('db_role','db_error'):
                    _last_pg={'state':'reader verified' if value.get('verified') else 'reader unavailable','utc':datetime.now(UTC).isoformat(timespec='seconds')}
                if value['event'] in ('web_stop','read_stop') and value.get('refused'):
                    _refused_sources.add(value['provider'])
            # Never lose a complete terminal packet or assessed checkpoint
            # to a deadline expiring during the last IPC read.
            if kind=='snapshot':
                snapshot=value
            if kind == 'answer':
                text=unpack(value)
                if run.product_meter:run.event('worker_received')
                return text
            run.remaining()
            if progress is not None:
                if kind=='live':progress(value)
                elif kind=='event' and (message:=milestone(value)):
                    progress({'type':'progress','message':message,
                              'finalizing':value['event']=='role' and value.get('role')=='composer'})
            if kind=='failure':raise Stop('worker_error')
        raise Stop('deadline')
    except (EOFError, Stop, OSError) as exc:
        interrupted=True
        reason = str(exc) if isinstance(exc, Stop) else 'worker_unavailable'
        if reason=='worker_unavailable' and proc.pid is not None:
            proc.join(timeout=.1)
            run.event('worker_lost',exit_code=proc.exitcode)
        if snapshot is not None:
            text=unpack(snapshot)
            state=snapshot[7] if len(snapshot)>7 else {}
            composed=state.get('composed',False)
            run.event('objective_terminal',status='partial' if state.get('useful') or composed else 'unanswered',
                      reason=reason,open=state.get('open',[]),requirements=state.get('requirements',[]))
            run.event('checkpoint_delivered',composed=composed)
            return finish(run,text,reason,'composer checkpoint' if composed else 'assessed fallback')
        run.event('objective_terminal',status='unanswered',reason=reason,open=[],requirements=[])
        return finish(run, 'The request stopped before a verified answer was ready. Try a narrower scope or the offline lookup.', reason, 'fallback')
    finally:
        writer.close(); reader.close()
        run.finish_signal=None
        if proc.pid is not None:
            if proc.is_alive():
                proc.kill()
            proc.join(timeout=1 if interrupted else .1)
            if not proc.is_alive():
                proc.close()
                if interrupted and run.product_meter is not None:
                    from . import product
                    try:
                        product.interrupted(run.id)
                    except Stop:
                        # Every dispatch already holds a durable reservation.
                        # Do not turn cleanup failure into a lost checkpoint
                        # or free the unclassified bounds.
                        run.event('interruption_accounting_unavailable')
        if run.product_meter is not None:
            from . import product
            try:product.record_turn(run)
            except Stop:run.event('turn_metrics_unavailable')  # independent of mandatory wire accounting
