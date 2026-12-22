"""Service contracts on a throwaway edition, not a retrieval-quality holdout."""
import asyncio
from types import SimpleNamespace

import pytest
from ballagent import knowledge_build as build, knowledge_runtime as access, research
from ballagent.domain import KnowledgeQuery
from ballagent.knowledge import Knowledge
from ballagent.knowledge_data import rec
from ballagent.runtime import Run


@pytest.fixture
def edition(tmp_path,monkeypatch):
    src=build.authored
    def records():
        yield from src()
        for source in ('archive','pg'):
            yield rec('fixture:'+source,'schema',source+' reading','An instrument-scale offset in the fixture.',
                      ['sensor_offset'],source,'dataset:fixture',field='sensor_offset',type='decimal')
    monkeypatch.setattr(build,'authored',records)
    p=tmp_path/'fixture.sqlite3';build.build(p);monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(p))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1');return Knowledge(p)


def test_identifier_in_sentence_can_retrieve_multiple_source_contracts(edition):
    q='Which tables document sensor_offset in their field inventories?'
    d={};rows=edition.search(q,2,diagnostics=d)
    assert {r['id'] for r in rows}=={'fixture:pg','fixture:archive'} and d['status']=='partial_match'
    assert all(r['match']=='partial_key' and edition.inspect(r['ref'])['url']=='dataset:fixture' for r in rows)
    assert edition.search('sensor_offset',1,diagnostics=d)[0]['match']=='exact_key' and d['status']=='exact_match'
    assert not {r['id'] for r in edition.search(q,2,source='contract')}.intersection({'fixture:pg','fixture:archive'})
    d={};assert not edition.search(q,entity=987654,diagnostics=d) and d['status']=='no_match'


def test_horizontal_context_not_an_action_or_new_fact(edition):
    run=Run(knowledge_local=True);q='Look up sensor_offset.'
    for role in ('orchestrator','planner','analytics','web_research'):
        hints=access.hints(q,run,role,collection='schema')
        assert len(hints)<=2 and {r['ref'] for r in hints}=={edition.inspect('fixture:'+s)['ref'] for s in ('pg','archive')}
    assert not run.passages and not run.task.requirements and run.tools_left==6 and not run.memory
    access.hints(q,run,'planner',collection='schema');assert run.events[-1]['cached']
    assert all(e['purpose']=='context' and e['caller'] for e in run.events)
    assert not access.hints(q,Run(strict_campaign=True),'planner')
    assert not any('fixture:' in h['ref'] for h in access.hints(q,Run(),'planner'))
    for role in ('composer','judge'):
        with pytest.raises(ValueError):access.hints(q,run,role)


def test_collection_preference_vs_user_boundary_and_inspection(edition):
    r=Run();q='Describe a splitter.';spec=KnowledgeQuery(query='pitch:FS',collection='park')
    assert access.gather(spec,r,q) is None
    p=next(i for i,p in enumerate(r.passages) if p.knowledge['ref'].startswith('pitch:FS@'));ref=f'p{p}'
    e=r.events[-1];assert e['filters']=={'prefer_collection':'park'} and e['purpose']=='evidence' and ref in e['matches']
    assert ref in r.context.acquisitions and access.inspect_task(r,ref,'judge') and not access.inspect_task(r,ref,'composer')
    assert not r.established_subject and not r.published and not r.memory
    r.assessment=SimpleNamespace(refs=[ref]);assert access.inspect_task(r,ref,'composer')
    # A request-wide restriction is hard on initial and later searches. No
    # corpus lookup can acquire a different collection after that restriction.
    r=Run();q='For this answer restrict the search to park records.'
    strict=spec.model_copy(update={'collection_quote':'restrict the search to park records'})
    access.gather(strict,r,q);access.gather(spec.model_copy(update={'collection':'metric'}),r,q)
    assert r.context.required_collection=='park' and all(p.knowledge['collection']=='park' for p in r.passages)
    assert access.gather(strict,Run(),'Not the anchored request.')=='unanchored collection restriction'
    wrong=spec.model_copy(update={'collection_quote':'splitter'});run=Run()
    assert access.gather(wrong,run,'Describe a splitter.')=='unanchored collection restriction' and not run.context.required_collection
    assert not access.gather(KnowledgeQuery(query='park'),run,'Only use park records.') and run.context.required_collection=='park'
    assert access.gather(spec,Run(),'Use ESPN as your only source, not the local archive.')
    assert access.gather(spec,Run(),'What was documented for game 123456?')
    d={};assert not edition.search('Contrast game 123456 with game 123457.',diagnostics=d) and d['status']=='scope_limited'


