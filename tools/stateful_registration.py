"""Private registrar only. A window reads one frozen listing (cached on reuse)
and the first unread distinct work in its result order. No public worker input.
"""
import asyncio
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import stat
import sys
from time import time

from ballagent import access,source_http
from ballagent.runtime import Run,Stop
from tools.stateful_recovery import ROOT,TRACES,HOLD,HOST,git,public_pin

PRIVATE=ROOT.parent/'.scratch/stateful-01/registrar'
QUERIES='3b90e0b50843d6bef9d4366be8966ae70d0b13cf80e8f33977b583aac5a72d76'
REVIEW='stateful-01-registration-clearance.json';REPORT='stateful-01-registration-review.md'

def digest(data):return hashlib.sha256(data).hexdigest()

def clearance():
    pin=git('rev-parse','HEAD^');diff=set(git('diff','--name-only',pin,'HEAD').splitlines())
    if (git('status','--porcelain') or diff!={'docs/eval/traces/'+f for f in (REVIEW,REPORT)} or
        json.loads((TRACES/REVIEW).read_bytes())!={'phase':'independent pilot registration only','pin':pin,'queries_sha256':QUERIES} or
        digest((TRACES/'cognitive-access-hold.json').read_bytes())!=HOLD or
        digest((TRACES/'stateful-01-recovery.jsonl').read_bytes())!='b1640f00472a32b5f808d6024f2a72ec48f14af101e8051f75e87e170a87413d'):
        raise Stop('no exact registration clearance')
    if any(k.startswith(('BASEBALL_','DEEPSEEK_','POSTGRES_')) for k in os.environ):raise Stop('sanitized environment required')
    for p in (PRIVATE,PRIVATE.parent,access.directory()):
        s=p.lstat()
        if p.is_symlink() or not p.is_dir() or s.st_uid!=os.geteuid() or s.st_mode&0o077:raise Stop('unsafe private directory')
    if not (access.directory()/'stateful-01-recovery.used').is_file():raise Stop('no recovery allocation')
    raw=(PRIVATE/'queries.json').read_bytes()
    if digest(raw)!=QUERIES:raise Stop('registration plan changed')
    qs=json.loads(raw)
    if not isinstance(qs,list) or not 1<=len(qs)<=4 or not all(isinstance(q,str) and q.isprintable() and 0<len(q)<=200 for q in qs):raise Stop('unexpected discovery plan')
    return qs


def save(f,obj):
    f.seek(0);f.write(json.dumps(obj));f.truncate();f.flush();os.fsync(f.fileno())


async def window(index,qs,r,f):
    raw=f.read();s=json.loads(raw) if raw else {'start':time(),'windows':0,'attempts':0,'cache':{}}
    if s.get('pending') or s.get('stop'):raise Stop('incomplete or stopped registration')
    remaining=180-(time()-s['start'])
    if not 1<=remaining<=180 or s['windows']>=5 or s['attempts']>=10:raise Stop('pilot registration budget closed')
    if not 0<=index<len(qs) or index and f'list-{index-1}' not in s['cache']:raise Stop('outside ordered survey')
    # One absolute live-survey wall, including time between invocations. An
    # interrupted DNS, write, malformed response or refusal leaves pending set.
    signal.alarm(min(25,math.floor(remaining)));r.seconds=min(r.seconds,remaining)
    s['pending']=True;s['windows']+=1;save(f,s)
    r.event('registration_window',window=s['windows'],attempts_before=s['attempts'])
    def cache(key):
        data=(PRIVATE/(key+'.json')).read_bytes()
        if digest(data)!=s['cache'][key]:raise Stop('cached response changed')
        return json.loads(data)
    async def get(key,path,params,stage):
        if key in s['cache']:return cache(key)
        if s['attempts']>=10:raise Stop('pilot registration attempts exhausted')
        async with access._locked(HOST,r,registrar=True) as record:
            s['attempts']+=1;save(f,s);r.event('registration_attempt',number=s['attempts'],stage=stage)
            if 'BASEBALL_CROSSREF_IPV4' not in os.environ:
                r.event('resolver_attempt',provider=HOST)
                try:os.environ['BASEBALL_CROSSREF_IPV4']=public_pin(HOST)
                except Exception as exc:raise Stop('fixed resolver preflight failed: '+type(exc).__name__) from None
            data=await source_http._get(HOST,path,params,stage,r,('application/json',),100_000,None,{},source_http.identity(HOST),record)
            if any(e.get('held') for e in r.events):raise Stop('provider allocation not clear')
            obj=json.loads(data)
            if obj.get('status')!='ok' or not isinstance(obj.get('message'),dict):raise Stop('invalid Crossref receipt')
            with (PRIVATE/(key+'.json')).open('xb') as out:out.write(data);out.flush();os.fsync(out.fileno())
            s['cache'][key]=digest(data);return obj
    try:
        listing=await get('list-'+str(index),'/works',{'query.bibliographic':qs[index],'filter':'has-abstract:true','rows':10,'select':'DOI,title'},'discovery')
        if listing.get('message-type')!='work-list' or not isinstance(items:=listing['message'].get('items'),list) or len(items)>10:raise Stop('invalid list')
        for item in items:
            doi=item.get('DOI');
            if not isinstance(doi,str) or len(doi)>180 or not re.fullmatch(r'10\.[0-9]{4,9}/[A-Za-z0-9_()./-]+',doi) or any(seg in ('','.','..') for seg in doi.split('/')):continue
            key='work-'+digest(doi.casefold().encode());
            if key in s['cache']:continue
            work=await get(key,'/works/'+doi,{},'article')
            if work.get('message-type')!='work' or str(work['message'].get('DOI')).casefold()!=doi.casefold():raise Stop('unmatched work')
            break
        s['pending']=False;save(f,s);r.event('registration_window_complete',attempts_total=s['attempts'],windows_total=s['windows'])
    finally:os.environ.pop('BASEBALL_CROSSREF_IPV4',None)


def main():
    os.umask(0o077);signal.alarm(25)
    try:
        qs=clearance()
        if len(sys.argv)!=2 or sys.argv[1] not in tuple(map(str,range(len(qs)))):raise Stop('invalid frozen listing index')
        # Single immutable location, same account as origin lock. No output-dir override.
        fd=os.open(access.directory()/'stateful-01-registration.json',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'r+') as f:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_nlink!=1 or info.st_mode&0o077:raise Stop('unsafe registration ledger')
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            r=Run(seconds=23,web_left=2,db_left=0,tools_left=0,sends_left=0,tokens_left=0,strict_campaign=True,emit=lambda e:print(json.dumps(e),flush=True))
            asyncio.run(window(int(sys.argv[1]),qs,r,f))
    except (Stop,OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        print(json.dumps({'phase':'registration','result':'STOP','reason':str(exc) if isinstance(exc,Stop) else type(exc).__name__}),flush=True);return 1
    finally:signal.alarm(0)
    return 0

if __name__=='__main__':sys.exit(main())
