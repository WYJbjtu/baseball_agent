"""Campaign stateful-01: one fixed list-class recovery check, never a phase unlock.

Run only after a committed independent clearance. A DNS failure consumes the slot.
No configurable output directory, destination, question, identity or retry.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

from ballagent import access, source_http
from ballagent.runtime import Run, Stop
from tools.cognitive_campaign import public_pin

ROOT=Path(__file__).resolve().parents[1]
TRACES=ROOT/'docs/eval/traces'
REVIEW='stateful-01-recovery-clearance.json'
REPORT='stateful-01-recovery-review.md'
HOLD='ae3ad363b06bdc8efbfc5959c99cd56723f8adaf46d82a5adf6ccec4c8f02385'
HOST='api.crossref.org'


def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()


def clearance():
    # A review-only child of the frozen implementation. No ambient env switch.
    if git('status','--porcelain') or hashlib.sha256((TRACES/'cognitive-access-hold.json').read_bytes()).hexdigest()!=HOLD:
        raise Stop('dirty checkout or different restriction receipt')
    cleared=json.loads((TRACES/REVIEW).read_bytes());pin=git('rev-parse','HEAD^')
    diff=set(git('diff','--name-only',pin,'HEAD').splitlines())
    if (cleared!={'phase':'one public list recovery only','pin':pin,'hold_sha256':HOLD} or
            diff!={'docs/eval/traces/'+REVIEW,'docs/eval/traces/'+REPORT} or not (TRACES/REPORT).stat().st_size):raise Stop('no exact recovery clearance')
    budget=json.loads((TRACES/'stateful-01-budget.json').read_bytes())
    if budget['crossref_attempts']!={'recovery':1,'registration':12,'pilot':6,'final':21} or budget['crossref_aggregate']!=40:raise Stop('unexpected allocation')
    if any(k.startswith(('BASEBALL_','DEEPSEEK_','POSTGRES_')) for k in os.environ):raise Stop('campaign requires a sanitized environment')
    return pin


async def probe(run):
    # Reuses the same per-origin OS lock, rate ledger, fixed reader and DNS route
    # as the old campaign. Normal application allocation() still declines this host.
    pin=clearance();run.event('recovery_preflight',pin=pin)
    async with access._locked(HOST,run,one_shot=True) as observe:
        run.event('recovery_slot_consumed',phase='recovery');run.event('resolver_attempt',provider=HOST)
        try:ip=public_pin(HOST)
        except Exception as exc:raise Stop('fixed resolver preflight failed: '+type(exc).__name__) from None
        os.environ['BASEBALL_CROSSREF_IPV4']=ip
        def record(code,headers):
            observe(code,headers)
            # Only rate metadata, never the body, address, contact or raw headers.
            safe={k:(v if re.fullmatch(r'[0-9]{1,8}s?',v) else 'non-numeric') for k in
                  ('retry-after','x-rate-limit-limit','x-rate-limit-interval','x-concurrency-limit') if (v:=headers.get(k)) is not None}
            run.event('recovery_response',status=code,limits=safe)
        try:
            raw=await source_http._get(HOST,'/works',{'rows':'0'},'discovery',run,('application/json',),100_000,None,{},source_http.identity(HOST),record)
        finally:os.environ.pop('BASEBALL_CROSSREF_IPV4',None)
        if any(e.get('held') for e in run.events):raise Stop('provider allocation not clear')
        o=json.loads(raw)
        if not isinstance(o,dict) or o.get('status')!='ok' or o.get('message-type')!='work-list' or not isinstance(o.get('message'),dict) or o['message'].get('items')!=[]:raise Stop('invalid list receipt')
        run.event('recovery_complete',result='200 work-list; no records requested')


def main():
    # Single process; bound even a synchronous resolver hang. No workers or model.
    signal.alarm(25)
    try:
        run=Run(seconds=23,web_left=1,db_left=0,tools_left=0,sends_left=0,tokens_left=0,strict_campaign=True,
                emit=lambda e:print(json.dumps(e),flush=True))
        asyncio.run(probe(run))
    except (Stop,OSError,ValueError,subprocess.SubprocessError) as e:
        reason=str(e) if isinstance(e,Stop) else type(e).__name__
        print(json.dumps({'phase':'recovery','result':'HOLD','reason':reason}),flush=True);return 1
    finally:signal.alarm(0)
    return 0

if __name__=='__main__':sys.exit(main())
