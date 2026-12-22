"""RAG-02 only. One registered turn per explicit invocation, never a retry or an acceptance phase."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sys
from time import monotonic

from ballagent import knowledge_runtime, model
from ballagent.runtime import Run, Stop
from ballagent.stores import ConversationStore
from tools import rag_campaign as common
from tools.rag_budget import DurableMeter, directory_lock, private_dir, private_file, require, sync_dir

LIMITS = (40, 120_000, 8_000)
CLOSURE = 'fb1984146f482f8f90e648365120a34047942d7860c3f670a3ad8b0f2569391c'
OLD_REVIEW = '29c34286bca29f2e6ce8163e53421227ec204533'
OLD_RECEIPTS = {'state/ledger.json':'1936f99a3c2ff3e748d42c0c2fe81958d18c402f8855e2ed0ab8b4dfbde8b9e3',
                'dev-events.jsonl':'ef1654a647d5b9d7d4e4c111ca1897e6fe75fd81431883f58223d28c85bb16d2',
                'dev-outcomes.jsonl':'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'}


def sha(path, *, empty=False):
    with private_file(path,64_000_000,allow_empty=empty) as f:return hashlib.file_digest(f,'sha256').hexdigest()


def read_json(path,limit=1_000_000):
    with private_file(path,limit) as f:return json.load(f)


def predecessor(old):
    private_dir(old);private_dir(old/'state')
    for name,digest in OLD_RECEIPTS.items():
        require(sha(old/name,empty=name=='dev-outcomes.jsonl')==digest,'predecessor receipt changed')
    s=read_json(old/'state/ledger.json')
    require((s['clearance'],s['status'],s['phase'],s['charged'],s['pending'],s['completed'])==
            (OLD_REVIEW,'held','dev',[8,17660,779],None,0),'unexpected predecessor state')
    return set(s['questions'])  # fingerprints only; never read retired prompts


def clearance():
    require(set(os.environ)<={'HOME','PATH','LC_CTYPE','DEEPSEEK_API_KEY'} and sys.flags.isolated and sys.dont_write_bytecode,
            'isolated interpreter and sanitized environment required')
    g=common.git;root=common.ROOT
    require(not g('status','--porcelain','--untracked-files=all'),'unclean review checkout')
    proof='docs/eval/traces/rag-02-clearance.json';report='docs/eval/traces/rag-02-review.md'
    head,pin=g('rev-parse','HEAD'),g('rev-parse','HEAD^')
    require(g('rev-list','--parents','-1',head).split()==[head,pin] and
            set(g('diff','--name-status','--no-renames',pin,head).splitlines())=={'A\t'+proof,'A\t'+report} and
            all((root/p).is_file() and not (root/p).is_symlink() and 0<(root/p).stat().st_size<=cap
                for p,cap in ((proof,4096),(report,100_000))),'missing exact RAG-02 review child')
    require(common.digest((root/'docs/eval/traces/rag-01-custodian-closure.md').read_bytes())==CLOSURE,'missing custodian disposition')
    doc=json.loads((root/proof).read_bytes())
    expected=dict(campaign='rag-02',phase='dev',pin=pin,closure_sha256=CLOSURE,processor=common.PROCESSOR,
                  model=common.MODEL,sources=['editorial','contract'],turn_limit=4,limits=list(LIMITS))
    hashes={'questions_sha256','config_sha256','grading_sha256'}
    require(set(doc)==set(expected)|hashes and all(doc[k]==v for k,v in expected.items()) and
            all(re.fullmatch(common.SHA,doc[k]) for k in hashes) and (model.MODEL,model.URL)==(common.MODEL,common.PROCESSOR),
            'invalid successor clearance')
    return doc,head


class DevLedger(DurableMeter):
    limits=LIMITS

    def __init__(self,root,registration,turns,*,register=False):
        self.path=root/'state'/'ledger.json'
        if register:
            require(not any(root.glob('turn-*')) and not any(root.glob('inspect-*')),'prior receipts exist')
            self.path.parent.mkdir(mode=0o700,exist_ok=False);sync_dir(root)
            self.state=dict(version='rag-02-v1',registration=registration,limits=list(LIMITS),turns=turns,
                            completed=0,charged=[0,0,0],pending=None,status='registered',receipts=[])
            self.save()
        else:
            private_dir(self.path.parent);self.state=read_json(self.path,32_768)
            saved=self.state.pop('checksum');require(saved==self.checksum(),'invalid successor ledger checksum')
        s=self.state
        require(s['version']=='rag-02-v1' and s['registration']==registration and s['limits']==list(LIMITS) and
                1<=turns==s['turns']<=4 and len(s['receipts'])==s['completed']<=turns and len(s['charged'])==3 and
                all(type(x) is int and 0<=x<=y for x,y in zip(s['charged'],LIMITS)),'successor registration mismatch')

    def claim(self,number,inspection):
        s=self.state
        require(number==s['completed']+1<=s['turns'] and s['status']==('registered' if number==1 else 'paused') and
                s['pending'] is None and (number==1 or inspection),'not an inspected next turn')
        s.update(status='active',attempt=number,inspection=inspection);self.save()


def clock_domain():
    # Linux CLOCK_MONOTONIC is shared across these short-lived CLI processes
    # only on the same boot and in the same time namespace. Fail closed otherwise.
    return [Path('/proc/sys/kernel/random/boot_id').read_text().strip(),os.readlink('/proc/self/ns/time')]


def restore_conversation(store,saved):
    require(saved['clock_domain']==clock_domain() and 0<saved['expires']-store.clock()<=900,'expired or incompatible continuation')
    store.expiry['dev']=saved['expires']  # the actual ConversationStore deadline, never renewed on import
    store.memory['dev']=saved['memory'];store.context['dev']=saved['context'];store.preferences['dev']=saved['preferences']
    return store.get('dev')


def run_one(root,b,number,qs):
    s=b.state;item=qs[number-1];inspected=None;conversation=ConversationStore();previous=None
    require(number==s['completed']+1<=s['turns'] and s['pending'] is None and
            s['status']==('registered' if number==1 else 'paused'),'allocation cannot start requested turn')
    # Verify completed receipts before reading context or accepting an inspection. Index/filenames are native.
    for i,receipt in enumerate(s['receipts'],1):
        for kind,digest in receipt.items():require(sha(root/f'turn-{i}-{kind}.jsonl')==digest,'changed prior receipt')
    if number>1:
        n=number-1;review_path=root/f'inspect-{n}.json';decision=read_json(review_path,16_384)
        require(decision=={'decision':'continue','clearance':s['registration']['head'],'turn':n,
                           'receipts':s['receipts'][-1]},'inspection has not accepted preceding turn')
        inspected=sha(review_path)
        if item['followup']:
            prev=read_json(root/f'turn-{n}-outcome.jsonl');saved=prev['continuation']
            require(saved is not None and prev['rag']==item.get('rag',True),'incompatible continuation')
            previous=restore_conversation(conversation,saved);require(previous is not None and previous['conversation_context']['request']==prev['request'],'invalid continuation')
    b.claim(number,inspected)  # fsynced before opening model-capable turn
    try:
        start=monotonic();before=s['charged'].copy();signal.alarm(80)
        events_path=root/f'turn-{number}-events.jsonl';answer_path=root/f'turn-{number}-outcome.jsonl'
        with common.output(events_path) as stream:
            sync_dir(root);r=Run(strict_campaign=True,rag_campaign=b,web_left=0,db_left=0,emit=lambda e:common.record(stream,e))
            enabled=item.get('rag',True);os.environ['BASEBALL_KNOWLEDGE_ENABLED']='1' if enabled else '0'
            require(knowledge_runtime.ready(r)==enabled and tuple(knowledge_runtime.sources(r))==('editorial','contract'),'wrong processor view')
            r.event('turn_start',number=number,rag=enabled,previous=(previous or {}).get('conversation_context',{}).get('request'),clearance=s['registration']['head'])
            answer=asyncio.run(common.turn(item['question'],previous,r,root/'archive'))
        events=[e['event'] for e in r.events];final=r.events[-1]
        require(answer and final['event']=='final' and final['reason'] in ('assessed','needs_user_input') and
                events.count('objective_terminal')==events.count('final')==1 and not r.restricted and
                not set(events)&{'campaign_terminal','campaign_model_stop','composition_limited','model_refusal','http_status',
                                 'schema_error','web_resolve','web_send','source_allocation','db_call','db_error','error'},'unclean turn; no continuation')
        costs=[x-y for x,y in zip(s['charged'],before)];usage=[e for e in r.events if e['event']=='model_usage']
        require(s['pending'] is None and costs==[len(usage),sum(e['input_tokens'] for e in usage),sum(e['output_tokens'] for e in usage)] and
                len(usage)==events.count('model_send')>0,'unreconciled send or usage')
        continuation=None
        if number<len(qs) and qs[number]['followup']:
            conversation.commit('dev',item['question'],r)
            continuation=dict(expires=conversation.expiry['dev'],clock_domain=clock_domain(),memory=conversation.memory['dev'],context=conversation.context['dev'],preferences=conversation.preferences.get('dev',[]))
        with common.output(answer_path) as stream:
            common.record(stream,dict(turn=number,request=r.id,rag=enabled,question=item['question'],answer=answer,status=r.task.status,
                                      terminal=r.task.terminal,final=final,usage=costs,elapsed_ms=round((monotonic()-start)*1000),
                                      requirements=r.task.view(),continuation=continuation))
        sync_dir(root);s['receipts'].append(dict(events=sha(events_path),outcome=sha(answer_path)))
        s.update(completed=number,status='complete' if number==len(qs) else 'paused');b.save()
    except BaseException:
        s['status']='held';b.save();raise
    finally:signal.alarm(0)


def launch(command):
    doc,head=clearance();old=common.account_directory();old_ids=predecessor(old);root=old.with_name('.baseball-agent-rag-02')
    with directory_lock(root):
        qs,_=common.frozen(root,'dev',doc);ids=[common.digest(' '.join(q['question'].casefold().split()).encode()) for q in qs]
        require(1<=len(qs)<=4 and qs[0].get('rag',True) and not qs[0]['followup'] and old_ids.isdisjoint(ids) and
                len(set(zip(ids,(q.get('rag',True) for q in qs))))==len(qs),'invalid first turn or reused material')
        registration=dict(head=head,proof=doc,predecessor=OLD_REVIEW,receipts=OLD_RECEIPTS)
        b=DevLedger(root,registration,len(qs),register=command=='register')
        if command=='retire':
            require(b.state['status'] in ('registered','paused') and b.state['pending'] is None,'cannot retire interrupted allocation')
            b.state['status']='retired';b.save()
        elif command!='register':
            require(os.getenv('DEEPSEEK_API_KEY'),'approved credential unavailable')
            os.environ.update(BASEBALL_WEB_ENABLED='0',BASEBALL_PG_ENABLED='0',BASEBALL_KNOWLEDGE_DB=str(root/'knowledge.sqlite3'),
                              BASEBALL_KNOWLEDGE_ENABLED='1' if qs[int(command)-1].get('rag',True) else '0')
            run_one(root,b,int(command),qs)
        print(f"RAG-02 {b.state['status']}; delivered {b.state['completed']}/{len(qs)}; charged {b.state['charged']}")


def main():
    os.umask(0o077)
    try:
        require(len(sys.argv)==2 and sys.argv[1] in ('register','1','2','3','4','retire'),'expected register, one turn number, or retire')
        signal.signal(signal.SIGALRM,signal.SIG_DFL);signal.pthread_sigmask(signal.SIG_UNBLOCK,{signal.SIGALRM})
        launch(sys.argv[1])
    except Exception as exc:
        print('RAG-02 stopped: '+(str(exc) if isinstance(exc,Stop) else type(exc).__name__),file=sys.stderr);return 1
    return 0


if __name__=='__main__':sys.exit(main())
