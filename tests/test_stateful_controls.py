"""Independent review counterexamples, including terminal output and next-turn state."""
import asyncio
from unittest.mock import Mock

import pytest
from ballagent import agent,composer,delivery,research
from ballagent.domain import Plan,Verdict,Observation,Scope
from ballagent.runtime import Run,Passage
from ballagent.stores import ConversationStore
from test_cognitive import file,measure
from test_stateful_wire import partition


def test_orphan_finding_and_unattached_identity_never_become_memory():
    r=Run();q='What was the requested spin?';r.task.question=q;r.task.add(q,'planner','measurement')
    row=Observation(Scope(**measure('Ana Bray')),42,'fixture',90,3);r.retain([Passage('Title','https://example.test/a',1,'The keeper was Ana Bray.')])
    out=agent.compose(q,[row],Verdict(findings={'o0':[],'o9':['r0','p0']},referent={'name':'Ana Bray','passage':0}),r,r.passages)
    assert not r.memory and not r.published and '90.00' not in out and r.task.status!='supported'
    r=Run();r.task.question=q='Compare a row and another row.';r.task.add('a row','planner');r.task.add('another row','planner','measurement')
    agent.assess(q,[row],Verdict(findings={'o0':['p0','r0'],'o1':['r0']}),r,[Passage('Ledger','https://example.test/a',1,'Ana Bray was the keeper.')],origins={0:[0]})
    assert r.task.requirements[0].status=='supported' and r.task.requirements[1].status=='open'


@pytest.mark.parametrize('revision',['revise','withdraw'])
def test_subject_revision_never_publishes_superseded_measurement(tmp_path,monkeypatch,revision):
    file(tmp_path);r=Run();q='Who started? Measure her speed.';p=Passage('Ledger','https://example.test/a',1,'Ella Cruz replaced Ana Bray as starter.')
    async def source(task,r,call,**kw):r.acquire();r.retain([p])
    monkeypatch.setattr(research,'investigate',source)
    async def call(role,prompt,d,schema,r):
        if role=='orchestrator':return schema(action='plan' if not r.results else 'finalize',reason='dependent_work' if not r.results else 'no_feasible_path',requirements=[{'quote':'Measure her speed','evidence':'measurement'}])
        if role=='planner':return Plan(no_alternative=True) if r.results else Plan(research=True,lookups=[measure(None)])
        if role=='judge':
            name='Ana Bray' if not r.results else 'Ella Cruz' if revision=='revise' else None
            return Verdict(findings={'o0':['p0',*(f'r{i}' for i in range(len(r.results)))],'Who started?':['p0']},referent={'name':name,'passage':0} if name else None)
        return composer.Draft()
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert r.invalid_origins=={0} and '90.00 mph' not in out and p.url in out
    assert all(n['player_id']==31 for n in (r.memory or {}).get('observations',[])) and all(n['player_id']==31 for n in r.published)
    if revision=='withdraw':assert not r.published and not r.established_subject and r.task.status=='partial'
    else:assert '81.00 mph' in out and r.established_subject==('Ella Cruz',0)


def test_tie_does_not_authorize_read_or_erase_independent_row(monkeypatch):
    q='Compare Edda Pavin and Oren Talvek, also Sula Kett spin. Cite the winner club.';r=Run()
    def lookup(root,s,run,**kw):run.acquire();return Observation(s,{'Edda Pavin':1,'Oren Talvek':2,'Sula Kett':3}[s.player],'fixture',2033 if s.metric=='pitch_spin' else 83,4)
    monkeypatch.setattr(agent.archive,'lookup',lookup)
    from ballagent.runtime import Document
    u='https://ledger.example/club';r.documents[u]=Document('Fixture',u,['Not a supported branch.'])
    async def call(role,prompt,d,s,r):
        if role=='planner':return Plan(lookups=[measure('Edda Pavin',key='one'),measure('Oren Talvek',key='two'),measure('Sula Kett',metric='pitch_spin')],pick={'direction':'higher','operands':('one','two')},after_pick=True,read=0)
        if role=='judge':return Verdict(findings={'o0':['r0','r1','r2'],'o1':['p0']},independent_extras=[2])
        if role=='orchestrator':return s(action='finalize',reason='no_feasible_path')
        return composer.Draft()
    out=asyncio.run(agent.ask(q,root=None,run=r,call=call));assert len(r.published)==3 and not r.memory and not r.passages
    assert 'tied' in out and '2,033.00' in out and not any(e['event']=='document_selected' for e in r.events)


