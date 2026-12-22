"""One fixed ledger for ordinary iterative debugging. No evaluator or acceptance mode."""
import asyncio
import json
import os
import signal
import sys
from time import monotonic

from ballagent import agent, knowledge, knowledge_runtime, model
from ballagent.runtime import Run, Stop
from tools import rag_campaign as common
from tools import rag_development as old
from tools.rag_budget import DurableMeter, directory_lock, private_dir, private_file, require, sync_dir

NAME = 'mvp-local-dev-3'
TURNS = 2
PER_TURN = [11, 36_000, 3_000]
CAPS = [TURNS * n for n in PER_TURN]
PREVIOUS = {'state/ledger.json':'098078d3bdb0a73c84f4a4e9a79f15a792b123eaf50c3ca3484aa507e61ce074',
            'turn-1-events.jsonl':'602665cb1ef16e52557f64b2c59a06da0858b4028b083a33283816d4bf931e4d',
            'turn-1-outcome.jsonl':'d2e5efe0db72761adaec5fb67154986fd09f561a59134c327c45768da43634c8'}
CLOSURE = '53c1cde4fca1eff2cc245b911c6a1ef4639037558733b740f23f8b28e7cb3e8f'
HELD = {'state/ledger.json':'b4c5368ed3a0eb79e25f974f5fe1e4bc856b6be9c81c8bc88c9fb75701aa4df2',
        'turn-5-events.jsonl':'982fb1e38287749810e07f04958a42c28b370b48cddca722841f2a54981077b6'}
CONFIG = '7b086b9b13c8369cb4f7c9dd3cab140dfd2f23935bc9f2d461697ab78b6d7b26'
DISPOSITION = 'dadd1c9447c70a637259597a498138103f092f9f553960ec6554c0a1033794f0'
RAG02 = {'state/ledger.json': '0950cc3f526e3ab3968ec54ccc1003babf91982d1b8d5d0e8de4878296db16d2',
         'turn-1-events.jsonl': '7f63be92976c983ea7da3987b5edc633da14c97293d10834eed3d0bddaf80078',
         'turn-1-outcome.jsonl': 'bf6c50c54933389dc4435b3b750c652945e5ed1e3ce8e3767848940b9eda1a5a'}


def clearance():
    g = common.git
    require(sys.flags.isolated and sys.dont_write_bytecode and
            set(os.environ) <= {'HOME','PATH','LC_CTYPE','DEEPSEEK_API_KEY'}, 'isolated launcher required')
    require(not g('status','--porcelain','--untracked-files=all'), 'unclean development checkout')
    head, pin = g('rev-parse','HEAD'), g('rev-parse','HEAD^')
    proof = f'docs/engineering/clearance/{pin}.json'
    require(g('rev-list','--parents','-1',head).split() == [head,pin] and
            g('diff','--name-status','--no-renames',pin,head) == 'A\t'+proof, 'independent pin clearance required')
    path = common.ROOT/proof
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 8192, 'unsafe review file')
    doc = json.loads(path.read_bytes())
    question_hash = doc.pop('question_sha256'); after = doc.pop('after_outcome')
    def digest_shape(value):
        return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value)
    require(digest_shape(question_hash) and (after is None or digest_shape(after)), 'invalid review binding')
    require(isinstance(doc.pop('review'),str) and doc == dict(decision='GO', pin=pin, allocation=NAME,
            limits=[TURNS,*CAPS], per_turn=PER_TURN, config_sha256=CONFIG) and
            (model.MODEL, model.URL) == (common.MODEL, common.PROCESSOR), 'wrong execution clearance')
    return head, question_hash, after


