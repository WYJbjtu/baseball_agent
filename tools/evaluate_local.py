"""One small local API sample. Supply ONLY questions on stdin; a blank line starts a fresh thread."""
import argparse
import asyncio
import json
import os
import sys
from time import monotonic

import httpx

from ballagent import access, api, delivery, model, web


def inspect_worker(pipe,request,run,previous):
    """Public evaluation only. Observe unmodified decisions; halt before another send on restriction."""
    class HaltSample(Exception): pass
    run.strict_campaign=True
    ask = delivery.ask
    async def observe(role,prompt,data,schema,run):
        if any(map(restriction,run.events)):
            raise HaltSample  # including a would-be Judge send after a restricted follow-up
        if role=='judge' and 'passages' in data:
            run.event('eval_passages',passages=data['passages'])
        plan = await model.complete(role,prompt,data,schema,run)
        if role=='planner':
            run.event('eval_decision',action='read' if plan.read is not None else 'search' if plan.search else
                      'research' if plan.research else 'analysis' if plan.analysis else 'rank' if plan.rank else 'lookup' if plan.lookups else 'stop',read=plan.read,source=plan.source,
                      candidates=data.get('candidates',[]))
        return plan
    async def inspected(*args,**kw):
        try:
            answer=await ask(*args,**kw,call=observe)
        except HaltSample:
            run.event('final',reason='evaluation_restriction',method='direct')
            answer='Evaluation stopped on a source restriction. No further requests were sent.'
        if run.discoveries:
            # A routine objective may never send the catalog back through Planner.
            run.event('eval_web_artifacts',searches=[{'source':d.source,'leads':d.leads} for d in run.discoveries],
                      documents=web.candidates(run))
        return answer
    delivery.ask = inspected
    delivery._worker(pipe,request,run,previous)


def restriction(event):
    return (event['event'] in ('http_status','model_refusal') or event.get('refused') or
            event['event']=='final' and event.get('reason') in ('deadline','worker_unavailable','worker_error','evaluation_restriction') or
            event['event']=='read_stop' and any(word in event['reason'] for word in ('restrict','refused','policy')))


async def sample(lines, web=False, inspect=False, pg=False):
    if access.CAMPAIGN_HELD:raise SystemExit('external source restriction recorded; campaign held before traffic')
    os.environ.update(BASEBALL_WEB_ENABLED='1' if web else '0',BASEBALL_PG_ENABLED='1' if pg else '0')
    actual,worker=delivery.deliver,delivery._worker
    if inspect: delivery._worker=inspect_worker  # spawn imports a fresh, unpatched delivery module
    halt=False
    def observed(question,run,**kw):
        nonlocal halt
        answer=actual(question,run,**kw)
        for event in run.events:
            if restriction(event): halt=True
            print(json.dumps(event),file=sys.stderr,flush=True)
        return answer
    delivery.deliver=observed  # parent-side observer only; worker executes unmodified production code
    try:
        transport=httpx.ASGITransport(app=api.create_app(),client=('127.0.0.1',12345))
        async with httpx.AsyncClient(transport=transport,base_url='http://127.0.0.1:8765') as client:
            thread=None
            for question in lines:
                if not question:
                    thread=None; continue
                started=monotonic()
                reply=await client.post('/api/ask',headers={'X-Baseball-Desk':'1','Origin':'http://127.0.0.1:8765'},
                                        json={'question':question,'thread':thread})
                body=reply.json(); thread=body.pop('thread',None)
                print(json.dumps({'status':reply.status_code,'elapsed_ms':round((monotonic()-started)*1000),**body}),flush=True)
                if halt or reply.status_code!=200 or not body.get('answer'): break  # inspect before permitting another evaluation turn
    finally:
        delivery.deliver,delivery._worker=actual,worker


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',required=True,action='store_true',help='allow actual configured model sends')
    parser.add_argument('--web',action='store_true',help='also allow bounded public source retrieval')
    parser.add_argument('--inspect-web',action='store_true',help='public evaluation only: include candidate labels and Judge passage inputs in local trace')
    parser.add_argument('--local-reader',action='store_true',help='allow the existing guarded PostgreSQL reader')
    args=parser.parse_args()
    if access.CAMPAIGN_HELD:raise SystemExit('external source restriction recorded; campaign held before traffic')
    lines=sys.stdin.read(24576).splitlines()
    if not 1<=sum(bool(q) for q in lines)<=9 or any(len(q.encode())>2400 for q in lines):
        raise SystemExit('Supply one to nine bounded questions, not reference answers.')
    asyncio.run(sample(lines,args.web,args.inspect_web,args.local_reader))
