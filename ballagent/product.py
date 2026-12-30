"""Operator-owned interactive policy. No evaluation manifests, prompts or credentials in accounting."""
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, fields
import os
import json
import ipaddress
from time import time
from pathlib import Path
import sqlite3
import stat
from threading import Lock

from .model import FinalizationReserve, unique_object
from .runtime import Run, Stop
from . import providers


def directory():
    root = Path.home() / '.baseball-agent-product'
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise Stop('product directory must be private and operator-owned')
    return root


def _private(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            and info.st_nlink == 1 and not info.st_mode & 0o077)


def private_fd(path, flags):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    if not _private(os.fstat(fd)):
        os.close(fd)
        raise Stop('unsafe product state file; expected a private operator-owned regular file')
    return fd


_ledger_creation = Lock()


def ledger_path(*, create=False):
    """Only SQLite may open an existing ledger.

    Closing even a separate raw descriptor on POSIX drops another thread's
    process-owned SQLite locks. Limit raw descriptors to exclusive creation
    before this process opens any SQLite connection on the new inode.
    """
    path = directory()/'usage.sqlite3'
    with _ledger_creation:
        try:
            info = path.lstat()
        except FileNotFoundError:
            if not create:
                return None
            try:
                os.close(private_fd(path, os.O_RDWR | os.O_CREAT | os.O_EXCL))
            except FileExistsError:
                pass  # another process created the ledger first
            info = path.lstat()
        if not _private(info):
            raise Stop('unsafe product state file; expected a private operator-owned regular file')
    return path


# Existing originals with reviewed quotation and conversation rights, not a reading whitelist.
REVIEWED = ('www.nps.gov','blogs.loc.gov','unwritten-record.blogs.archives.gov','prologue.blogs.archives.gov')


def configure_research():
    os.environ.setdefault('BASEBALL_WEB_ENABLED','1')
    os.environ.setdefault('BASEBALL_SEARCH_INDEX','mwmbl')  # independent reviewed public index; never retry another index on refusal
    os.environ.setdefault('BASEBALL_WIKI_ENABLED','0')  # prior refusal: explicit permitted route and public contact required


def local_research():
    """Private, local-only opt-in. Never read shell code, credentials or arbitrary settings."""
    # A separately configured content policy must carry its own billing opt-in;
    # never pair a partial environment override with the file's authorization.
    if (os.getenv('BASEBALL_PRODUCT_PROFILE','local')!='local' or os.getenv('BASEBALL_WEB_ENABLED','1')!='1' or
            os.getenv('BASEBALL_SEARCH_INDEX','deepseek')!='deepseek' or os.getenv('BASEBALL_DEEPSEEK_TOOLS','1')!='1' or
            'BASEBALL_DEEPSEEK_CONTENT_HOSTS' in os.environ or 'BASEBALL_DEEPSEEK_FETCH_PATHS' in os.environ or
            'BASEBALL_DEEPSEEK_EXCERPT_HOSTS' in os.environ):
        return
    try:
        with os.fdopen(private_fd(directory()/'deepseek-tools.json',os.O_RDONLY),'rb') as f:
            raw=f.read(4097)
        if len(raw)>4096:raise ValueError
        data=json.loads(raw,object_pairs_hook=unique_object)
        if (not isinstance(data,dict) or data.get('standalone_tools') is not True or
                not data.keys()<={'standalone_tools','fetch_paths'}):raise ValueError
        from .deepseek_web import validate_paths
        paths=validate_paths(data['fetch_paths']) if 'fetch_paths' in data else None
    except FileNotFoundError:return
    except (ValueError,Stop,RecursionError,OSError):
        raise Stop('invalid private deepseek-tools.json; check operator permission and fetch paths') from None
    os.environ.setdefault('BASEBALL_SEARCH_INDEX','deepseek')
    os.environ.setdefault('BASEBALL_DEEPSEEK_TOOLS','1')
    # Keep directory restrictions on those origins. Do not synthesize an
    # exclusive host list from them or confer general quotation rights.
    if paths is not None:os.environ['BASEBALL_DEEPSEEK_FETCH_PATHS']=json.dumps(paths)
    os.environ.setdefault('BASEBALL_DEEPSEEK_SEARCH_USE','pages')


