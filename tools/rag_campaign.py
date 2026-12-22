"""Reviewed local-only RAG-01. No register command, destination flags, evaluator key or retry."""
import asyncio
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import signal
import subprocess
import sys
from time import monotonic

from ballagent import agent, knowledge, knowledge_runtime, model
from ballagent.runtime import Run, Stop
from ballagent.stores import ConversationStore
from tools.rag_budget import TURNS, allocation, private_dir, private_file, require, sync_dir

ROOT = Path(__file__).resolve().parents[1]
TRACES = 'docs/eval/traces/'
SHA = r'[0-9a-f]{64}'
PROCESSOR = 'https://api.deepseek.com/chat/completions'
MODEL = 'deepseek-flash'


def account_directory():
    return Path(pwd.getpwuid(os.geteuid()).pw_dir) / '.baseball-agent-rag-01'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args], env={'PATH': os.defpath, 'GIT_OPTIONAL_LOCKS': '0'},
                                   stderr=subprocess.DEVNULL, text=True).strip()


def clearance(phase):
    require(not any(k.startswith(('BASEBALL_', 'POSTGRES_', 'PG', 'DEEPSEEK_')) and k != 'DEEPSEEK_API_KEY'
                    for k in os.environ), 'sanitized environment required')
    require(phase in TURNS and not git('status', '--porcelain', '--untracked-files=all'), 'unclean review checkout')
    prefix = TRACES + 'rag-01-' + phase
    proof = prefix + '-clearance.json'; report = prefix + '-review.md'
    head, pin = git('rev-parse', 'HEAD'), git('rev-parse', 'HEAD^')
    require(git('rev-list', '--parents', '-1', head).split() == [head, pin] and
            set(git('diff', '--name-status', '--no-renames', pin, head).splitlines()) == {'A\t'+proof, 'A\t'+report} and
            0 < (ROOT/report).stat().st_size <= 100_000 and (ROOT/report).is_file() and not (ROOT/report).is_symlink() and
            (ROOT/proof).is_file() and not (ROOT/proof).is_symlink() and (ROOT/proof).stat().st_size <= 4096,
            'no exact independent clearance')
    doc = json.loads((ROOT/proof).read_bytes())
    expected = dict(campaign='rag-01', phase=phase, pin=pin, processor=PROCESSOR, model=MODEL, sources=['editorial','contract'])
    pins = {'questions_sha256','config_sha256','grading_sha256'}
    require(set(doc) == set(expected) | pins and all(doc[k] == v for k,v in expected.items()) and
            all(re.fullmatch(SHA, doc[k]) for k in pins) and (model.MODEL, model.URL) == (MODEL, PROCESSOR),
            'invalid campaign clearance')
    return doc, head


def frozen(root, phase, doc):
    private_dir(root)
    def read(kind):
        with private_file(root/f'{phase}-{kind}.json', 32_768) as f:
            data = f.read()
        require(digest(data) == doc[kind+'_sha256'], 'phase input digest mismatch')
        return json.loads(data)
    qs, config = read('questions'), read('config')
    require(isinstance(qs, list) and 0 < len(qs) <= TURNS[phase] and
            (phase == 'dev' or len(qs) == TURNS['acceptance']), 'unexpected phase size')
    for i, turn in enumerate(qs):
        require(isinstance(turn, dict) and {'question', 'followup'} <= set(turn) <= (
                {'question','followup','rag'} if phase == 'dev' else {'question','followup'})
                and type(turn.get('rag', True)) is bool and type(turn['followup']) is bool
                and (i or not turn['followup']) and isinstance(turn['question'], str) and turn['question'].strip()
                and turn['question'].isprintable() and len(turn['question'].encode()) <= 2400, 'invalid frozen question')
    conditions = [q.get('rag', True) for q in qs]
    ids = [' '.join(q['question'].casefold().split()) for q in qs]
    require(all(not q['followup'] or (ids.count(ids[i]) == 1 and conditions[i] == conditions[i-1])
                for i,q in enumerate(qs)), 'invalid paired or cross-condition followup')
    require(set(config) == {'knowledge_sha256','fingerprint','partitions','input_usd_per_million','output_usd_per_million'}
            and all(re.fullmatch(SHA, config[k]) for k in ('knowledge_sha256','fingerprint')), 'invalid frozen config')
    prices=('input_usd_per_million','output_usd_per_million')
    # If neither rate is verifiable locally, report tokens and unknown USD.
    # Pricing is metadata, not the campaign's authorization or reservation unit.
    for k in (() if all(config[k] is None for k in prices) else prices):
        require(isinstance(config[k], str) and re.fullmatch(r'[0-9]{1,4}(\.[0-9]{1,8})?',config[k])
                and Decimal(config[k]) > 0, 'invalid processor price bound')
    archive = root/'archive'; private_dir(archive); parts = config['partitions']
    require(isinstance(parts, dict) and 1 <= len(parts) <= 9 and set(parts) == {p.name for p in archive.iterdir()},
            'archive differs from frozen set')
    def check(path, cap, checksum):
        require(re.fullmatch(SHA, checksum), 'invalid input digest')
        with private_file(path, cap) as f:
            require(hashlib.file_digest(f, 'sha256').hexdigest() == checksum, 'frozen input changed')
    for name, checksum in parts.items():
        require(re.fullmatch(r'mlb_statcast_(?:201[5-9]|202[0-3])\.parquet', name), 'invalid partition name')
        check(archive/name, 192_000_000, checksum)
    db = root/'knowledge.sqlite3'
    require(not any(root.glob(db.name+'-*')), 'unexpected knowledge database sidecar')
    check(db, 128_000_000, config['knowledge_sha256'])
    require(knowledge.Knowledge(db).status()['fingerprint'] == config['fingerprint'], 'wrong corpus revision')
    return qs, config