def check_inputs(root, predecessor):
    for path, digest in [('docs/engineering/MVP_DEVELOPMENT.md', DISPOSITION),
                         ('docs/eval/traces/rag-01-custodian-closure.md', old.CLOSURE),
                         ('docs/engineering/MVP_SUCCESSOR.md', CLOSURE)]:
        require(common.digest((common.ROOT/path).read_bytes()) == digest, 'missing allocation disposition')
    old.predecessor(predecessor)
    retired = predecessor.with_name('.baseball-agent-rag-02')
    private_dir(retired); private_dir(retired/'state')
    require(all(old.sha(retired/k) == v for k,v in RAG02.items()), 'retired receipts changed')
    held = predecessor.with_name('.baseball-agent-mvp-dev')
    private_dir(held); private_dir(held/'state')
    require(all(old.sha(held/k) == v for k,v in HELD.items()), 'closed development receipts changed')
    for n, pair in enumerate(old.read_json(held/'state/ledger.json')['receipts'], 1):
        require(all(old.sha(held/f'turn-{n}-{k}.jsonl') == v for k,v in pair.items()), 'closed turn changed')
    complete = predecessor.with_name('.baseball-agent-mvp-dev-2')
    private_dir(complete); private_dir(complete/'state')
    require(all(old.sha(complete/k)==v for k,v in PREVIOUS.items()), 'completed predecessor changed')
    require(not (root/'dev-config.json').stat().st_mode & 0o222 and old.sha(root/'dev-config.json') == CONFIG,
            'wrong input manifest')
    config = old.read_json(root/'dev-config.json'); archive = root/'archive'; db = root/'knowledge.sqlite3'
    private_dir(archive)
    require({p.name for p in archive.iterdir()} == set(config['partitions']) and not any(root.glob('knowledge.sqlite3-*')),
            'unexpected data inputs')
    for path,digest in [(db,config['knowledge_sha256']), *((archive/n,v) for n,v in config['partitions'].items())]:
        require(path.stat().st_mode & 0o222 == 0 and old.sha(path) == digest, 'wrong read-only data edition')
    require(knowledge.Knowledge(db).status()['fingerprint'] == config['fingerprint'], 'unexpected corpus edition')


def reviewed_question(root, digest):
    with private_file(root/'question.txt',2401) as f:
        raw=f.read()
        require(not os.fstat(f.fileno()).st_mode & 0o222 and common.digest(raw)==digest, 'question differs from clearance')
    question=raw.decode().removesuffix('\n')
    require(question.strip() and question.isprintable() and len(question.encode())<=2400,'one bounded question required')
    return question


class Ledger(DurableMeter):
    @property
    def limits(self):
        # DurableMeter compares the proposed cumulative charge to these absolute
        # ceilings. Unused turn-one tokens never enlarge the second turn.
        return [min(total, start+per) for total,start,per in zip(CAPS,self.state['start_charge'],PER_TURN,strict=True)]

    settle_on_completion = True  # Legacy evaluation ledgers keep their original contract.

    def reserve(self, input_bound, output_bound):
        try:
            super().reserve(input_bound, output_bound)
        except Stop as exc:
            if str(exc) != 'campaign budget exhausted':
                raise
            # No charge or wire attempt: deliver what has already been assessed.
            raise model.FinalizationReserve('development allocation limit') from None

    def __init__(self, root, head, register=False):
        self.path = root/'state'/'ledger.json'
        if register:
            require(not any(root.glob('turn-*')), 'prior turn exists')
            self.path.parent.mkdir(mode=0o700); sync_dir(root)
            self.state = dict(allocation=NAME, turns=TURNS, limits=CAPS, per_turn=PER_TURN, head=head, completed=0,
                              status='ready', charged=[0,0,0], pending=None, receipts=[])
            self.save()
        else:
            private_dir(self.path.parent); self.state = old.read_json(self.path)
            checksum = self.state.pop('checksum'); require(self.checksum() == checksum, 'invalid ledger checksum')
        s = self.state
        require(s['allocation']==NAME and s['limits']==CAPS and s['per_turn']==PER_TURN and s['turns']==TURNS and
                0<=s['completed']==len(s['receipts'])<=TURNS and len(s['charged'])==3 and
                all(type(n) is int and 0<=n<=cap for n,cap in zip(s['charged'],CAPS)) and
                common.git('merge-base',s['head'],head)==s['head'], 'allocation or clearance history mismatch')
        for i, receipt in enumerate(s['receipts'],1):
            require(receipt == {k:old.sha(root/f'turn-{i}-{k}.jsonl') for k in ('events','outcome')}, 'prior receipt changed')

    def claim(self, head, after=None):
        s = self.state
        first = s['completed']==0 and s['status']=='ready' and after is None
        second = (s['completed']==1 and s['status']=='awaiting_inspection' and head!=s['head'] and
                  after==s['receipts'][0]['outcome'])
        require(s['pending'] is None and (first or second), 'no authorized turn')
        s.update(status='active', head=head, attempt=s['completed']+1, start_charge=s['charged'].copy()); self.save()


