"""Operator-only, single-process loopback API. No client-supplied evidence or history."""
import asyncio
import json
import sys
import re
from collections import deque
from contextlib import asynccontextmanager, suppress
from importlib.resources import files
import os
import secrets
from typing import Literal
from time import monotonic
from threading import Event
from urllib.parse import urlsplit

from pydantic import Field, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from . import archive, awareness, credits, delivery, model_errors, pg, product, serving, telemetry
from .domain import Ranking, Scope, Strict
from . import providers, role_settings, interactive
from .runtime import Run, Stop
from .stores import ConversationStore

HOST = '127.0.0.1:8765'
SECURITY = {'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
            'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"}


class Message(Strict):
    profile: Literal['Light','Standard','Expert'] = 'Standard'
    effort: Literal['Low','Medium','High'] = 'Medium'
    question: str = Field(min_length=1,max_length=2400)
    thread: str | None = Field(default=None,min_length=32,max_length=32,pattern=r'^[A-Za-z0-9_-]+$')


class FinishRequest(Strict):
    thread: str = Field(min_length=32,max_length=32,pattern=r'^[A-Za-z0-9_-]+$')
    request: str = Field(min_length=32,max_length=32,pattern=r'^[0-9a-f]+$')


def local(request):
    origins=request.headers.getlist('origin')
    return (request.client and request.client.host=='127.0.0.1' and request.headers.getlist('host')==[HOST]
            and (origins==['http://'+HOST] or not origins and request.method in ('GET','HEAD'))
            and request.headers.getlist('sec-fetch-site') in ([],['same-origin'],['none']))


def response(data, status=200):
    return JSONResponse(data,status_code=status,headers=SECURITY)


def activity(run):
    """Summarize completed work only. Never expose private prompts or a worker trace."""
    roles={}
    for event in run.events:
        if event['event']=='model_usage':
            role=event['role']; roles[role]=roles.get(role,0)+1
    wire=[{'host':e['provider'],'stage':e['stage'],'status':e['status']} for e in run.events if e['event']=='web_status']
    rounds=sum(e['event']=='research_round' for e in run.events)
    tables=[{k:e[k] for k in ('ref','source','rows','inputs','figure','local_only') if k in e} for e in run.events if e['event']=='analysis_result']
    provider=sum(e.get('artifact_type')=='provider excerpt' for e in run.events)
    # Fixed fields only: no diagnostics, private methods, queries or model messages.
    trace=[]
    send=None
    for e in run.events:
        if e['event']=='model_send':send=e
        if failure:=model_errors.diagnostic(e):
            item=dict(event='model_failure',ms=e['ms'],role=e['role'],**failure)
            if send and send['role']==e['role']:
                item.update(provider=send.get('provider','deepseek'),model=send['model'])
            trace.append(item)
            continue
        if e['event'] in ('inspection_reduced','inspection_omitted','research_projection_omitted',
                          'model_capacity_stop','evidence_paged','visual_skipped'):
            # A context or display limit does not change access to the native evidence.
            item={k:e[k] for k in ('ms','event','role') if k in e}
            item['stage']='presentation' if e['event']=='visual_skipped' else 'context capacity'
            trace.append(item)
            continue
        if e['event'] not in ('analytics_tool','analysis_result','result_unregistered','model_send','model_usage','model_completion','generation_recovery',
                              'model_end','web_end','research_tool','tool_request','assistance_delegated','phase_deadline',
                              'acquisition_stop','assessment','composition'):continue
        item={k:e[k] for k in ('ms','event','role','tool','ref','operation','stage','latency_ms','model','input_tokens','output_tokens',
                               'reasoning_tokens','cache_hit_tokens','ordinary_input_tokens','cache_write_tokens',
                               'finish_reason','reasoning_only','mode','caller','target') if k in e}
        if e['event']=='result_unregistered':item['remedy']=e['remedy']
        if e['event']=='analysis_result' and e.get('local_only'):
            item['access']='local only'
            if e.get('local_reason'):item['reason']=e['local_reason']
        if e['event']=='model_send':
            params=e.get('parameters',{})
            item.update(provider=e.get('provider'),effort=params.get('reasoning',{}).get('effort')
                        or params.get('reasoning_effort') or params.get('thinking',{}).get('type'))
        if e['event']=='model_send' and e.get('images'):item['figures']=[v['ref'] for v in e['images']]
        trace.append(item)
    metrics={}
    if run.limits and run.limits.profile=='local' and trace:
        metrics=telemetry.summary(run)
        metrics.pop('model_sends')  # details in the private ledger; public trace below
    from .research_inspector import project
    from .visual_delivery import report
    inspector=project(run)
    visuals=report(run) if run.product_meter else None
    return {'completed_model_calls':roles,**({'visuals':visuals} if visuals else {}),**({'research_inspector':inspector} if inspector else {}),**({'metrics':metrics} if metrics else {}),**({'trace':trace} if trace and run.product_meter else {}), **({'research_rounds':rounds} if rounds else {}),
            **({'analytical_results':tables,'figures_generated':sum(bool(t.get('figure')) for t in tables),
                'tables_delivered':len((run.memory or {}).get('analytical_focus',{}).get('tables',[]))} if tables else {}),
            **({'provider_excerpts':provider} if provider else {}),
            'observed_rows':sum(e['event']=='result' for e in run.events),
            'acquired_passages':sum(e['event']=='artifact' and e.get('ref','').startswith('p') for e in run.events),
            'assessments':sum(e['event']=='assessment' for e in run.events),
            **({'searches':sum(e['event']=='candidates' for e in run.events),
                'originals_selected':sum(e['event']=='document_selected' and not e['cached'] for e in run.events),
                'provider_selected':sum(e['event']=='provider_selected' for e in run.events),
                'fetch_requests':sum(e['event']=='web_send' and e['stage']=='provider_fetch' for e in run.events),
                'provider_bodies':sum(e['event']=='document_available' and e['representation'] in ('DeepSeek Search content','DeepSeek Search page content','DeepSeek Fetch Markdown') for e in run.events),
                'index_hits':sum(e['hits'] for e in run.events if e['event']=='discovery_filter'),
                'eligible_hits':sum(e['eligible'] for e in run.events if e['event']=='discovery_filter'),
                'source_http':wire} if wire or any(e['event']=='native_search' for e in run.events) else {})}


def citations(run, text):
    # Native printed evidence; conversation retention need not keep every cited document.
    links = []
    for p in run.answer_links or (run.memory or {}).get('citations',[]):
        url = p['url']
        parsed = urlsplit(url)
        if parsed.scheme=='https' and parsed.netloc==parsed.hostname and url in text:
            link = {'title':p['title'],'url':url,'local_record':p.get('local_record',bool(p.get('knowledge')))}
            if p.get('provider'):link['provider']=p['provider']
            if link not in links: links.append(link)
    return links


def desk_request(req):
    # This marker is public, not a secret. A foreign browser origin cannot send it
    # without a successful CORS preflight. We implement no CORS grants.
    return local(req) and req.headers.getlist('x-baseball-desk')==['1']


def create_app(*, limits=None, archive_only=False, pg_inventory=None, maintain_addresses=False, preview=False):
    # All access below is on one event loop; only isolated delivery is sent to a thread.
    busy = set(); threads = ConversationStore(busy=busy); launches = deque()
    active = {}  # (HttpOnly owner, thread, request) -> finish signal, never a history API

    limits = limits or product.Limits.configured()

    def selectable():
        return limits.profile=='local' and not (preview or archive_only or role_settings.operator_pinned())

    def configured():
        if preview or archive_only:return False
        if product.configured():return True
        if selectable() and providers.shared():
            try:return bool(product.openai_key())
            except Stop:pass
        return False

    def client_usage(accounting):
        if selectable() and accounting and 'interactive' in accounting:
            minimum = {profile: interactive.deepseek_minimum(role_settings.snapshot(profile).view()['roles'])
                       for profile in ('Light', 'Standard')}
            return {**accounting, 'minimum_nano': {**minimum, 'Expert': interactive.OPENAI_MINIMUM}}
        if not accounting or limits.profile=='local':return accounting
        # Anonymous demo visitors need their turn's usage, not a shared ledger
        # or the timing/disposition of someone else's model request.
        if not accounting.get('turn'):return {'turn':None}
        return {k:accounting[k] for k in ('turn','tool_calls','research_tools') if k in accounting}

    async def product_status(req):
        if not desk_request(req):return response({'error':'same-origin loopback desk required'},403)
        try:
            accounting = await asyncio.to_thread(product.status,limits) if configured() else None
            run=limits.run() if configured() else Run()
            run.web_closed.update(delivery._refused_sources.copy());run.last_pg=delivery._last_pg
            catalog=await asyncio.to_thread(awareness.catalog,run,archive.archive_root(),accounting=accounting,operator_pg=pg_inventory if limits.profile=='local' else None)
            if 'shared_knowledge' not in catalog:catalog['shared_knowledge']=await asyncio.to_thread(awareness.processor_coverage)
            routes=catalog.get('web',{}).get('routes',[])
            if limits.profile=='local':
                try:catalog['serving']=await asyncio.to_thread(serving.describe,run)
                except (OSError,ValueError,KeyError,TypeError,Stop):
                    return response({'error':'serving inventory unavailable; verify the selected edition'},503)
            if limits.profile=='cloud':
                catalog.pop('llm',None)
                catalog['postgres']={'state':'available' if (pg_inventory or {}).get('state')=='reader verified' else 'not verified'}
                if 'web' in catalog:catalog['web']={k:catalog['web'][k] for k in ('index','publisher_origins','wiki','crossref')}
            return response({'model_configured':configured(), 'selectable':selectable(), 'accounting':client_usage(accounting), 'web_routes':routes,'capabilities':catalog,
                             'knowledge':catalog.get('shared_knowledge',{}).get('state')=='readable',
                             **({'active_requests':len(busy)} if limits.profile=='local' else {})})
        except (OSError,Stop):
            return response({'error':'product accounting unavailable'},503)

    async def artifact(req):
        if not desk_request(req):return response({'error':'same-origin loopback desk required'},403)
        params=req.query_params;key=(req.cookies.get('desk_session',''),params.get('thread',''))
        ref=params.get('ref','')
        t=threads.artifact(key,params.get('request'),ref);off=params.get('offset','0')
        if not t or t.get('local_only'):return response({'error':'artifact unavailable'},404)
        if not re.fullmatch(r'[0-9]{1,4}',off):return response({'error':'invalid offset'},422)
        notices=credits.notices([t])
        if params.get('format')=='png':
            if not t.get('png'):return response({'error':'no figure in artifact'},404)
            import base64
            # Preserve the original verified bytes. The browser separately
            # captions the detached Download PNG version.
            headers=SECURITY | ({'Data-Credits':' '.join(notices.values())} if notices else {})
            return Response(base64.b64decode(t['png']),media_type='image/png',headers=headers)
        start=int(off)
        from .artifacts import figure
        return response({k:t[k] for k in ('columns','source','years','inputs','code','version','digest')}|
                        ({'data_credits':notices} if notices else {})|
                        ({'figure':figure(t)} if t.get('png') else {})|
                        {'ref':ref,'offset':start,'total_rows':len(t['rows']),'rows':t['rows'][start:start+100]}|
                        ({'executed':t['executed']} if limits.profile=='local' else {}))

    async def command(req: Request):
        if not desk_request(req):return response({'error':'same-origin loopback desk required'},403)
        if req.headers.get('content-type','').split(';')[0].lower()!='application/json':
            return response({'error':'JSON required'},415)
        length=req.headers.get('content-length','')
        if not length.isascii() or not length.isdecimal() or len(length)>4 or not 1<=int(length)<=4096:
            return response({'error':'expected 1 to 4096 bytes'},413)
        try:
            async with asyncio.timeout(3):
                raw=bytearray()
                async for part in req.stream():
                    if len(raw)+len(part)>int(length):
                        return response({'error':'body too large'},413)
                    raw.extend(part)
            if len(raw)!=int(length):
                return response({'error':'incomplete body'},400)
            if req.url.path=='/api/finish':
                target=FinishRequest.model_validate_json(raw)
                signal=active.get((req.cookies.get('desk_session',''),target.thread,target.request))
                if signal is None:return response({'error':'active turn not found'},404)
                signal.set()
                return response({'finishing':True},202)
            if req.url.path=='/api/ask':
                message=Message.model_validate_json(raw); question=message.question; thread=message.thread
                if not question.strip() or not question.isprintable() or len(question.encode())>2400:
                    raise ValueError
            else:
                question=(Ranking if req.url.path=='/api/rank' else Scope).model_validate_json(raw); thread=None
        except (ValidationError,ValueError,TimeoutError):
            return response({'error':'invalid or incomplete request'},422)
        if isinstance(question,str):
            if not configured():
                return response({'error':'No live model configured. Check local credentials or use Exact lookup.'},503)
            if not selectable() and message.model_fields_set.intersection({'profile','effort'}):
                return response({'error':'Model selection is controlled by the server.'},409)
        now=monotonic()
        threads.expire(busy)
        cookie=req.cookies.get('desk_session','')
        owner=cookie if re.fullmatch('[A-Za-z0-9_-]{43}',cookie) else secrets.token_urlsafe(32)
        if (owner,thread) in busy:
            return response({'error':'another turn is running in this thread'},409)
        if thread and (owner,thread) not in threads.expiry:
            return response({'error':'thread expired; start a new conversation'},404)
        while launches and launches[0] <= now-3600:
            launches.popleft()
        if len(busy)>=limits.concurrency or (limits.starts_per_hour and len(launches)>=limits.starts_per_hour):
            return response({'error':'local request limit reached; try later'},429)
        previous=threads.get((owner,thread)) if thread else None
        thread=thread or secrets.token_urlsafe(24);key=(owner,thread)
        run=limits.run() if isinstance(question,str) else Run()
        busy.add(key)
        if limits.starts_per_hour:launches.append(now)
        effective=None
        if isinstance(question,str) and limits.profile=='local':
            try:
                effective=await asyncio.to_thread(interactive.prepare,run,message.profile,message.effort)
            except Stop as exc:
                busy.discard(key)
                if limits.starts_per_hour:
                    with suppress(ValueError):launches.remove(now)
                return response({'error':str(exc)},503)
            except BaseException:
                busy.discard(key)
                raise
        cancel=Event();options={}
        streaming=isinstance(question,str) and req.headers.get('accept')=='application/x-ndjson'
        if streaming:
            loop=asyncio.get_running_loop();updates=asyncio.Queue(maxsize=32)
            def enqueue(value):
                # Drafts are replaceable snapshots. A slow reader cannot stall
                # the killable worker or build an unbounded buffer of tokens.
                if updates.full():updates.get_nowait()
                updates.put_nowait(value)
            signal=active[(*key,run.id)]=Event()
            options={'finish_now':signal,'progress':lambda value:loop.call_soon_threadsafe(enqueue,value)}
        job=asyncio.create_task(asyncio.to_thread(delivery.deliver,question,run,previous=previous,cancel=cancel,**options))

        def cleanup():
            active.pop((*key,run.id),None)
            if job.done():busy.discard(key)
            else:
                cancel.set()
                job.add_done_callback(lambda _:busy.discard(key))

        def identify(result):
            if isinstance(question,str) and owner!=cookie:
                result.set_cookie('desk_session',owner,httponly=True,samesite='strict',path='/api')
            return result

        async def terminal_response():
            try:
                text=job.result()
                usage=None
                if isinstance(question,str):
                    # Retain a completed packet even if the connection goes
                    # away while the optional accounting summary waits on a lock.
                    threads.commit(key,question,run)
                    try:usage=await asyncio.to_thread(product.status,limits,run.id)
                    except (Stop,OSError):usage={'unavailable':True}
            except Stop:
                return response({'error':'product accounting unavailable'},503)
            except (OSError,RuntimeError):
                return response({'error':'request worker unavailable'},503)
            if run.diagnostics:
                # Operator-only stream, no API for logs, prompts, cookies or threads.
                for event in run.events:print(json.dumps(event,ensure_ascii=False),file=sys.stderr)
            if isinstance(question,str):
                usage['tool_calls'] = sum(e['event']=='tool_charge' for e in run.events)
            from . import visual_delivery
            terminal=visual_delivery.terminal(run)
            focus=(run.memory or {}).get('analytical_focus',{})
            handles=[{k:v[k] for k in ('ref','total_rows','source','figure','citation') if k in v} for v in focus.get('tables',[]) if v['ref'] in run.memory['native_tables']]
            for handle in handles:
                if handle.get('figure') and (notices:=credits.notices([run.memory['native_tables'][handle['ref']]])):
                    handle['data_credits']=notices
            reason=next((e.get('reason') for e in reversed(run.events)
                         if e['event']=='model_capacity_stop' and
                         ('interactive limit' in e.get('reason','') or 'BASEBALL_OPENAI_LIMIT_CENTS' in e.get('reason',''))),None)
            if not reason and any(e['event']=='tool_budget_stop' for e in run.events):
                reason='Standalone tool limit reached. Review Sources & usage.'
            notices=credits.delivered(run)
            result=response({'answer':text,**({'data_credits':notices} if notices else {}),**({'configuration':effective} if effective else {}),
                             **({'budget_notice':reason} if reason else {}),'analysis_tables':handles,'citations':citations(run,text),'observations':run.published,'thread':thread if isinstance(question,str) else None,'request':run.id,
                             **({'presentation':run.presentation} if run.presentation else {}),
                             'activity':activity(run),'usage':client_usage(usage),'disposition':terminal.get('status'),'stop_reason':terminal.get('reason')})
            return result

        if streaming:
            job.add_done_callback(lambda _:enqueue(None))
            async def stream():
                yield json.dumps({'type':'start','thread':thread,'request':run.id})+'\n'
                while True:
                    try:item=await asyncio.wait_for(updates.get(),5)
                    except TimeoutError:
                        yield '\n'  # keepalive, not a progress claim
                        continue
                    if item is None:break
                    yield json.dumps(item,ensure_ascii=False,separators=(',',':'))+'\n'
                active.pop((*key,run.id),None)
                result=await terminal_response()
                yield b'{"type":"terminal","result":'+result.body+b'}\n'

            class LiveResponse(StreamingResponse):
                async def __call__(self,scope,receive,send):
                    try:await super().__call__(scope,receive,send)
                    finally:cleanup()  # even on disconnect while sending headers

            return identify(LiveResponse(stream(),media_type='application/x-ndjson',headers=SECURITY))

        try:
            while not job.done():
                await asyncio.wait({job},timeout=.25)
                if not job.done() and await req.is_disconnected():return response({'error':'request cancelled'},499)
            return identify(await terminal_response())
        finally:cleanup()

    # Explicit public resources only; never mount the project or the local data root.
    assets={'/':('index.html','text/html'),'/gallery':('index.html','text/html'),
            '/examples':('examples.html','text/html'),'/style.css':('style.css','text/css'),
            '/assets/affiliations.json':('wiki_assets/affiliations.json','application/json'),
            '/assets/identities.json':('wiki_assets/players.json','application/json')}
    library = ('scorecards','field','pitch')
    scripts = (*library, *(name+'-examples' for name in library), 'gallery')
    for name in library:
        assets['/'+name+'.css']=(name+'.css','text/css')
    for name in ('client','visuals','boards','desk',*scripts):
        assets['/'+name+'.js']=(name+'.js','text/javascript')
    for name in ('players.json','parks.json','club-eras.json','season-clubs.json','fixtures.json','templates.json','park.svg','ball.svg'):
        assets['/assets/'+name]=('assets/'+name,'image/svg+xml' if name.endswith('.svg') else 'application/json')
    for name in ('newsreader-latin-standard-normal','newsreader-latin-standard-italic',
                 'source-sans-3-latin-wght-normal','barlow-condensed-latin-600-normal'):
        font='assets/fonts/'+name+'.woff2'
        assets['/'+font]=(font,'font/woff2')

    marks=None
    if not preview and limits.profile=='local' and (directory:=os.getenv('BASEBALL_CLUB_MARKS')):
        from .marks import Marks
        try:
            marks=Marks(directory)
        except (OSError, ValueError, TypeError, ImportError, RecursionError):
            print('Club marks unavailable. Check the private register with python -m ballagent.marks.', file=sys.stderr)

    async def mark_asset(req):
        if not local(req):
            return response({'error':'loopback only'},403)
        if 'mark' not in req.path_params:
            return response(marks.catalog() if marks else [])
        data=marks.image(req.path_params['mark']) if marks else None
        if not data:return response({'error':'missing mark'},404)
        return Response(data,media_type='image/png',headers=SECURITY)

    overlay=None
    if not preview and limits.profile=='local' and (cache:=os.getenv('BASEBALL_PORTRAIT_CACHE')):
        from .portraits import Overlay
        try:
            overlay=Overlay(cache,recover=os.getenv('BASEBALL_PORTRAIT_RESTORE')=='1')
            response(overlay.catalog)  # validate JSON encoding before enabling the overlay
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            overlay=None
            print('Portrait overlay unavailable; using bundled assets.',file=sys.stderr)

    async def asset(req):
        if not local(req):
            return response({'error':'loopback only'},403)
        if 'portrait' in req.path_params:
            portrait=req.path_params['portrait']
            if not re.fullmatch(r'[0-9a-f]{64}\.webp',portrait):return response({'error':'missing portrait'},404)
            name,mime='assets/portraits/'+portrait,'image/webp'
        else:
            name,mime=assets[req.url.path]
        if overlay and name=='assets/players.json':return response(overlay.catalog)
        root=files('ballagent')
        resource=(root if name.startswith('wiki_assets/') else root.joinpath('ui')).joinpath(name)
        try:content=resource.read_bytes()
        except FileNotFoundError:
            content=None
            if overlay and mime=='image/webp':
                with suppress(OSError):content=await asyncio.to_thread(overlay.image,portrait)
            if not content:return response({'error':'missing asset'},404)
        if mime=='image/webp':
            from hashlib import sha256
            if sha256(content).hexdigest()+'.webp'!=portrait:return response({'error':'bad derivative'},404)
        if name=='index.html':
            gallery=preview or req.url.path=='/gallery'
            content=content.replace(b'{{page}}',b'gallery' if gallery else b'desk').replace(b'{{home}}',b'/gallery' if preview else b'/')
            modules = scripts if preview else (*scripts, 'desk')
            styles = ''.join(f'<link rel="stylesheet" href="/{name}.css">' for name in library)
            tags = ''.join(f'<script defer src="/{name}.js"></script>' for name in modules)
            content=content.replace(b'<script defer src="/desk.js"></script>',(styles+tags).encode())
            from .role_settings import catalog
            label = ' / '.join(sorted({{'deepseek':'DeepSeek','openai':'OpenAI'}[v['provider']]
                                    for v in catalog().values()})) if configured() else ''
            if selectable() and configured():
                processors=[]
                if os.getenv('DEEPSEEK_API_KEY'):processors.append('DeepSeek')
                if providers.shared():
                    with suppress(Stop):
                        if product.openai_key():processors.append('OpenAI')
                label=' / '.join(processors)
            content=content.replace(b'{{selectors}}', b'' if selectable() and not preview else b'hidden')
            content=content.replace(b'{{processor}}',label.encode())
            content=content.replace(b'{{ask_state}}', b'' if configured() else b'disabled').replace(b'{{model_status}}',
                b'Live model configured ('+label.encode()+b'). Ready for your question.' if configured() else
                b'Live questions unavailable on this desk. Exact archive measurements remain available.')
        return Response(content,media_type=mime,headers=SECURITY)
    @asynccontextmanager
    async def lifespan(app):
        async def renew():
            from .addresses import prepare
            while True:
                await asyncio.sleep(300)
                await asyncio.to_thread(prepare,delivery._refused_sources)
        task=asyncio.create_task(renew()) if maintain_addresses else None
        try:yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):await task

    routes=[*(Route(path,asset) for path in assets),Route('/assets/portraits/{portrait}',asset),
            Route('/assets/marks.json',mark_asset),Route('/assets/marks/{mark}',mark_asset)]
    if not preview:
        routes.extend([Route('/api/status',product_status),Route('/api/artifact',artifact), Route('/api/ask',command,methods=['POST']),Route('/api/finish',command,methods=['POST']),Route('/api/lookup',command,methods=['POST']),Route('/api/rank',command,methods=['POST'])])
    app = Starlette(lifespan=lifespan,routes=routes)
    app.router.redirect_slashes = False
    return app