def configure_sources(*,archive_only=False):
    from . import serving
    if providers.research():
        for name in serving.OFF:
            if os.environ.setdefault(name, '0') != '0':
                raise Stop('research processing excludes PostgreSQL and native search')
    if providers.common():
        # Limit the entire turn before any role or retrieval, including mixed arms.
        for name in ('WIKI_ENABLED','DEEPSEEK_TOOLS','DEEPSEEK_NATIVE_SEARCH','PG_ENABLED','FOUNDATION_NAMES'):
            if os.environ.setdefault('BASEBALL_'+name,'0') != '0':
                raise Stop('incompatible common processing source configuration')
        os.environ.setdefault('BASEBALL_WEB_ENABLED','1')
        os.environ['BASEBALL_SEARCH_INDEX']='none'
        os.environ['BASEBALL_WEB_PUBLISHERS']=''
    serving.configure()
    if not archive_only:
        from . import addresses, delivery
        local_research()
        if providers.common():return
        configure_research()
        # Standalone Search/Fetch can be the only DeepSeek client. Resolve
        # the local opt-in first, independently of the cognitive allocation.
        if (providers.research() and os.getenv('BASEBALL_PRODUCT_PROFILE','local') == 'local'
                and os.getenv('BASEBALL_WEB_ENABLED') == '1' and os.getenv('BASEBALL_SEARCH_INDEX') == 'deepseek'
                and os.getenv('BASEBALL_DEEPSEEK_TOOLS') == '1'):
            _deepseek_key(directory(), optional=True)
        addresses.prepare(delivery._refused_sources)


def address_file():
    with os.fdopen(private_fd(directory()/'verified-addresses.json',os.O_RDONLY),'rb') as f:
        raw=f.read(4097)
    if len(raw)>4096:raise ValueError
    return json.loads(raw)


def verified_pin(host, min_validity=0):
    """Optional operator-verified, expiring addresses. Not discovery or permission."""
    try:
        data=address_file()
        address=data['addresses'].get(host)
        if address is None:return None
        if not min_validity < data.get('expiries',{}).get(host,data.get('expires',0))-time() <= 86400:raise Stop('operator-verified source address expired; refresh on the server')
        if not isinstance(address,str) or not ipaddress.IPv4Address(address).is_global:raise ValueError
        return address
    except FileNotFoundError:return None
    except (KeyError,TypeError,AttributeError,ValueError,OSError):raise Stop('invalid operator address configuration') from None


def openai_key():
    value = os.getenv('OPENAI_API_KEY')
    if value is None:
        try:
            with os.fdopen(private_fd(directory()/'openai.key',os.O_RDONLY),'rb') as f:
                value = f.read(1026).decode('ascii').rstrip('\n')
        except FileNotFoundError:
            raise Stop('OpenAI credential missing: set OPENAI_API_KEY or provide private openai.key') from None
        except (OSError, UnicodeError, Stop):
            raise Stop('unsafe or unreadable private openai.key') from None
    if not (0 < len(value)<=1024 and value.isascii() and value.isprintable() and not any(c.isspace() for c in value)):
        raise Stop('invalid OpenAI credential configuration')
    return value


def configured():
    from .role_settings import catalog
    try:
        selected = {v['provider'] for v in catalog().values()}
        return (('deepseek' not in selected or bool(os.getenv('DEEPSEEK_API_KEY')))
                and ('openai' not in selected or bool(openai_key())))
    except Stop:
        return False


def _deepseek_key(root, *, optional=False):
    key = os.getenv('DEEPSEEK_API_KEY')
    if optional and key == '':
        return  # explicitly disabled for optional tools
    if not key:
        try:
            with os.fdopen(private_fd(root/'deepseek.key', os.O_RDONLY), 'rb') as f:
                key = f.read(1026).decode('ascii').rstrip('\n')
        except FileNotFoundError:
            if optional:return
            raise Stop('DEEPSEEK_API_KEY missing; use the configured WSL shell, see README for operator setup, or select --archive-only') from None
        except (OSError, UnicodeError, Stop):
            raise Stop('unsafe or unreadable private deepseek.key') from None
    if not (0 < len(key) <= 1024 and key.isascii() and key.isprintable() and not any(c.isspace() for c in key)):
        raise Stop('invalid DEEPSEEK_API_KEY configuration')
    os.environ['DEEPSEEK_API_KEY'] = key


def credentials(*, archive_only=False):
    """Normal WSL interactive shell already exports the processor credential."""
    root = directory()
    if not archive_only:
        from .role_settings import catalog
        selected = {v['provider'] for v in catalog().values()}
        providers.processing()
        if 'openai' in selected:
            openai_key()
            providers.ceiling()
        if 'deepseek' in selected:
            _deepseek_key(root)