def test_declined_memory_never_reuses_issued_passage_ref(monkeypatch):
    q='Instead of that article find a different original.';r=Run();prior=Passage('Old','https://example.test/old',0,'Old sentence.');new=Passage('New','https://example.test/new',0,'New sentence.')
    async def fetch(task,r,call,**kw):r.retain([new])
    monkeypatch.setattr(research,'investigate',fetch)
    async def call(role,prompt,d,s,r):
        if role=='orchestrator':return s(action='plan' if not r.passages else 'finalize',reason='change_strategy' if not r.passages else 'sufficient_evidence',use_prior_subject=False)
        if role=='planner':assert 'earlier_turn' not in d;return Plan(research=True)
        if role=='judge':return Verdict(findings={'o0':['p0']})
        return composer.Draft()
    text=asyncio.run(agent.ask(q,root=None,run=r,call=call,previous={'observations':[],'question':'Old?','citations':[prior.native()]}));assert new.text in text and prior.text not in text
    assert [e['ref'] for e in r.events if e['event']=='artifact']==['p0']


def test_article_reference_not_silently_replaced_by_other_measured_subject(tmp_path):
    file(tmp_path);p=Passage('Article','https://example.test/a',0,'Ana Bray started.')
    prev={'question':'Who started? Separately measure Ella Cruz.','observations':[Observation(Scope(**measure('Ella Cruz')),31,'fixture',81,1).native()],'cited_name':'Ana Bray','citations':[p.native()]}
    async def call(role,prompt,d,s,r):
        if role=='orchestrator':return s(action='plan' if not r.results else 'finalize',reason='dependent_work',use_prior_subject=True)
        if role=='planner':return Plan(lookups=[measure(None)])
        if role=='judge':return Verdict(findings={'o0':['r0','p0']})
        return composer.Draft()
    for count,expected in [(1,True),(2,False)]:
        r=Run();text=asyncio.run(agent.ask('Using that article, what was her speed?',previous=prev|{'document_count':count},root=tmp_path,run=r,call=call))
        assert ('90.00 mph' in text)==expected and '81.00 mph' not in text


def test_continue_imports_original_debt_not_prior_measurement(tmp_path):
    partition(tmp_path);time=[0];store=ConversationStore(clock=lambda:time[0]);r=Run();q='Describe the record. Measure Vela Rusk sinkers in 2033.'
    r.task.question=q;r.task.add('Measure Vela Rusk sinkers in 2033','planner','measurement');r.event('objective_terminal',status='partial',requirements=r.task.view(diagnostic=True));store.commit('one',q,r)
    assert store.get('two') is None
    async def call(role,prompt,d,s,r):
        if role=='orchestrator':return s(action='plan' if not r.results else 'finalize',reason='dependent_work',resume_unresolved=True)
        if role=='planner':
            assert d['requirements'][0]['quote']=='Measure Vela Rusk sinkers in 2033';return Plan(lookups=[dict(player='Vela Rusk',year=2033,pitch='SI',competition='regular',metric='pitch_speed')])
        if role=='judge':return Verdict(findings={'o0':['r0']},context_only=[1])
        return composer.Draft()
    n=Run();out=asyncio.run(agent.ask('Continue the unresolved part.',root=tmp_path,previous=store.get('one'),run=n,call=call))
    assert '90.00 mph' in out and n.task.requirements[0].source==r.id and n.task.status=='supported';store.commit('one','Continue the unresolved part.',n)
    assert not store.context['one']['unresolved'] and store.memory['one']['observations'][0]['player_id']==73101
    time[0]=901;assert store.get('one') is None and not store.memory and not store.context


@pytest.mark.parametrize('mode',['bad difference','explicit veto','corrected difference'])
def test_rejected_relation_remains_due_without_erasing_rows(tmp_path,mode):
    file(tmp_path);r=Run();q='Compare Ana Bray and Ella Cruz.';seen=0
    async def call(role,prompt,d,s,r):
        nonlocal seen
        if role=='planner':return Plan(lookups=[measure('Ana Bray',key='a'),measure('Ella Cruz',key='b')],pick={'operands':('a','b'),'direction':'higher'} if mode=='explicit veto' else None)
        if role=='judge':
            seen+=1
            return Verdict(findings={'o0':['r0','r1']},difference=[0,1 if mode=='corrected difference' and seen>1 else 2],verified_pick=False)
        if role=='orchestrator':return s(action='assess' if mode=='corrected difference' and seen==1 else 'finalize',reason='evidence_ready')
        return composer.Draft()
    text=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert len(r.published)==2 and len(r.results)==2
    if mode=='corrected difference':assert '+9.00 mph' in text and r.task.status=='supported' and len(r.calculations)==1
    else:assert r.task.status=='partial' and r.task.gaps==[q] and not r.calculations


