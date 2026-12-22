"""RAG-01 uses synthetic clearances, private copies and MockTransport, never a live allocation."""
import asyncio
import json
import subprocess

import httpx
import pytest

from ballagent import access, knowledge_build, knowledge_runtime, model, pg, source_http, web
from ballagent.domain import Plan
from ballagent.runtime import Passage, Run, Stop
from tools import rag_campaign as rag
from tools.rag_budget import allocation, LIMIT
from test_cognitive import file as partition, measure


def private(path, data):
    path.write_bytes(json.dumps(data).encode()); path.chmod(0o600)
    return rag.digest(path.read_bytes())


@pytest.fixture
def inputs(tmp_path):
    archive = tmp_path/'archive'; archive.mkdir(mode=0o700); partition(archive)
    db = tmp_path/'knowledge.sqlite3'; knowledge_build.build(db); db.chmod(0o600)
    part = archive/'mlb_statcast_2017.parquet'; part.chmod(0o600)
    cfg = {'knowledge_sha256':rag.digest(db.read_bytes()),'partitions':{part.name:rag.digest(part.read_bytes())},
           'fingerprint':rag.knowledge.Knowledge(db).status()['fingerprint'],
           'input_usd_per_million':'1','output_usd_per_million':'2.50'}
    questions = [{'question':'Define OBP for the fixture.', 'followup':False},
                 {'question':'What does that same passage say?', 'followup':True},
                 {'question':'Define on-base percentage separately.', 'followup':False}]
    doc = {'campaign':'rag-01','phase':'dev','pin':'0'*40,'processor':model.URL,'model':model.MODEL,
           'sources':['editorial','contract'],'grading_sha256':'1'*64,
           'config_sha256':private(tmp_path/'dev-config.json',cfg),'questions_sha256':private(tmp_path/'dev-questions.json',questions)}
    return questions, cfg, doc


def reply(out, *, headers=None, usage=None):
    body = {'choices':[{'finish_reason':'stop','message':{'content':json.dumps(out)}}],
            'usage':usage if usage is not None else {'prompt_tokens':100,'completion_tokens':10,'total_tokens':110}}
    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(body).encode()), headers=headers)


def transport(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:client(transport=httpx.MockTransport(handler),**kw))
    monkeypatch.setenv('DEEPSEEK_API_KEY','test-only-not-a-secret')


def review_seam(tmp_path, monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(tmp_path/'knowledge.sqlite3'))
    assert not knowledge_runtime.ready(Run(strict_campaign=True))


def test_ordinary_ask_linked_followup_and_reset(inputs, tmp_path, monkeypatch):
    qs,cfg,doc=inputs; review_seam(tmp_path,monkeypatch); seen=[]; prior=[]
    def server(req):
        assert str(req.url)==model.URL and req.method=='POST'
        body=json.loads(req.content); messages=body['messages']; d=json.loads(messages[1]['content'])
        ledger=json.loads((tmp_path/'state/ledger.json').read_text()); seen.append(len(req.content))
        assert ledger['pending']==[len(req.content)+512, model.OUTPUT] and ledger['charged'][0]==len(seen)
        if 'phase' in d:
            if d['phase']=='initialize':prior.append(d['memory_available'])
            return reply({'action':'plan' if d['phase']=='initialize' else 'finalize','reason':'evidence_ready','use_prior_subject':True})
        if 'request_parts' in d:
            assert d['available_sources']==[] and 'shared_knowledge' in d
            return reply({'knowledge':{'query':'OBP','collection':'metric'}})
        if 'passages' in d:
            assert all(p['knowledge']['source'] in ('editorial','contract') for p in d['passages'])
            return reply({'findings':{'o0':['p0']}})
        assert 'evidence_lines' in d; return reply({})
    transport(monkeypatch,server)
    with allocation(tmp_path) as b:rag.execute(tmp_path,'dev',doc,'h',qs,cfg,b)
    assert prior==[False,True,False]
    ev=[json.loads(l) for l in (tmp_path/'dev-events.jsonl').read_text().splitlines()]
    outcomes=[json.loads(l) for l in (tmp_path/'dev-outcomes.jsonl').read_text().splitlines()]
    assert any(e['event']=='reuse_citation' for e in ev) and any(e['event']=='prompt_context' and e['contract']=='Plan' for e in ev)
    assert any(e['event']=='role' and e['purpose'] for e in ev)
    assert all('HBP' in o['answer'] and o['status']=='supported' and o['estimated_usd_at_frozen_rates'] for o in outcomes)
    assert [o['previous'] for o in outcomes]==[None,outcomes[0]['request'],None]
    assert b.state['status']=='complete' and b.state['charged']==[len(seen),100*len(seen),10*len(seen)]
    assert 'test-only-not-a-secret' not in str([ev,outcomes,b.state])
    with allocation(tmp_path) as reopened, pytest.raises(Stop): reopened.begin('dev',['new'],'h')