def test_local_research_can_reason_from_native_unassessed_record(edition):
    r=Run();seen=[]
    async def roles(role,prompt,data,schema,run):
        assert role=='web_research' and not run.assessment
        seen.append(len(data['retained_passages']))
        if len(seen)==1:return schema(action='knowledge',knowledge={'query':'pitch:FS','collection':'metric'})
        assert data['retained_passages'][0]['knowledge']['ref'].startswith('pitch:FS@')
        return schema(action='finish')
    assert not asyncio.run(research.investigate('Contrast pitch classifications.',r,roles))
    assert seen[0]==0 and seen[1]>0 and r.tools_left==5
    e=next(e for e in r.events if e['event']=='knowledge_retrieval');assert e['caller']=='web_research'
    assert r.context.acquisitions and not r.memory and not r.task.assessments


def test_preacquired_assignment_can_finish_without_spurious_failure(edition):
    from ballagent.domain import Plan
    from ballagent.execution import Execution
    q='Define a splitter.';r=Run();work=Execution(r,None,q,{},False)
    async def roles(role,prompt,data,schema,run):
        assert data['acquired_for_assignment'] and data['retained_passages'] and not run.assessment
        return schema(action='finish')
    plan=Plan(knowledge=KnowledgeQuery(query='pitch:FS'),research=q)
    assert not asyncio.run(research.acquire_batch(plan,work,roles,set(),None)) and r.passages


@pytest.mark.parametrize('question,quote',[
    ('Optionally include park records in the explanation.', 'park records'),
    ('Do not restrict the search to park records.', 'restrict the search to park records'),
    ('There is no need to limit your search to the park collection.', 'limit your search to the park collection'),
    ('Use park records only if helpful.', 'park records'),
    ('The example argument is collection=park.', 'collection=park'),
])
def test_gather_named_collection_without_positive_selection_is_soft(edition,question,quote):
    for anchor in (quote,None):
        run=Run();spec=KnowledgeQuery(query='pitch:FS',collection='park',collection_quote=anchor)
        assert access.gather(spec,run,question) is None and run.context.required_collection is None
        assert run.events[-1]['filters']=={'prefer_collection':'park'}
        assert any(p.knowledge['ref'].startswith('pitch:FS@') for p in run.passages)


@pytest.mark.parametrize('directive',[
    'Please consult the park collection solely.', 'Limit your search to park records.', 'collection=park',
])
def test_gather_user_collection_selector_overrides_rewrite(edition,directive):
    run=Run();access.gather(KnowledgeQuery(query='pitch:FS',collection='metric'),run,'Describe a splitter. '+directive)
    assert run.context.required_collection=='park' and run.events[-1]['filters']=={'collection':'park'}
    assert all(p.knowledge['collection']=='park' for p in run.passages)


@pytest.mark.parametrize('directive',[
    'Use Hilltop Bulletin exclusively.', 'Solely consult North Field Review, not the local archive.',
    'Please cite the Meadow Gazette only.', 'Consult ridge.example exclusively.',
])
def test_exclusive_original_excludes_local_rewrite_and_candidate(edition,directive):
    from ballagent.answer import assess
    from ballagent.domain import Verdict
    run=Run();fact='Describe a splitter.';question=fact+' '+directive
    assert access.gather(KnowledgeQuery(query='pitch:FS'),run,question) and not run.passages
    run.task.question=question;run.task.add(fact,'planner','original')
    run.retain([access.snapshot(edition.inspect('pitch:FS'))])
    material=assess(question,[],Verdict(findings={'o0':['p0']}),run,run.passages)
    assert not material.refs and not run.memory