@dataclass(frozen=True)
class Limits:
    profile: str = 'local'
    research_rounds: int = 15
    analytics_steps: int = 32
    replan_rounds: int = 8
    no_progress_rounds: int = 4
    tools: int = 96
    source_attempts: int = 48  # discovery + robots + read can be one round
    db_calls: int = 320  # includes connection, guard, snapshot and EXPLAIN
    sql_seconds: int | None = 10
    seconds: int = 900
    finalization_seconds: int = 180
    model_seconds: int = 180
    concurrency: int = 2
    native_parallelism: int = 2  # ready work inside one local turn, never model sends
    starts_per_hour: int = 0
    # Cloud demo only: UTC upper bounds (including outstanding reservations).
    daily_input_tokens: int | None = None
    daily_output_tokens: int | None = None

    @classmethod
    def configured(cls):
        profile = os.getenv('BASEBALL_PRODUCT_PROFILE','local')
        if profile not in ('local','cloud'):
            raise Stop('BASEBALL_PRODUCT_PROFILE must be local or cloud')
        defaults = cls() if profile=='local' else cls(profile='cloud', concurrency=1, native_parallelism=1, starts_per_hour=12,
            research_rounds=5, analytics_steps=12, replan_rounds=3, no_progress_rounds=2, tools=24,
            seconds=180, finalization_seconds=60, model_seconds=90, source_attempts=8, db_calls=80, sql_seconds=None,
            daily_input_tokens=360_000, daily_output_tokens=30_000)
        maxima = dict(analytics_steps=64,research_rounds=24,replan_rounds=16,no_progress_rounds=10,tools=192,
                      seconds=3600,finalization_seconds=900,model_seconds=600,source_attempts=96,db_calls=1024,
                      sql_seconds=20,concurrency=8,native_parallelism=defaults.native_parallelism,starts_per_hour=1000)
        values = {'profile':profile}
        for f in fields(cls):
            default = getattr(defaults,f.name)
            if f.name=='profile':continue
            if default is None:
                values[f.name]=None
                continue
            var = 'BASEBALL_PRODUCT_' + f.name.upper()
            raw = os.getenv(var, str(default))
            maximum = maxima.get(f.name,1_000_000_000)
            minimum = 0 if f.name=='replan_rounds' or (profile=='local' and f.name=='starts_per_hour') else 1
            if not raw.isascii() or not raw.isdecimal() or len(raw)>10 or not minimum <= int(raw) <= maximum:
                raise Stop(f'{var} must be an integer between {minimum} and {maximum}')
            values[f.name] = int(raw)
        return cls(**values)

    def run(self):
        run = Run(tools_left=self.tools, seconds=self.seconds, db_left=self.db_calls,
                  diagnostics=self.profile=='local' and os.getenv('BASEBALL_PRODUCT_DIAGNOSTICS')=='1',
                  web_left=self.source_attempts if os.getenv('BASEBALL_WEB_ENABLED')=='1' else 0)
        run.product_meter = Meter(run.id, self)
        return run