@pytest.mark.parametrize('failure',['schema','429','refusal','timeout','usage','total','pause'])
def test_one_bad_response_stops_all_turns(inputs,tmp_path,monkeypatch,failure):
    qs,cfg,doc=inputs;review_seam(tmp_path,monkeypatch);seen=[]
    def server(req):
        seen.append(len(req.content))
        if failure=='schema':return reply({'malformed':'DO-NOT-LOG'})
        if failure=='429':return httpx.Response(429)
        if failure=='refusal':return httpx.Response(200,stream=httpx.ByteStream(b'{"choices":[{"message":{"refusal":"DO-NOT-LOG"}}]}'))
        if failure=='timeout':raise httpx.ReadTimeout('DO-NOT-LOG')
        valid={'action':'plan','reason':'evidence_ready'}
        if failure=='pause':return reply(valid,headers={'retry-after':'1'})
        return reply(valid,usage={'prompt_tokens':True if failure=='usage' else 10,'completion_tokens':5,'total_tokens':1000})
    transport(monkeypatch,server)
    with allocation(tmp_path) as b,pytest.raises(rag.CampaignHalt) as halted:rag.execute(tmp_path,'dev',doc,'h',qs,cfg,b)
    assert str(halted.value)==rag.CampaignHalt.notice
    events=[json.loads(l) for l in (tmp_path/'dev-events.jsonl').read_text().splitlines()]
    assert events[-1]['event']=='campaign_terminal' and events[-1]['notice']==str(halted.value)
    assert not any(e['event']=='final' for e in events)
    assert len(seen)==1 and b.state['charged']==[1,seen[0]+512,model.OUTPUT] and b.state['status']=='held'
    assert b.state['pending']==[seen[0]+512,model.OUTPUT] and b.state['completed']==0
    assert not (tmp_path/'dev-outcomes.jsonl').read_text()
    assert 'DO-NOT-LOG' not in (tmp_path/'dev-events.jsonl').read_text()
    with allocation(tmp_path) as reopened,pytest.raises(Stop): reopened.begin('acceptance',['different'],'h')