class CampaignHalt(Exception):
    """Not a recoverable agent Stop: a failed send cannot trigger a format repair or native success."""

    notice = 'This evaluation stopped before an answer could be delivered. No further request will be made.'


def output(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'w', encoding='utf-8')


def record(stream, payload):
    stream.write(json.dumps(payload, ensure_ascii=False, allow_nan=False)+'\n'); stream.flush(); os.fsync(stream.fileno())


async def turn(question, previous, run, archive):
    async def metered(role, prompt, data, schema, r):
        try:
            return await model.complete(role, prompt, data, schema, r)
        except model.FinalizationReserve:
            # This request-local preflight ran before the campaign meter or wire.
            raise
        except Stop as exc:
            run.event('campaign_model_stop', role=role, reason=str(exc))
            raise CampaignHalt from None
    try:
        return await agent.ask(question, previous=previous, root=archive, run=run, call=metered)
    except CampaignHalt:
        run.event('campaign_terminal', disposition='held', notice=CampaignHalt.notice)
        return CampaignHalt.notice


def execute(root, phase, doc, head, questions, config, budget):
    ids = [digest(' '.join(q['question'].casefold().split()).encode()) for q in questions]
    conditions = [q.get('rag', True) for q in questions]
    budget.begin(phase, ids, head, conditions)
    try:
        # A killed process retains 'active' (and the outstanding upper bound). No restart or resume.
        with output(root/f'{phase}-events.jsonl') as trace, output(root/f'{phase}-outcomes.jsonl') as outcomes:
            sync_dir(root)
            record(trace, {'event':'phase_start','format':'rag-01-v1','clearance':head, **doc,
                           'fingerprint':config['fingerprint'], 'charged_before':budget.state['charged']})
            conversation = ConversationStore(); prior_id = None
            for index, item in enumerate(questions):
                signal.alarm(80)  # OS default action also bounds synchronous file scans, resolver and native code
                started = monotonic(); before = budget.state['charged'].copy()
                r = Run(strict_campaign=True, rag_campaign=budget, web_left=0, db_left=0,
                        emit=lambda e:record(trace, e))
                enabled = conditions[index]
                os.environ['BASEBALL_KNOWLEDGE_ENABLED'] = '1' if enabled else '0'
                require(knowledge_runtime.ready(r) == enabled and tuple(knowledge_runtime.sources(r)) == ('editorial','contract'),
                        'reviewed local retrieval not ready')
                r.event('turn_start', index=index, rag=enabled, previous=prior_id if item['followup'] else None)
                if not item['followup']:
                    conversation.forget('campaign')
                answer = asyncio.run(turn(item['question'], conversation.get('campaign'), r, root/'archive'))
                events = [e['event'] for e in r.events]; final = r.events[-1]
                if final['event'] == 'campaign_terminal':
                    raise CampaignHalt(answer)
                require(answer and final['event'] == 'final' and final['reason'] in ('assessed','needs_user_input') and
                        events.count('final') == events.count('objective_terminal') == 1 and not r.restricted and
                        not set(events).intersection({'campaign_model_stop','composition_limited','model_refusal','http_status','schema_error',
                            'web_resolve','source_allocation','web_send','db_call','db_error','error'}), 'unclean turn delivery')
                counts = [a-b for a,b in zip(budget.state['charged'], before)]
                usage = [e for e in r.events if e['event'] == 'model_usage']
                require(counts[0] > 0 and counts == [events.count('model_send'), sum(e['input_tokens'] for e in usage),
                        sum(e['output_tokens'] for e in usage)] and len(usage) == counts[0], 'incomplete usage receipt')
                usd = (str(sum(counts[i]*Decimal(config[key]) for i,key in [(1,'input_usd_per_million'),(2,'output_usd_per_million')])/1_000_000)
                       if config['input_usd_per_million'] is not None else None)
                record(outcomes, {'format':'rag-01-v1','index':index,'rag':enabled,'request':r.id,'previous':prior_id if item['followup'] else None,
                    'question':item['question'],'answer':answer,'status':r.task.status,'terminal':final['reason'],
                    'elapsed_ms':round((monotonic()-started)*1000),'sends':counts[0],'input_tokens':counts[1],
                    'output_tokens':counts[2],'estimated_usd_at_frozen_rates':usd,'campaign_charged':budget.state['charged']})
                conversation.commit('campaign', item['question'], r); prior_id = r.id
                budget.delivered(); signal.alarm(0)
        budget.close_phase()
    except BaseException:
        budget.hold(); raise
    finally:
        signal.alarm(0)


def launch(phase):
    doc, head = clearance(phase); root = account_directory()
    questions, config = frozen(root, phase, doc)
    os.environ.update(BASEBALL_WEB_ENABLED='0', BASEBALL_PG_ENABLED='0', BASEBALL_KNOWLEDGE_ENABLED='1',
                      BASEBALL_KNOWLEDGE_DB=str(root/'knowledge.sqlite3'))
    with allocation(root) as budget:
        execute(root, phase, doc, head, questions, config, budget)


def main():
    os.umask(0o077)
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in TURNS, 'expected phase dev or acceptance')
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGALRM})
        launch(sys.argv[1])
    except CampaignHalt:
        print(CampaignHalt.notice, file=sys.stderr)
        return 1
    except Exception as exc:
        # Never emit an exception repr, HTTP body, credential, path, question or grade to the console.
        print('RAG-01 stopped: '+(str(exc) if isinstance(exc, Stop) else type(exc).__name__), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