@contextmanager
def transaction():
    # Private directory; no browser-selected path or SQL. Atomic across CLI, API and killed workers.
    try:
        path = ledger_path(create=True)
        # Desk workers and studies may queue behind a synchronous settlement.
        # Wait locally for the writer lock, never replay a model request.
        with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, timeout=10)) as c, c:
            c.execute('PRAGMA synchronous=FULL')
            c.execute('BEGIN IMMEDIATE')
            c.execute('''CREATE TABLE IF NOT EXISTS sends(id INTEGER PRIMARY KEY, request TEXT NOT NULL,
                      day TEXT NOT NULL DEFAULT CURRENT_DATE, stamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                      input INTEGER NOT NULL, output INTEGER NOT NULL, state TEXT NOT NULL)''')
            c.execute('CREATE INDEX IF NOT EXISTS by_day ON sends(day)')
            c.execute('CREATE INDEX IF NOT EXISTS by_request ON sends(request)')
            c.execute('CREATE TABLE IF NOT EXISTS restriction(code TEXT PRIMARY KEY)')
            c.execute('CREATE TABLE IF NOT EXISTS model_pauses(send INTEGER PRIMARY KEY, until_utc REAL NOT NULL)')
            c.execute('''CREATE TABLE IF NOT EXISTS web_tools(id INTEGER PRIMARY KEY, request TEXT NOT NULL,
                      day TEXT NOT NULL DEFAULT CURRENT_DATE, operation TEXT NOT NULL, status INTEGER,
                      state TEXT NOT NULL DEFAULT 'unknown', latency_ms INTEGER, micro_usd INTEGER)''')
            c.execute('CREATE INDEX IF NOT EXISTS web_by_request ON web_tools(request)')
            c.execute('''CREATE TABLE IF NOT EXISTS tool_metadata(id INTEGER PRIMARY KEY,
                      stamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, disposition TEXT, scope TEXT,
                      provider_code TEXT, blocked_input TEXT)''')
            c.execute('CREATE INDEX IF NOT EXISTS blocked_tool_input ON tool_metadata(blocked_input) WHERE blocked_input IS NOT NULL')
            c.execute("""CREATE TABLE IF NOT EXISTS campaign(
                send INTEGER PRIMARY KEY, provider TEXT, role TEXT, model TEXT, version TEXT,
                bound_nano INTEGER, estimated_nano INTEGER, returned TEXT, cached INTEGER,
                written INTEGER, reasoning INTEGER, outcome TEXT, latency_ms INTEGER)""")
            c.execute("CREATE TABLE IF NOT EXISTS openai_holds(send INTEGER PRIMARY KEY, until_utc REAL)")
            c.execute("CREATE TABLE IF NOT EXISTS substitution_requests(request TEXT PRIMARY KEY)")
            c.execute("CREATE TABLE IF NOT EXISTS interactive_requests(request TEXT PRIMARY KEY)")
            yield c
    except (sqlite3.Error, OSError):
        raise Stop('product accounting unavailable') from None


def usage(c, request=None):
    condition, params = ('day=CURRENT_DATE', ()) if request is None else ('request=?', (request,))
    row = c.execute('SELECT count(*),coalesce(sum(input),0),coalesce(sum(output),0),count(CASE WHEN state!=\'settled\' THEN 1 END) FROM sends WHERE '+condition, params).fetchone()
    return dict(zip(('sends','input_tokens','output_tokens','unsettled'), row))


def blocked_input(fingerprint):
    with transaction() as c:
        return bool(c.execute('SELECT 1 FROM tool_metadata WHERE blocked_input=?',(fingerprint,)).fetchone())


def studying():
    return providers.research() and os.getenv('BASEBALL_PRODUCT_STUDY')=='substitution-v1'


def study_balance(c):
    """One irreversible campaign membership per request. Count legacy holds conservatively too."""
    raw=os.getenv('BASEBALL_SUBSTITUTION_LIMIT_CENTS','3000')
    if not raw.isascii() or not raw.isdecimal() or len(raw)>4 or int(raw)>3000:
        raise Stop('BASEBALL_SUBSTITUTION_LIMIT_CENTS must be 0 through 3000')
    cap=int(raw)*10_000_000
    priced,held,prior=c.execute("""
        SELECT sum(estimated_nano),
               sum(CASE WHEN estimated_nano IS NULL THEN bound_nano END),
               sum(CASE WHEN member.request IS NULL THEN bound_nano END)
        FROM campaign JOIN sends ON send=id LEFT JOIN substitution_requests member USING(request)
        WHERE member.request IS NOT NULL OR estimated_nano IS NULL""").fetchone()
    tools,pending=c.execute("""
        SELECT sum(micro_usd),count(*)-count(micro_usd)
        FROM web_tools JOIN substitution_requests USING(request)""").fetchone()
    priced=(priced or 0)+(tools or 0)*1000
    held=(held or 0)+pending*750_000
    return dict(limit_nano=cap,estimated_nano=priced,held_nano=held,prior_held_nano=prior or 0,
                remaining_nano=cap-priced-held)


def reserve_study(c,request,amount):
    # Must run inside the same BEGIN IMMEDIATE as the corresponding send/operation.
    if study_balance(c)['remaining_nano']<amount:
        raise FinalizationReserve('substitution study ceiling')
    c.execute('INSERT OR IGNORE INTO substitution_requests VALUES(?)',(request,))