async def observed(role, prompt, data, schema, run):
    # Private development receipt: only the validated role contract, never raw
    # provider messages, reasoning_content, transport headers or environment.
    if role=='composer':run.event('composer_input', payload=data)
    try:
        value = await model.complete(role,prompt,data,schema,run)
    except model.ResponseSchemaError:
        if run.rag_campaign.state['pending'] is not None:
            raise common.CampaignHalt from None
        raise
    except model.FinalizationReserve:
        raise
    except Stop as exc:
        run.event('development_stop', role=role, reason=str(exc)); raise common.CampaignHalt from None
    if role=='judge':
        run.event('judge_output', contract=schema.__name__, value=value.model_dump(exclude_unset=True),
                  outcomes=data.get('outcomes'), passages={f'p{i}':p.knowledge['ref'] for i,p in enumerate(run.passages)})
    else:
        run.event('role_output', role=role, contract=schema.__name__, value=value.model_dump(exclude_unset=True))
    return value


def execute(root, ledger, head, question, after=None):
    s = ledger.state; n = s['completed']+1
    os.environ.update(BASEBALL_WEB_ENABLED='0', BASEBALL_PG_ENABLED='0', BASEBALL_KNOWLEDGE_ENABLED='1',
                      BASEBALL_KNOWLEDGE_DB=str(root/'knowledge.sqlite3'))
    ledger.claim(head,after); before=s['charged'].copy(); start=monotonic(); signal.alarm(80)
    events_path=root/f'turn-{n}-events.jsonl'; answer_path=root/f'turn-{n}-outcome.jsonl'
    try:
        with common.output(events_path) as stream:
            sync_dir(root)
            r=Run(strict_campaign=True,rag_campaign=ledger,web_left=0,db_left=0,emit=lambda e:common.record(stream,e))
            require(knowledge_runtime.ready(r) and tuple(knowledge_runtime.sources(r))==('editorial','contract'), 'wrong processor view')
            r.event('turn_start',turn=n,clearance=head,previous=None)
            answer=asyncio.run(agent.ask(question,root=root/'archive',run=r,call=observed))
        events=[e['event'] for e in r.events]; usage=[e for e in r.events if e['event']=='model_usage']
        costs=[a-b for a,b in zip(s['charged'],before)]
        require(not r.restricted and s['pending'] is None and costs==[len(usage),sum(e['input_tokens'] for e in usage),
                sum(e['output_tokens'] for e in usage)] and len(usage)==events.count('model_settled')==events.count('model_send')>0 and
                not set(events)&{'development_stop','model_refusal','http_status','web_resolve','source_allocation','web_send','db_call','error'} and
                all(0<=n<=cap for n,cap in zip(costs,PER_TURN,strict=True)) and
                answer and events[-1]=='final' and events.count('final')==1, 'unsafe or unreconciled delivery')
        with common.output(answer_path) as stream:
            common.record(stream, dict(request=r.id, question=question, answer=answer, requirements=r.task.view(),
                terminal=r.task.terminal, status=r.task.status, usage=costs,
                elapsed_ms=round((monotonic()-start)*1000), clearance=head))
        sync_dir(root); s['receipts'].append(dict(events=old.sha(events_path),outcome=old.sha(answer_path)))
        s.update(completed=n,status='complete' if n==TURNS else 'awaiting_inspection'); ledger.save()
        print(answer)
    except BaseException:
        s['status']='held'; ledger.save(); raise
    finally:signal.alarm(0)


def main():
    os.umask(0o077)
    try:
        command=sys.argv[1]; require(command in ('register','ask','retire'), 'unknown operation')
        head,digest,after=clearance(); predecessor=common.account_directory(); root=predecessor.with_name('.baseball-agent-mvp-dev-3')
        signal.signal(signal.SIGALRM,signal.SIG_DFL); signal.pthread_sigmask(signal.SIG_UNBLOCK,{signal.SIGALRM})
        with directory_lock(root):
            check_inputs(root,predecessor); question=reviewed_question(root,digest)
            require(command!='register' or after is None, 'continuation clearance cannot register')
            b=Ledger(root,head,command=='register')
            if command=='retire':
                require(b.state['status'] in ('ready','awaiting_inspection') and b.state['pending'] is None,'cannot retire interrupted attempt')
                b.state['status']='retired'; b.save()
            elif command=='ask':
                require(os.getenv('DEEPSEEK_API_KEY'), 'configured processor key unavailable')
                execute(root,b,head,question,after)
            print(f"{NAME}: {b.state['status']}; {b.state['completed']}/{TURNS} delivered; charged {b.state['charged']}",file=sys.stderr)
    except Exception as exc:
        print('Development stopped: '+(str(exc) if isinstance(exc,Stop) else type(exc).__name__),file=sys.stderr); return 1
    return 0