@pytest.mark.parametrize('campaign',[False,True])
@pytest.mark.parametrize('capacity',['known shortfall','growing revision','native composition','specialist shortfall','specialist quota','oversize revision','oversize composer','oversize specialist'])
def test_assessed_exhaustion_terminal(inputs,tmp_path,monkeypatch,campaign,capacity):
    # Inject precise turn-local edges at the serialized size of this revision,
    # not at a magic prompt size. This never changes campaign accounting.
    _,cfg,doc=inputs; review_seam(tmp_path,monkeypatch); runs=[]; sent=[]
    q='Measure Ella Cruz’s cutter speed. Identify the uniform sponsor.'
    def new_run(**kw):
        r=Run(tokens_left=40_000 if capacity=='specialist shortfall' else 100_000,**kw)
        if capacity=='specialist quota':r.role_calls['analytics']=2
        runs.append(r); return r
    monkeypatch.setattr(rag,'Run',new_run)
    if capacity.startswith('oversize'):
        build=rag.agent.Prompts.build
        def oversized(self,role,data,schema):
            if (capacity=='oversize specialist' and role=='web_research' or
                    self.run.assessment and (role=='planner' or capacity=='oversize composer' and role=='composer')):
                data={**data,'oversize_fixture':'x'*48_000}
            return build(self,role,data,schema)
        monkeypatch.setattr(rag.agent.Prompts,'build',oversized)
    def server(req):
        r=runs[0]; role=r.events[-1]['role']; sent.append(role)
        data=json.loads(json.loads(req.content)['messages'][1]['content'])
        if role=='orchestrator':
            if data['phase']=='initialize':return reply({'action':'plan','reason':'dependent_work'})
            assert data['phase']=='batch assessed' and r.task.status=='partial'
            last=next(e['bytes'] for e in r.events if e['event']=='model_send' and e['role']=='planner')
            if capacity=='growing revision':r.tokens_left=last+512+model.OUTPUT+13800
            if capacity=='native composition':r.tokens_left=1
            if capacity=='known shortfall':
                assert not data['can_replan']
                return reply({'action':'inspect','refs':['r0'],'reason':'evidence_ready'})
            return reply({'action':'plan','reason':'change_strategy'})
        if role=='planner':
            assert sent.count('planner')==1
            plan={'lookups':[measure('Ella Cruz')],'outcome_ids':[0,1]}
            if capacity=='known shortfall':
                r.tokens_left=len(req.content)+512+model.OUTPUT+13800-1
                plan.update(revisit=True)
            if capacity.startswith('specialist'):
                plan.update(analysis=True,research=True,revisit=True)
            if capacity=='oversize specialist':plan.update(research=True)
            return reply(plan)
        if role=='judge':return reply({'findings':{'o0':['r0'],'o1':[]}})
        assert role=='composer'; return reply({'lead':[{'text':'Unchecked commentary.','basis':[0]}]})
    transport(monkeypatch,server)
    if campaign:
        qs=[{'question':q,'followup':False}]
        doc=doc|{'questions_sha256':private(tmp_path/'dev-questions.json',qs)}
        assert rag.frozen(tmp_path,'dev',doc)==(qs,cfg)
        with allocation(tmp_path) as b:rag.execute(tmp_path,'dev',doc,'h',qs,cfg,b)
        assert b.state['status']=='complete' and b.state['pending'] is None and b.state['completed']==1
        assert b.state['charged']==[len(sent),100*len(sent),10*len(sent)]
        answer=json.loads((tmp_path/'dev-outcomes.jsonl').read_text())['answer']
    else:
        answer=asyncio.run(rag.agent.ask(q,root=tmp_path/'archive',run=new_run(),call=model.complete))
    r=runs[0]; events=[e['event'] for e in r.events]
    assert '81.00 mph' in answer and 'Not established: “Identify the uniform sponsor.”' in answer
    assert 'Unchecked commentary' not in answer
    assert events.count('objective_terminal')==events.count('final')==1
    assert r.task.status=='partial' and r.task.terminal=='resource_limit' and r.events[-1]['reason']=='assessed'
    if 'specialist' in capacity:assert sent==['orchestrator','planner','judge','composer']
    else:assert sent==['orchestrator','planner','judge','orchestrator']+(['composer'] if capacity not in ('native composition','oversize composer') else [])
    stops=[e for e in r.events if e['event']=='model_capacity_stop']
    if capacity=='growing revision':
        last=next(e['bytes'] for e in r.events if e['event']=='model_send' and e['role']=='planner')
        composer_bytes=next(e['bytes'] for e in r.events if e['event']=='model_send' and e['role']=='composer')
        assert stops[0]['bytes']>last and stops[0]['reservation_units']==r.tokens_left+composer_bytes+512+model.OUTPUT
    assert [e['role'] for e in stops]=={'known shortfall':[],'growing revision':['planner'],'native composition':['composer'],'specialist shortfall':['analytics'],'specialist quota':['analytics'],
        'oversize revision':['planner'],'oversize composer':['planner','composer'],'oversize specialist':['web_research']}[capacity]


@pytest.mark.parametrize('ceiling',[1,4])
def test_campaign_allocation_denial_is_not_request_local_exhaustion(inputs,tmp_path,monkeypatch,ceiling):
    qs,cfg,doc=inputs; review_seam(tmp_path,monkeypatch)
    # The denied role fits the request-local reserve. Even when Composer
    # already has assessed evidence, the launcher must hold, not count delivery.
    monkeypatch.setattr('tools.rag_budget.LIMIT',(ceiling,300_000,20_000)); seen=[]
    def server(req):
        seen.append(len(req.content));d=json.loads(json.loads(req.content)['messages'][1]['content'])
        if 'phase' in d:return reply({'action':'plan' if d['phase']=='initialize' else 'finalize','reason':'evidence_ready'})
        if 'request_parts' in d:return reply({'knowledge':{'query':'OBP','collection':'metric'}})
        assert 'passages' in d;return reply({'findings':{'o0':['p0']}})
    transport(monkeypatch,server)
    with allocation(tmp_path) as b,pytest.raises(rag.CampaignHalt) as held:
        rag.execute(tmp_path,'dev',doc,'h',qs,cfg,b)
    assert str(held.value)==rag.CampaignHalt.notice and len(seen)==ceiling
    assert b.state['status']=='held' and b.state['charged']==[ceiling,100*ceiling,10*ceiling] and b.state['pending'] is None
    assert b.state['completed']==0 and not (tmp_path/'dev-outcomes.jsonl').read_bytes()
    es=[json.loads(l) for l in (tmp_path/'dev-events.jsonl').read_text().splitlines()]
    assert [e['role'] for e in es if e['event']=='model_send']==['orchestrator','planner','judge','orchestrator'][:ceiling]
    assert [e['reason'] for e in es if e['event']=='campaign_model_stop']==['campaign budget exhausted']
    assert es[-1]['event']=='campaign_terminal' and es[-1]['notice']==str(held.value)