def reserve_tool(request,operation,fingerprint,*,interactive_turn=False,run=None):
    with transaction() as c:
        guard_storage()
        if run is not None:
            if request!=run.id:raise Stop('product accounting mismatch')
            run.outbound()
            run.acquisition_time()  # Finish Now may have arrived during the writer wait.
        if c.execute('SELECT 1 FROM restriction').fetchone():raise Stop('provider access paused')
        if c.execute('SELECT 1 FROM tool_metadata WHERE blocked_input=?',(fingerprint,)).fetchone():
            raise Stop('previously rejected tool input; choose a different request')
        if c.execute('SELECT 1 FROM interactive_requests WHERE request=?',(request,)).fetchone():
            from . import interactive
            selection = getattr(run.product_meter, 'selection', None) if run else None
            reserve = interactive.deepseek_headroom(selection.view()['roles'], 'web_research') if selection else 0
            interactive.check(c,'deepseek',750_000 + reserve,interactive.policy())
        elif interactive_turn:
            raise Stop('interactive request missing from ledger')
        elif studying():reserve_study(c,request,750_000+800_000_000)
        row=c.execute('INSERT INTO web_tools(request,operation) VALUES(?,?)',(request,operation)).lastrowid
        c.execute("INSERT INTO tool_metadata(id,disposition,scope) VALUES(?,'pending',?)",(row,operation))
        return row


def note_tool(receipt,info,fingerprint):
    # Keep refusals even if the caller disconnects during the response body.
    # A failed input is not a license to try the same payload on a later turn.
    blocked=fingerprint if info['scope'] in ('document','request') else None
    with transaction() as c:
        c.execute('UPDATE web_tools SET status=? WHERE id=?',(info['status'],receipt))
        if info['scope']=='account':
            c.execute('INSERT OR IGNORE INTO restriction VALUES(?)',('deepseek:account_'+info['kind'],))
        c.execute('UPDATE tool_metadata SET disposition=?,scope=?,provider_code=?,blocked_input=? WHERE id=?',
                  (info['kind'],info['scope'],info.get('code'),blocked,receipt))


def settle_tool(receipt,status,state,latency,cost):
    with transaction() as c:
        c.execute('UPDATE web_tools SET status=?,state=?,latency_ms=?,micro_usd=? WHERE id=?',
                  (status,state,latency,cost,receipt))


def web_usage(c,request):
    condition,params=('day=CURRENT_DATE',()) if not request else ('request=?',(request,))
    return [dict(zip(('operation','status','state','latency_ms','estimated_micro_usd','utc','disposition','scope','provider_code'),row)) for row in c.execute(
        '''SELECT operation,status,state,latency_ms,micro_usd,stamp,disposition,scope,provider_code
           FROM web_tools LEFT JOIN tool_metadata USING(id) WHERE '''+condition+' ORDER BY id DESC'+('' if request else ' LIMIT 32'),params)]


