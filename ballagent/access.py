"""Single-operator source allocation. This is backpressure, never access permission."""
import asyncio
from contextlib import asynccontextmanager
import fcntl
import json
import math
import os
from pathlib import Path
import pwd
import re
import stat
from time import time

from .runtime import Stop
from . import tool_policy

# A checked-in external restriction is not a rate timer. No env/CLI unlock.
# Recovery requires independently reviewed successor code and operator approval.
HELD_ORIGIN='api.crossref.org'
CAMPAIGN_HELD=True
# Historical MCP isError after HTTP 200. Not a timer or an opt-out setting.
EXA_HELD='mcp.exa.ai'


def directory():return Path(pwd.getpwuid(os.geteuid()).pw_dir)/'.baseball-agent-source-allocation'


def receipt(host, operation='search'):
    """Read-only status for an exact origin; never claim or clear an allocation."""
    if host==EXA_HELD:return {'held':'MCP tool error; operator/provider review required','last_http_status':200}
    if host==HELD_ORIGIN:return {'held':'external access hold'}
    try:
        root=directory();info=root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:raise ValueError
        fd=os.open(root/host,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd) as f:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_nlink!=1:raise ValueError
            raw=f.read(2049)
            if len(raw)>2048:raise ValueError
            state=json.loads(raw) if raw else {}
            if not isinstance(state,dict):raise ValueError
            status=state.get('status')
            if status is not None and (type(status) is not int or not 100<=status<600):raise ValueError
            if host==tool_policy.HOST:
                if state.get('held'):
                    reason=('interrupted legacy attempt; review cancellation and accounting' if state['held']=='incomplete attempt'
                            else 'provider or allocation restriction; operator review required')
                    return {'held':True,'reason':reason,'last_http_status':status}
                if 'tools' in state:
                    info=tool_policy.selected(state,operation)
                    reason=tool_policy.limitation(info,time())
                    fields={k:info[k] for k in ('kind','scope','utc','code') if k in info}
                    if not reason and info.get('kind')=='pending':fields['kind']='interrupted; new requests eligible'
                    return {'held':bool(reason),'reason':reason,'last_http_status':info.get('status'),**fields}
            return {'held':bool(state.get('held')), 'last_http_status':status}
    except FileNotFoundError:return {}
    except (OSError,ValueError,AttributeError,TypeError,OverflowError):return {'held':'allocation unavailable'}


@asynccontextmanager
async def allocation(host,run,*,operation=None,reserve=None):
    if host in (HELD_ORIGIN,EXA_HELD):raise Stop('source under external access hold')
    if operation is not None and (host!=tool_policy.HOST or operation not in tool_policy.OPERATIONS or not run.product_meter):
        raise Stop('invalid tool allocation')
    async with _locked(host,run,operation=operation,reserve=reserve) as observe:yield observe