@pytest.mark.parametrize('owner',['planner','judge','unmapped','unmapped empty','select only'])
def test_resume_derived_outcome_not_operand_list(tmp_path,owner):
    file(tmp_path);r=Run();parts=['List the speeds of Ana Bray and Ella Cruz.','Give the difference between them.'];q=' '.join(parts)
    async def call(role,prompt,d,s,r):
        if role=='planner':return Plan(requirements=[{'quote':part,'evidence':'measurement','relation':'difference' if i and owner=='planner' else None} for i,part in enumerate(parts)],lookups=[measure('Ana Bray'),measure('Ella Cruz')])
        if role=='orchestrator':return s(action='finalize',reason='no_feasible_path')
        if role=='judge':return Verdict(findings={'o0':['r0','r1'],'o1':[] if owner=='unmapped empty' else ['r0','r1']},relation_outcome=1 if owner in ('judge','select only') else None,difference=[] if owner=='select only' else [0,2],select='higher' if owner=='select only' else None)
        return composer.Draft()
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert r.task.status=='partial' and not r.calculations and len(r.published)==2 and 'not established' in out
    store=ConversationStore();store.commit('local',q,r);prior=store.context['local'];op='selection' if owner=='select only' else 'difference'
    assert len(prior['obligations'])==1 and prior['obligations'][0]['relations']==[op]
    if owner.startswith('unmapped'):
        assert prior['unresolved']==['difference not verified'] and 'Still unresolved: List the speeds' not in out
        assert prior['obligations'][0]['anchor']==(0,len(q))
    else:assert r.task.requirements[0].status=='supported' and prior['unresolved']==parts[1:]


def test_nonexistent_revised_origin_vetoes_row(tmp_path,monkeypatch):
    file(tmp_path);q='Identify the starter and measure her speed.';r=Run()
    async def source(task,r,call,**kw):r.acquire();r.retain([Passage('Ledger','https://example.test/a',1,'Ana Bray started.')])
    monkeypatch.setattr(research,'investigate',source)
    async def call(role,prompt,d,s,r):
        if role=='planner':return Plan(research=True,lookups=[measure(None)]) if not r.results else Plan(no_alternative=True)
        if role=='orchestrator':return s(action='finalize',reason='no_feasible_path',requirements=[{'quote':q,'evidence':'both'}])
        if role=='judge':return Verdict(findings={'o0':['p0','r0'] if r.results else ['p0']},referent={'name':'Ana Bray','passage':99 if r.results else 0})
        return composer.Draft()
    out=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=call));assert r.task.status=='partial' and '90.00' not in out and not r.published and not r.memory['observations'] and 'cited_name' not in r.memory


@pytest.mark.parametrize('fault',['missing','null','empty','wrong subject','empty assessment'])
def test_retained_comparison_and_assessment_resolve_after_run_expires(fault):
    from ballagent.stores import MemoryService
    q='Which pitcher had the higher measured speed?';r=Run()
    rows=[Observation(Scope(**measure(n)),pid,'fixture',v,4) for n,pid,v in [('Ana Bray',42,91.),('Ella Cruz',31,74.)]]
    agent.compose(q,rows,Verdict(findings={q:['r0','r1']},difference=[0,1],select='higher'),r)
    memo=r.memory;del r,rows
    assert MemoryService.retrieve(memo)==memo and memo['provenance']['basis']['r1']['player_id']==31
    assert memo['provenance']['assessment']['projection'][0]['refs']==['r0','r1'] and memo['provenance']['selection']['subject']==0
    basis=memo['provenance']['basis']
    if fault=='missing':del basis['r1']
    elif fault in ('null','empty'):basis['r1']=None if fault=='null' else {}
    elif fault=='wrong subject':memo['provenance']['selection']['subject']=1
    else:memo['provenance']['assessment']['projection']=[]
    assert MemoryService.retrieve(memo)=={'question':'','observations':[]}


def test_parent_cancel_reaps_active_request(monkeypatch):
    from threading import Event
    cancel=Event();cancel.set();ctx=Mock();reader=Mock();ctx.Pipe.return_value=(reader,Mock());proc=ctx.Process.return_value;proc.pid=1
    monkeypatch.setattr(delivery,'get_context',lambda _:ctx);r=Run();delivery.deliver('Example?',r,cancel=cancel)
    proc.kill.assert_called_once();assert r.events[-1]['reason']=='cancelled'


def test_snapshot_survives_composition_exception(monkeypatch):
    ctx=Mock();reader=Mock();ctx.Pipe.return_value=(reader,Mock());ctx.Process.return_value.pid=None
    monkeypatch.setattr(delivery,'get_context',lambda _:ctx)
    reader.recv.side_effect=[('snapshot',('Prior assessed answer',{'observations':[]},[],(False,None,None,()))),('failure','worker_error')]
    r=Run();assert delivery.deliver('Example?',r)=='Prior assessed answer' and r.events[-1]['reason']=='worker_error'