def record_turn(run):
    """Supplement the immutable send/tool receipts, including cancelled turns."""
    from .telemetry import summary
    metrics=summary(run)
    if selection := getattr(run.product_meter, 'selection', None):
        metrics['configuration'] = selection.view()
    with transaction() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS turn_metrics(request TEXT PRIMARY KEY,
                     stamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, metrics TEXT NOT NULL)''')
        c.execute('INSERT INTO turn_metrics(request,metrics) VALUES(?,?)',(run.id,json.dumps(metrics,separators=(',',':'))))


def interrupted(request):
    """Only after the worker has exited. Preserve the full bound, never infer provider usage."""
    with transaction() as c:
        c.execute("UPDATE sends SET state='model_transport_failure' WHERE request=? AND state='reserved'",(request,))
        c.execute("""UPDATE tool_metadata SET disposition='interrupted' WHERE disposition='pending'
                     AND id IN (SELECT id FROM web_tools WHERE request=? AND state='unknown')""",(request,))


def model_pause(c):
    """Old/explicit restrictions are never converted to rate timers."""
    return c.execute('SELECT max(until_utc) FROM model_pauses WHERE until_utc>?',(time(),)).fetchone()[0]


def campaign(c, provider):
    count, priced, held = c.execute("""
        SELECT count(*),sum(estimated_nano),sum(CASE WHEN estimated_nano IS NULL THEN bound_nano END)
        FROM campaign JOIN sends ON send=id LEFT JOIN substitution_requests member USING(request)
        LEFT JOIN interactive_requests desk USING(request)
        WHERE provider=? AND ((member.request IS NULL AND desk.request IS NULL) OR estimated_nano IS NULL OR ?)""",
        (provider,provider=='openai' and 'BASEBALL_OPENAI_LIMIT_CENTS' in os.environ)).fetchone()
    cap = providers.ceiling() if provider=='openai' else 600_000_000
    return dict(sends=count,estimated_nano=priced,held_nano=held or 0,
                remaining_nano=cap-(priced or 0)-(held or 0),limit_nano=cap)


def openai_paused(c):
    return bool(c.execute('SELECT 1 FROM openai_holds WHERE until_utc IS NULL OR until_utc>?',(time(),)).fetchone())


def _hold_openai(c, send, until):
    # A later body can strengthen a header-level cooldown to an account hold.
    # SQLite's scalar max returns NULL if either side is a permanent hold.
    c.execute("""INSERT INTO openai_holds VALUES(?,?)
                 ON CONFLICT(send) DO UPDATE SET until_utc=max(until_utc,excluded.until_utc)""",
              (send, until))


def provider_paused(c, provider):
    """A model hold only applies to its provider. Legacy unscoped restrictions stay global."""
    if provider == 'deepseek':
        return bool(c.execute('SELECT 1 FROM restriction').fetchone() or model_pause(c))
    if provider == 'openai':
        return bool(c.execute("SELECT 1 FROM restriction WHERE code IS NULL OR code NOT GLOB 'deepseek:*'").fetchone()
                    or openai_paused(c))
    raise Stop('unknown provider')


def guard_storage():
    # Leave room for journaling in-flight reservations. Always allow settlement
    # and cleanup to try, even on a volume below the dispatch threshold.
    import shutil
    if shutil.disk_usage(directory()).free < 8 * 1024**2:
        raise Stop('product accounting storage low')


def status(limits, request=None):
    from . import interactive
    with transaction() as c:
        last = c.execute('SELECT state,stamp FROM sends ORDER BY id DESC LIMIT 1').fetchone()
        today=usage(c)
        restricted=c.execute('SELECT 1 FROM restriction').fetchone()
        until=None if restricted else model_pause(c)
        active=c.execute("SELECT count(*) FROM sends WHERE day=CURRENT_DATE AND state='reserved'").fetchone()[0]
        tools={op:{'attempts':n,'unknown':unknown,'estimated_micro_usd':cost} for op,n,unknown,cost in c.execute(
            '''SELECT operation,count(*),count(*)-count(micro_usd),sum(micro_usd) FROM web_tools
               WHERE day=CURRENT_DATE GROUP BY operation''')}
        return {**({'interactive':interactive.summary(c)} if limits.profile=='local' and not studying() else {}),
                **({'substitution':study_balance(c)} if studying() else {}),
                **({'campaign':{p:campaign(c,p) for p in ('deepseek','openai')},
                    'openai_paused':provider_paused(c,'openai'),'deepseek_paused':bool(restricted or until)} if providers.shared() else {}), 'limits':asdict(limits), 'today_utc':today, 'turn':usage(c,request) if request else None,
                'model_bounds_today':{'reserved':active,'closed_unknown':today['unsettled']-active},
                'research_today':tools,'research_tools':web_usage(c,request),
                'last_send':{'state':last[0], 'utc':last[1]} if last else None,
                'provider_pause':bool(restricted or until),'model_pause_until':until}


@dataclass
class Meter:
    request: str
    limits: Limits
    pending: int | None = None
    settle_on_completion = True
    dispatch: tuple | None = None
    receipt: int | None = None
    details: dict | None = None
    selection: object | None = None

    def timing(self, ms):
        if self.receipt is not None:
            with transaction() as c:
                c.execute('UPDATE campaign SET latency_ms=? WHERE send=?',(ms,self.receipt))
            self.receipt = None


    def reserve(self, input_bound, output_bound, *, run=None):
        from . import interactive
        with transaction() as c:
            if self.pending is not None:
                raise Stop('previous send not settled')
            guard_storage()
            provider = self.dispatch[0] if self.dispatch else 'deepseek'
            if provider_paused(c, provider):
                raise Stop('OpenAI access paused' if provider=='openai' else 'provider access paused')
            if run is not None:
                # A queued writer may outlive the acquisition window or receive
                # Finish Now while blocked. Check again before inserting a bound.
                run.outbound()
                if self.dispatch:
                    role = self.dispatch[1]
                    if run.role_seconds(role) <= 0 or (role not in ('judge','composer') and not run.acquiring()):
                        raise FinalizationReserve('finalization reserve')
            if self.limits.profile=='cloud':
                today = usage(c)
                if (today['input_tokens']+input_bound > self.limits.daily_input_tokens or
                        today['output_tokens']+output_bound > self.limits.daily_output_tokens):
                    raise FinalizationReserve('cloud spending protection')
            if self.dispatch:
                provider, role, model = self.dispatch
                if provider=='openai':
                    price = providers.cost(model,input_bound,output_bound,0,input_bound)
                    reserve = 0 if role=='composer' else 450_000_000 if role=='judge' else 800_000_000
                else:
                    from .telemetry import deepseek_bound
                    price = deepseek_bound(model, input_bound, output_bound)
                    if self.selection is not None:
                        reserve = interactive.deepseek_headroom(self.selection.view()['roles'], role)
                    else:
                        reserve = 0 if role=='composer' else 20_000_000
                if self.selection is not None:
                    if not c.execute('SELECT 1 FROM interactive_requests WHERE request=?',(self.request,)).fetchone():
                        raise Stop('interactive request missing from ledger')
                    interactive.check(c,provider,price+reserve,interactive.policy())
                elif studying():
                    # A mixed turn can still have an expensive OpenAI final step.
                    cushion=0 if role=='composer' else 450_000_000 if role=='judge' else 800_000_000
                    reserve_study(c,self.request,price+cushion)
                if self.selection is None and (not studying() or provider=='openai' and 'BASEBALL_OPENAI_LIMIT_CENTS' in os.environ
                        ) and campaign(c,provider)['remaining_nano'] < price+reserve:
                    raise FinalizationReserve(provider+' cumulative campaign ceiling')
            pending = c.execute("INSERT INTO sends(request,input,output,state) VALUES(?,?,?,'reserved')",
                                (self.request,input_bound,output_bound)).lastrowid

            if self.dispatch:
                c.execute('INSERT INTO campaign(send,provider,role,model,version,bound_nano) VALUES(?,?,?,?,?,?)',
                          (pending,provider,role,model,providers.VERSION,price))
        # A failed insert or commit can leave its row number available to a
        # different worker. Publish the handle only after the commit succeeds.
        self.pending = pending
        if self.dispatch:
            self.details = None
            self.receipt = pending

    def settle(self, used_input, used_output):
        with transaction() as c:
            changed = c.execute("""UPDATE sends SET input=?,output=?,state='settled' WHERE id=? AND request=?
                                AND state='reserved' AND ? BETWEEN 1 AND input AND ? BETWEEN 0 AND output""",
                                (used_input,used_output,self.pending,self.request,used_input,used_output)).rowcount
            if changed != 1:
                raise Stop('product accounting mismatch')
            if self.dispatch:
                d=self.details
                changed=c.execute("""UPDATE campaign SET estimated_nano=?,returned=?,cached=?,written=?,reasoning=?,outcome=?
                    WHERE send=?""",(d['price'],d.get('response_model'),d.get('cache_hit_tokens'),d.get('cache_write_tokens'),
                    d.get('reasoning_tokens'),d['status'],self.pending)).rowcount
                if changed!=1:raise Stop('product accounting mismatch')
        self.pending = None

    def note_openai_pause(self, until):
        """Record an explicit restriction before reading a potentially interrupted error body."""
        if self.pending is None or not self.dispatch or self.dispatch[0]!='openai':
            raise Stop('product accounting mismatch')
        with transaction() as c:
            _hold_openai(c, self.pending, until)

    def failed(self, reason, *, pause=False, until=None):
        # Unknown usage stays charged in full. A content refusal ends the turn;
        # an explicit provider access restriction also closes future product sends.
        with transaction() as c:
            if self.dispatch and self.dispatch[0]=='openai' and (pause or until is not None):
                _hold_openai(c, self.pending, None if pause else until)
            elif until is not None:
                c.execute('INSERT INTO model_pauses VALUES(?,?)',(self.pending,until))
            elif pause:
                c.execute('INSERT OR IGNORE INTO restriction VALUES(?)', ('deepseek:'+reason,))
            changed=c.execute("UPDATE sends SET state=? WHERE id=? AND request=? AND state='reserved'", (reason,self.pending,self.request))
            if reason in ('phase_deadline','finish_now') and changed.rowcount!=1:raise Stop('product accounting mismatch')
        if reason in ('phase_deadline','finish_now'):self.pending = None