def test_no_routes_even_with_all_source_flags(monkeypatch,tmp_path):
    r=Run(rag_campaign=object(),strict_campaign=True,db_left=20,web_left=8)
    for k in ('WEB_ENABLED','CROSSREF_ENABLED','WIKI_ENABLED','PG_ENABLED','WIKI_CONTACT','NPS_API_KEY'):
        monkeypatch.setenv('BASEBALL_'+k,'1')
    monkeypatch.setenv('BASEBALL_WEB_PUBLISHERS','{"sample.example":null}');monkeypatch.setenv('BASEBALL_SEARCH_INDEX','exa')
    assert web.available(r)==[]
    for host in (*source_http.PINS,'sample.example'):
        with pytest.raises(Stop,match='source disabled'):asyncio.run(source_http.get(host,'/',{},'article',r,()))
        with pytest.raises(Stop,match='source disabled'):asyncio.run(source_http._get(host,'/',{},'article',r,(),100,None,{},'ua',None))
    with pytest.raises(Stop,match='source disabled'), pg.reader(r): pass
    assert not r.events and not access.directory().exists()
    for source in ['archive','daily','pg',None]:
        r.passages=[Passage('fixture','url',0,'prohibited',{'source':source} if source else None)]
        with pytest.raises(Stop,match='not authorized|invalid local campaign'):asyncio.run(model.complete('planner','',{},Plan,r))


@pytest.mark.parametrize('axis',[0,1,2])
def test_atomic_worst_case_cap_and_interruption(tmp_path,axis):
    with allocation(tmp_path) as b:
        b.begin('dev',['id'],'h'); b.state['charged'][axis]=LIMIT[axis]-1; b.save()
        with pytest.raises(BlockingIOError), allocation(tmp_path):pass
        if axis==0:b.reserve(1,1);b.settle(1,1)
        with pytest.raises(Stop,match='budget exhausted'):b.reserve(20,10)
        if axis!=0:b.reserve(1,1)  # simulate crash at wire before any response
    with allocation(tmp_path) as b:
        assert b.state['charged'][axis]==LIMIT[axis] and b.state['status']=='active'
        with pytest.raises(Stop):b.begin('acceptance',['new'],'h')


def test_phases_share_one_allocation(tmp_path):
    with allocation(tmp_path) as b:
        with pytest.raises(Stop):b.begin('dev',list('12345'),'h')
        b.begin('dev',['dev'],'h');b.reserve(3000,650);b.settle(99,7);b.delivered()
        for kind in ('events','outcomes'):private(tmp_path/f'dev-{kind}.jsonl',{'receipt':'dev'})
        b.close_phase()
    with allocation(tmp_path) as b:
        with pytest.raises(Stop):b.begin('acceptance',['dev',*list('1234567')],'h')
        with pytest.raises(Stop):b.begin('acceptance',list('123456789'),'h')
        b.begin('acceptance',list('12345678'),'h');assert b.state['charged']==[1,99,7]
        for _ in range(8):b.reserve(1000,650);b.settle(500,100);b.delivered()
        for kind in ('events','outcomes'):private(tmp_path/f'acceptance-{kind}.jsonl',{'receipt':'acceptance'})
        b.close_phase()
        assert b.state['charged']==[9,4099,807] and b.state['completed']==8
    with allocation(tmp_path) as b,pytest.raises(Stop):b.begin('acceptance',['9'],'h')


