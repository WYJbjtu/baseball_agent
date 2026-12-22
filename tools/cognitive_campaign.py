"""Local one-shot acceptance launcher. Never pass the reference key to the worker."""
import argparse
import json
import ipaddress
import httpx
import os
from pathlib import Path
import subprocess
import sys

from tools.evaluate_local import restriction
from ballagent import access

ROOT=Path(__file__).resolve().parents[1]
SITES=('www.nps.gov','blogs.loc.gov','unwritten-record.blogs.archives.gov','prologue.blogs.archives.gov')


def public_pin(host):
    # Operator-side, exact-origin DNS confirmation, not application evidence.
    # No redirects, proxy, alternate resolver or rotation. Server identity is
    # still independently TLS-verified by source_http at the actual fetch.
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=4.) as c,c.stream('GET','https://1.1.1.1/dns-query',
            params={'type':'A','name':host},headers={'Accept':'application/dns-json','Accept-Encoding':'identity'}) as r:
        r.raise_for_status()
        if r.headers.get('content-encoding','identity')!='identity' or not r.headers['content-type'].startswith('application/dns-json'):raise ValueError('DNS representation')
        buf=bytearray()
        for chunk in r.iter_raw(4096):
            if len(buf)+len(chunk)>20000:raise ValueError('DNS size')
            buf.extend(chunk)
    obj=json.loads(buf);name=host
    if obj['Status']!=0 or obj['Question'][0]['name'].rstrip('.')!=host:raise ValueError('DNS identity')
    for _ in range(12):
        rr=[x for x in obj['Answer'] if x['name'].lower().rstrip('.')==name.lower()];cn={x['data'].rstrip('.') for x in rr if x['type']==5}
        if not cn:break
        if len(cn)!=1:raise ValueError('DNS ambiguity')
        name=cn.pop()
    else:raise ValueError('CNAME limit')
    ips=[ipaddress.IPv4Address(x['data']) for x in rr if x['type']==1]
    if not ips or not all(ip.is_global and not ip.is_multicast and not ip.is_reserved for ip in ips):raise ValueError('not a public destination')
    return str(ips[0])


def check_capture(prefix,count):
    ev=[json.loads(line) for line in Path(str(prefix)+'-events.jsonl').read_text().splitlines()]
    answers=[json.loads(line) for line in Path(str(prefix)+'-answers.jsonl').read_text().splitlines()]
    if any(map(restriction,ev)):raise SystemExit('previous restriction; no further traffic')
    ids=[a.get('request') for a in answers]; finals=[e['request'] for e in ev if e['event']=='final']
    if (len(ids)!=count or len(set(ids))!=count or not all(ids) or finals!=ids or {e['request'] for e in ev}!=set(ids)
            or not all(a.get('status')==200 and a.get('answer') for a in answers)):
        raise SystemExit('incomplete campaign receipt; no further traffic')


def launch(questions,out,web,count):
    # A registrar can encounter a restriction before there is any worker
    # receipt. Fail closed before reading questions/credentials, creating a
    # capture, or confirming DNS. Never treat such a stop as a scored turn.
    if access.CAMPAIGN_HELD or os.path.lexists(ROOT/'docs/eval/traces/cognitive-access-hold.json') or os.path.lexists(out.parent/'cognitive-access-hold.json'):
        raise SystemExit('external source restriction recorded; campaign held before traffic')
    q=questions.read_text()
    if sum(bool(l.strip()) for l in q.splitlines())!=count:raise ValueError('unexpected campaign size')
    # Fail closed across all campaigns in this evaluation directory (including a partial capture).
    if not out.name.startswith('cognitive-'):raise ValueError('expected cognitive- campaign prefix')
    legacy={'cognitive-pilot':1,'cognitive-final':9,'cognitive-retest':9}
    prefixes={str(p).removesuffix(suffix) for suffix in ('-events.jsonl','-answers.jsonl','-size.json') for p in out.parent.glob('cognitive-*'+suffix)}
    for prefix in prefixes:
        old_count=legacy.get(Path(prefix).name) or json.loads(Path(prefix+'-size.json').read_text())
        if type(old_count) is not int or old_count not in (1,9):raise ValueError('invalid prior campaign size')
        check_capture(prefix,old_count)
    deps=os.environ.get('BASEBALL_EVAL_DEPS','')
    env={'PATH':os.defpath,'PYTHONPATH':str(ROOT)+(os.pathsep+deps if deps else ''),'DEEPSEEK_API_KEY':os.environ['DEEPSEEK_API_KEY'],
         'BASEBALL_ARCHIVE':os.environ['BASEBALL_ARCHIVE'],'BASEBALL_CROSSREF_ENABLED':'1','BASEBALL_WIKI_ENABLED':'0'}
    if web:env.update(BASEBALL_WEB_PUBLISHERS=json.dumps(dict.fromkeys(SITES)),BASEBALL_SEARCH_INDEX='exa')
    cmd=[sys.executable,'-B','-m','tools.evaluate_local','--live','--inspect-web']+(['--web'] if web else [])
    with Path(str(out)+'-size.json').open('x') as sz:json.dump(count,sz)
    with Path(str(out)+'-answers.jsonl').open('x') as a,Path(str(out)+'-events.jsonl').open('x') as e:
        if web:
            pins={h:public_pin(h) for h in (*SITES,'mcp.exa.ai','api.crossref.org')}
            env.update(BASEBALL_WEB_PUBLISHERS=json.dumps({h:pins[h] for h in SITES}),BASEBALL_EXA_IPV4=pins['mcp.exa.ai'],BASEBALL_CROSSREF_IPV4=pins['api.crossref.org'])
        subprocess.run(cmd,cwd=ROOT,env=env,input=q,text=True,stdout=a,stderr=e,check=True,timeout=count*80+8)
    check_capture(out,count)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('phase',choices=['pilot','mixed-pilot','final']);p.add_argument('questions',type=Path);p.add_argument('output_prefix',type=Path)
    a=p.parse_args();launch(a.questions,a.output_prefix,a.phase!='pilot',9 if a.phase=='final' else 1)