def serve(*, archive_only=False, gallery=False):
    import uvicorn
    import sqlite3
    if gallery:
        # Pure, offline fixture server: no provider, policy, ledger or DB startup.
        uvicorn.run(create_app(preview=True,limits=product.Limits()),host='127.0.0.1',port=8765,
                    workers=1,access_log=False,proxy_headers=False)
        return
    try:
        limits = product.Limits.configured()
        if not archive_only:interactive.configure()
        if limits.profile=='local' and not archive_only and not role_settings.operator_pinned():
            # Either provider can be configured independently.
            product._deepseek_key(product.directory(),optional=True)
            if not os.getenv('DEEPSEEK_API_KEY') and providers.shared():product.openai_key()
            elif not os.getenv('DEEPSEEK_API_KEY'):product.credentials()
        else:product.credentials(archive_only=archive_only)
        product.configure_sources(archive_only=archive_only)
        if limits.profile=='local':
            run=Run() if archive_only else limits.run()
            run.web_closed.update(delivery._refused_sources)
            info=serving.describe(run)
            if not archive_only:
                from .role_settings import catalog
                print('Models:', ', '.join(k+'='+v['model'] for k,v in catalog().items()),flush=True)
                print('Processing:',info['processing'],info['transfer'],flush=True)
            if 'edition' in info:
                print(f"{info['edition']} ({info['seal'][:12]}): Statcast {' to '.join(info['statcast_dates'])} · "
                      f"{info['decisions']:,} decisions / {info['games']:,} games · {info['pitch_fields']} pitch fields · "
                      f"{info['directory_ids']:,} directory IDs",flush=True)
                print('Relations:',', '.join(info['relations']),flush=True)
                if 'retrosheet_dates' in info:
                    print('Retrosheet Daily Logs:', ' to '.join(info['retrosheet_dates']), '(subject to request scope)',flush=True)
            else:
                print('Archive:',awareness.archive_inventory(archive.archive_root())['state'],'(no sealed edition)',flush=True)
            print('Knowledge:',info.get('knowledge_database',''),info.get('knowledge_fingerprint','unavailable')[:12],flush=True)
        pg_inventory=pg.inventory()
        print('PostgreSQL:',pg_inventory['state'],flush=True)
        delivery._last_pg={'state':pg_inventory['state'],'utc':pg_inventory['observed_at']}
        if archive_only and awareness.archive_inventory(archive.archive_root())['state'] != 'listed':
            raise Stop('set BASEBALL_ARCHIVE to the absolute trusted directory of season partitions')
        if not archive_only:
            product.status(limits)  # verify accounting before opening the listener; no provider probe
    except Stop as exc:
        raise SystemExit(str(exc)) from None
    except (OSError,ValueError,sqlite3.Error,KeyError,TypeError):
        raise SystemExit('Cannot open private product configuration or read the local knowledge edition. See README.') from None
    uvicorn.run(create_app(limits=limits,archive_only=archive_only,pg_inventory=pg_inventory,maintain_addresses=not archive_only and not providers.common()),host='127.0.0.1',port=8765,workers=1,access_log=False,proxy_headers=False,
                limit_concurrency=12,timeout_keep_alive=3,h11_max_incomplete_event_size=8192)