@asynccontextmanager
async def _locked(host,run,*,one_shot=False,registrar=False,operation=None,reservation_only=False,reserve=None):
    # One exception, for the fixed recovery launcher only. Routine callers
    # still go through allocation() and cannot enable Crossref by configuration.
    if one_shot and registrar or (host==HELD_ORIGIN)!=(one_shot or registrar):raise Stop('invalid or held source allocation')
    if not re.fullmatch(r'[a-z0-9.-]{1,200}',host):raise Stop('invalid allocation origin')
    root=directory();root.mkdir(mode=0o700,exist_ok=True)
    mode=root.lstat()
    if not stat.S_ISDIR(mode.st_mode) or mode.st_uid!=os.geteuid() or mode.st_mode&0o077:raise Stop('unsafe source allocation directory')
    fd=os.open(root/host,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,'r+') as ledger:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_nlink!=1:raise Stop('unsafe source allocation ledger')
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Stop('shared source allocation busy') from None
        def save(value):
            ledger.seek(0);ledger.write(json.dumps(value));ledger.truncate();ledger.flush();os.fsync(fd)
        try:
            raw=ledger.read(2049)
            if one_shot and raw:raise Stop('prior origin allocation; review before recovery')
            if len(raw)>2048:raise ValueError
            state=json.loads(raw) if raw else {}
            if state.get('held'):raise Stop('shared source allocation held pending review')
            if operation:
                if reason:=tool_policy.limitation(tool_policy.selected(state,operation),time()):raise Stop(reason)
            elif host==tool_policy.HOST and state.get('tools'):
                raise Stop('use the scoped DeepSeek tool allocation')
            if registrar and not (state.get('status')==200 and 'next' in state and state.get('interval',0)>=2):raise Stop('prior successful origin receipt required')
            delay=max(2. if host==HELD_ORIGIN else 1.,float(state.get('interval',1.)));at=float(state.get('next',0))
            if not math.isfinite(at) or not math.isfinite(delay):raise ValueError
        except (AttributeError,TypeError,ValueError):raise Stop('invalid shared source allocation') from None
        wait=max(0,at-time())
        if wait>min(5.,run.acquisition_time() if run.product_meter else run.remaining()):raise Stop('shared source rate window unavailable')
        if wait:
            with run.timing('source_rate_wait'):await asyncio.sleep(wait)
        # A product phase boundary can pass while awaiting a rate window.
        # Decline before marking an attempt or reserving any billed work.
        if run.product_meter:run.acquisition_time()
        if one_shot:
            # O_EXCL stays consumed even if killed during the DNS preflight or
            # ledger write. No per-output-path, timer, or subsequent phase unlock.
            try:claim=os.open(root/'stateful-01-recovery.used',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            except FileExistsError:raise Stop('recovery already consumed') from None
            os.fsync(claim);os.close(claim)
            dfd=os.open(root,os.O_DIRECTORY);os.fsync(dfd);os.close(dfd)
        # Independent readers still require review after interruption. Standalone
        # tools record a scoped in-flight lease (longer than the wire timeout),
        # replaced synchronously on headers, before any potentially slow body.
        receipt={}
        def checkpoint(info):
            tools=state.setdefault('tools',{})
            tools[operation]=info
            save({**receipt,'tools':tools,'next':time()+delay,'interval':delay})
        if operation:
            # Check funding under the source lock, after rate and permission
            # checks. A denied reservation must not create a shared wire lease.
            if reserve is not None:reserve()
            checkpoint(tool_policy.disposition(operation,None,{},time()))
        elif reservation_only:
            # No request to this origin: reserve spacing for a provider read.
            # Keep its last actual (robots) receipt even if this worker dies.
            save({**state,'next':time()+delay,'interval':delay})
        else:save({'held':'incomplete attempt'})
        def observe(status,headers,*,application_hold=False,kind=None,code=None):
            nonlocal delay
            receipt['status']=status
            if application_hold:receipt['held']='provider response requires review'
            if not operation and (status in (401,402,403,407,429,451) or 'retry-after' in headers):
                receipt['held']='provider restriction'
            if 'x-rate-limit-interval' in headers and 'x-rate-limit-limit' in headers:
                seconds=re.fullmatch(r'(\d{1,8})s',headers['x-rate-limit-interval'].strip())
                count=headers['x-rate-limit-limit'].strip()
                if seconds and int(seconds[1])>0 and count.isdecimal() and 0<len(count)<=8 and int(count)>0:delay=max(delay,int(seconds[1])/int(count))
                else:receipt['held']='unrecognized rate allocation'
            if host==HELD_ORIGIN and (('x-rate-limit-limit' in headers)!=('x-rate-limit-interval' in headers)):
                receipt['held']='incomplete rate allocation'
            if 'x-concurrency-limit' in headers:
                n=headers['x-concurrency-limit'].strip()
                if not re.fullmatch(r'[1-9][0-9]{0,7}',n):receipt['held']='no recognized concurrency allocation'
            info={}
            if operation:
                info=tool_policy.disposition(operation,status,headers,time(),kind=kind,code=code)
                checkpoint(info)
            # Log dispositions, never contact/configuration, headers verbatim or private URLs.
            run.event('source_allocation',provider=host,interval=delay,held=bool(receipt.get('held') or tool_policy.limitation(info,time())))
            return info
        try:yield observe
        finally:
            # No timer overrides an explicit provider stop, even across processes.
            if reservation_only:save({**state,'next':time()+delay,'interval':delay})
            elif receipt and not operation:save({**receipt,'next':time()+delay,'interval':delay})


@asynccontextmanager
async def reserve_target(url,run):
    """Keep publisher spacing after robots without recording a direct article GET."""
    from urllib.parse import urlsplit
    from .deepseek_web import allowed
    if url not in run.context.fetch_attempts or not allowed(run,url):
        raise Stop('invalid Fetch target reservation')
    host=urlsplit(url).hostname
    async with _locked(host,run,reservation_only=True):yield