def test_inputs_pinned_bounded_reviewed_only(inputs,tmp_path):
    qs,cfg,doc=inputs; assert rag.frozen(tmp_path,'dev',doc)==(qs,cfg)
    def altered(questions):
        d=doc | {'questions_sha256':private(tmp_path/'dev-questions.json',questions)}
        with pytest.raises(Stop):rag.frozen(tmp_path,'dev',d)
    altered(qs+[qs[0],qs[0]]);altered([qs[1]]);altered([qs[0]|{'reference':'answer'}]);altered([qs[0]|{'question':'x'*2401}])
    private(tmp_path/'dev-questions.json',qs)
    (tmp_path/'archive/extra').touch()
    with pytest.raises(Stop,match='frozen set'):rag.frozen(tmp_path,'dev',doc)
    (tmp_path/'archive/extra').unlink();(tmp_path/'knowledge.sqlite3-wal').touch()
    with pytest.raises(Stop,match='sidecar'):rag.frozen(tmp_path,'dev',doc)
    (tmp_path/'knowledge.sqlite3-wal').unlink();(tmp_path/'knowledge.sqlite3').write_bytes(b'changed')
    with pytest.raises(Stop,match='changed'):rag.frozen(tmp_path,'dev',doc)
    with pytest.raises(Stop,match='digest mismatch'):rag.frozen(tmp_path,'dev',doc|{'questions_sha256':'0'*64})


def test_clearance_is_only_review_child(inputs,tmp_path,monkeypatch):
    repo=tmp_path/'repo';repo.mkdir();monkeypatch.setattr(rag,'ROOT',repo)
    def git(*args):return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()
    git('init','-q');git('config','user.name','offline');git('config','user.email','offline@example.invalid')
    git('commit','--allow-empty','-qm','implementation');pin=git('rev-parse','HEAD');doc=inputs[2]|{'pin':pin}
    pre=repo/rag.TRACES;pre.mkdir(parents=True);private(pre/'rag-01-dev-clearance.json',doc)
    (pre/'rag-01-dev-review.md').write_text('Independent offline fixture.');git('add','docs');git('commit','-qm','review')
    for k in list(rag.os.environ):
        if k.startswith(('BASEBALL_','PG','POSTGRES_','DEEPSEEK_')):monkeypatch.delenv(k)
    assert rag.clearance('dev')==(doc,git('rev-parse','HEAD'))
    with pytest.raises(Stop):rag.clearance('acceptance')
    monkeypatch.setenv('BASEBALL_PG_ENABLED','1')
    with pytest.raises(Stop):rag.clearance('dev')
    monkeypatch.delenv('BASEBALL_PG_ENABLED');(repo/'unreviewed').touch()
    with pytest.raises(Stop):rag.clearance('dev')
    git('add','unreviewed');git('commit','-qm','other change')
    with pytest.raises(Stop):rag.clearance('dev')


def test_registered_dev_pair_no_rag_prompt_when_off(inputs,tmp_path,monkeypatch):
    qs,cfg,doc=inputs; review_seam(tmp_path,monkeypatch)
    pair=[qs[0]|{'rag':False},qs[0]|{'rag':True}];doc['questions_sha256']=private(tmp_path/'dev-questions.json',pair)
    rag.frozen(tmp_path,'dev',doc); enabled=[]
    def server(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content']);enabled.append('shared_knowledge' in data)
        return reply({'action':'clarify','reason':'needs_user_input','clarification':'OBP'})
    transport(monkeypatch,server)
    with allocation(tmp_path) as b:rag.execute(tmp_path,'dev',doc,'h',pair,cfg,b)
    outcomes=[json.loads(l) for l in (tmp_path/'dev-outcomes.jsonl').read_text().splitlines()]
    assert enabled==[False,True] and [o['rag'] for o in outcomes]==enabled and not any(o['previous'] for o in outcomes)
    with allocation(tmp_path) as b, pytest.raises(Stop):
        b.begin('acceptance',[rag.digest(qs[0]['question'].casefold().encode()),*list('1234567')],'h')


def test_changed_dev_receipt_prevents_acceptance(tmp_path):
    with allocation(tmp_path) as b:
        b.begin('dev',['id'],'h');b.reserve(5,3);b.settle(2,1);b.delivered()
        for kind in ('events','outcomes'):private(tmp_path/f'dev-{kind}.jsonl',{'fixture':'ok'})
        b.close_phase()
    private(tmp_path/'dev-outcomes.jsonl',{'fixture':'different'})
    with allocation(tmp_path) as b, pytest.raises(Stop,match='unknown prior'):
        b.begin('acceptance',list('12345678'),'h')


def test_corrupt_allocation_not_interpreted_as_fresh(tmp_path):
    with allocation(tmp_path) as b:b.begin('dev',['id'],'h');b.reserve(1200,650)
    path=tmp_path/'state/ledger.json';ledger=json.loads(path.read_text());ledger['status']='new';private(path,ledger)
    with pytest.raises(Stop,match='checksum'), allocation(tmp_path):pass
    path.unlink()
    with pytest.raises(FileNotFoundError), allocation(tmp_path):pass