@pytest.mark.parametrize('directive,domains,collection,excluded',[
    ('Use Prairie Dispatch exclusively.',(),None,True),
    ('Only cite Prairie Dispatch.',('prairie.example',),None,True),
    ('Please limit your search to park records.',(),'park',False),
])
def test_committed_unpaid_outcome_resumes_with_request_scope_only(edition,directive,domains,collection,excluded):
    from ballagent import agent,composer
    from ballagent.domain import Plan,Verdict
    from ballagent.runtime import Passage
    from ballagent.stores import ConversationStore
    store=ConversationStore();fact='Describe a splitter.';question=fact+' '+directive
    # The instruction is assessed as context, not a factual debt. Never
    # reconstruct request-wide scope by scanning the unpaid substring alone.
    first=Run(web_left=0,db_left=0);wrong=Passage('Unrelated','https://elsewhere.example/item',0,'Unrelated item.')
    first.retain([wrong])
    async def original(role,p,d,s,r):
        if role=='orchestrator':return s(action='finalize',reason='no_feasible_path')
        if role=='planner':return Plan(requirements=[{'quote':fact,'evidence':'original'}],publishers=list(domains),no_alternative=True)
        if role=='judge':return Verdict(findings={'o0':[]},context_only=[1])
        assert role=='composer';return composer.Draft()
    asyncio.run(agent.ask(question,root=None,run=first,call=original));store.commit('local',question,first)
    prior=store.get('local');assert prior['conversation_context']['unresolved']==[fact]
    metric=access.snapshot(edition.inspect('pitch:FS'));spec=KnowledgeQuery(query='pitch:FS',collection='metric')
    for resume in (True,False):
        run=Run(web_left=0,db_left=0);run.retain([metric,wrong])  # preexisting candidates, independent of gather
        async def continuation(role,p,d,s,r):
            if role=='orchestrator':return s(action='finalize',reason='no_feasible_path',resume_unresolved=resume)
            if role=='planner':
                assert not r.required_publishers  # a search filter wasn't a verified publisher binding
                assert r.context.publisher_scope==(() if resume and excluded else None)
                assert r.context.required_collection==(collection if resume else None)
                assert r.context.local_material_excluded==(excluded and resume)
                if resume:
                    assert question in r.task.originals.values() and d['requirements'][0]['quote']==fact
                    assert not access.source_allowed(r,wrong)
                return Plan(knowledge=spec,no_alternative=True)
            if role=='judge':return Verdict(findings={'o0':['p0','p1'] if resume else ['p0']},context_only=[1] if resume else [])
            assert role=='composer';return composer.Draft()
        text='Continue the unfinished question.' if resume else 'What is a splitter?'
        asyncio.run(agent.ask(text,root=None,run=run,previous=prior,call=continuation))
        if resume:
            assert not run.assessment.refs and not run.memory and run.task.requirements[0].source==first.id
            assert all(e['filters']=={'collection':collection} for e in run.events if e['event']=='knowledge_retrieval')
        else:
            assert 'p0' in run.assessment.refs and run.memory['citations'][0]==metric.native()


def test_required_collection_admits_only_typed_passages_including_disputes(edition):
    from ballagent.answer import assess
    from ballagent.domain import Verdict
    from ballagent.runtime import Passage
    run=Run();question='Describe the park. Use park records exclusively.'
    access.gather(KnowledgeQuery(query='park'),run,question)
    assert run.passages and all(p.knowledge['collection']=='park' for p in run.passages)
    outsider=Passage('Park report','https://outside.example/park',0,'A park report.')
    run.retain([outsider]);index=run.passages.index(outsider);run.task.question=question;run.task.add('Describe the park.','planner','original',temporal='historical')
    for disputed in ([],[index]):
        material=assess(question,[],Verdict(findings={'o0':[f'p{index}']},disputed=disputed),run,run.passages)
        assert not material.refs and not material.disputed and not run.memory
    assert assess(question,[],Verdict(findings={'o0':['p0']}),run,run.passages).refs==['p0']
