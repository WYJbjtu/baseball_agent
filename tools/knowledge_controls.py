"""Closed-wire engineering demonstrations on the installed REAL archive and corpus.
The (explicitly scripted) role proposals are not a natural-language model grade.
No provider, DB, DNS, or network use. Never run historical campaign questions.
"""
import asyncio
from collections import Counter
import json
import os
import socket
from time import monotonic
from unittest.mock import patch

from ballagent import agent,archive
from ballagent.domain import Plan,Verdict
from ballagent.runtime import Run
from ballagent.stores import ConversationStore

FIRST='Identify the 2018 AL Cy Young Award winner. Measure his 2018 regular-season four-seam velocity.'
SECOND='Compare 2017 regular-season four-seam speeds for Carlos Carrasco and Corey Kluber. Give a 2017 postseason game appearance for the faster pitcher.'
FOLLOW='What was his 2019 regular-season four-seam velocity?'
PARTIAL='Identify the 2018 AL Cy Young Award winner. Measure his 2001 regular-season four-seam velocity.'

def job(y,name=None,key=None):return {'key':key,'player':name,'year':y,'competition':'regular','metric':'pitch_speed','pitch':'FF'}

async def control(q,store):
    run=Run(knowledge_local=True);calls=Counter();start=monotonic();previous=store.get('thread')
    first=q in (FIRST,PARTIAL);follow=q==FOLLOW
    async def role(name,p,d,s,r):
        calls[name]+=1
        if name=='orchestrator':return s(action='plan' if d['phase']=='initialize' else 'finalize',reason='evidence_ready' if d['phase']=='initialize' else 'no_feasible_path',use_prior_subject=follow)
        if name=='planner':
            if calls[name]>1:return Plan(no_alternative=True)
            parts=q.split('. ');requirements=[{'quote':v,'temporal':'historical','evidence':('original' if i==0 else 'measurement') if first else 'measurement' if i==0 else 'original'} for i,v in enumerate(parts)]
            if follow:return Plan(lookups=[job(2019)],requirements=requirements)
            if first:return Plan(knowledge={'query':'2018 AL Cy Young Award','collection':'history','year':2018},lookups=[job(2001 if q==PARTIAL else 2018)],requirements=requirements)
            return Plan(lookups=[job(2017,'Carlos Carrasco','a'),job(2017,'Corey Kluber','b')],pick={'operands':('a','b'),'direction':'higher'},after_pick=True,knowledge={'query':'Division Series pitching game appearance','collection':'history','year':2017},requirements=requirements)
        if s.__name__=='BranchCheck':return s(direction='higher')
        if name=='judge':
            if follow:return Verdict(findings={'o0':['r0'] if r.results and hasattr(r.results[0],'value') else []})
            if first:
                ix=next((i for i,p in enumerate(r.passages) if p.knowledge and p.knowledge['ref'].startswith('award:cy-young:AL:2018@')),None)
                if ix is None:return Verdict(findings={'o0':[],'o1':[]})
                return Verdict(findings={'o0':[f'p{ix}'],'o1':[f'p{ix}','r0'] if r.results and hasattr(r.results[0],'value') else []},referent={'name':r.passages[ix].knowledge['people'][0][1],'passage':ix})
            sel=r.selection;pid=r.results[sel['subject']].player_id
            ix=next((i for i,p in enumerate(r.passages) if p.knowledge and p.knowledge['ref'].startswith('appearance:') and any(x[0]==pid for x in p.knowledge['people'])),None)
            return Verdict(findings={'o0':['r0','r1'],'o1':[] if ix is None else [f'p{ix}']},verified_pick=True)
        return s()
    text=await agent.ask(q,root=archive.archive_root(),run=run,previous=previous,call=role);store.commit('thread',q,run)
    return {'question':q,'answer':text,'status':run.task.status,'observations':run.published,'retained':(run.memory or {}).get('provenance',{}),'roles_simulated':dict(calls),'elapsed_ms':round((monotonic()-start)*1000),'model_sends':0,'model_tokens':0,'source_http':8-run.web_left,'db_calls':20-run.db_left,'acquisitions':6-run.tools_left,'trace':[e for e in run.events if e['event'] in ('request_context','knowledge_retrieval','artifact','action','coordinate','progress','prompt_context','memory_retention','final')]}

async def guided():
    q='Measure Danny Duffy’s 2019 regular-season four-seam spin rate by batter side.';r=Run(knowledge_local=True)
    async def role(n,p,d,s,r):
        if n=='orchestrator':return s(action='plan' if d['phase']=='initialize' else 'finalize',reason='evidence_ready')
        if n=='planner':return Plan(analysis=True,requirements=[{'quote':q,'temporal':'historical','evidence':'measurement'}])
        if n=='analytics':
            hit=next((h for h in d.get('knowledge_guidance_not_evidence',[]) if h.get('calculable') and h['ref'].startswith('metric:')),None)
            if hit is None:
                from ballagent.runtime import Stop
                raise Stop('no tested registry guidance')
            metric=hit['ref'].split('@')[0].split(':')[1]
            return s(measure={'player':'Danny Duffy','year':2019,'competition':'regular','metric':metric,'pitch':'FF'},group_by='batter_side')
        if n=='judge':return Verdict(findings={'o0':[f'r{i}' for i in range(len(r.results))]})
        return s()
    text=await agent.ask(q,root=archive.archive_root(),run=r,call=role)
    return {'question':q,'answer':text,'status':r.task.status,'observations':r.published,'model_sends':0,'db_calls':20-r.db_left,'source_http':8-r.web_left,'acquisitions':6-r.tools_left,'trace':[e for e in r.events if e['event'] in ('request_context','role','prompt_context','group','assessment','final')]}


async def main():
    os.environ.update(BASEBALL_WEB_ENABLED='0',BASEBALL_PG_ENABLED='0');os.environ.pop('DEEPSEEK_API_KEY',None)
    if archive.archive_root() is None:raise SystemExit('Set BASEBALL_ARCHIVE to the trusted read-only directory.')
    with patch.object(socket.socket,'connect',side_effect=AssertionError('offline')),patch.object(socket,'getaddrinfo',side_effect=AssertionError('offline')):
        s=ConversationStore()
        for q in (FIRST,FOLLOW,SECOND,PARTIAL):
            if q in (SECOND,PARTIAL):s.forget('thread')
            print(json.dumps(await control(q,s),ensure_ascii=False),flush=True)
        if os.getenv('BASEBALL_KNOWLEDGE_ENABLED','1')!='0':print(json.dumps(await guided(),ensure_ascii=False))

if __name__=='__main__':asyncio.run(main())
