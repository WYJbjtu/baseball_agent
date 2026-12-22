"""Small editorial-only corpus; no public or operator-source acquisition."""
import asyncio
import json
import sqlite3

import pytest

from ballagent import agent,composer,knowledge_build as build,knowledge_runtime as bridge,research
from ballagent.domain import KnowledgeQuery,Plan,Verdict
from ballagent.knowledge import Knowledge
from ballagent.runtime import Run
from ballagent.stores import MemoryService


@pytest.fixture
def kb(tmp_path,monkeypatch):
    path=tmp_path/'kb.sqlite3';monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(path));monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    build.build(path);return Knowledge(path)


def test_search_facets_and_revisions(kb,monkeypatch):
    assert kb.search('上垒率',1)[0]['id']=='metric:obp'
    hit=kb.search('2018 Cy Young Award',1,collection='history',entity=605483)[0]
    assert hit['id']=='award:cy-young:AL:2018' and kb.inspect(hit['ref'])['people']==[[605483,'Blake Snell']]
    assert not kb.search('Cy Young Award',collection='history',entity=605483,year=2017)
    assert not kb.search('Cy Young Award',collection='history',entity=605483,as_of='2018-01-01')
    # Search yields source-dated candidates; temporal admission belongs to the request.
    assert kb.search('Define OBP now',collection='metric')[0]['id']=='metric:obp'
    assert build.build(kb.path)['unchanged'];old=build.authored
    def revised():
        for r in old():
            if r['id']==hit['id']:r['version']='amended test edition'
            yield r
    monkeypatch.setattr(build,'authored',revised);build.build(kb.path)
    assert kb.inspect(hit['id'])['ref']!=hit['ref'] and kb.inspect(hit['ref'])['version']==hit['version']
    info=build.audit(kb.path);assert info['retained_revisions']==info['active']+1


def test_guidance_projects_only_bounded_registry_records(kb):
    r=Run(knowledge_local=True);views=bridge.hints('Measure 2019 four-seam spin rate by batter side.',r)
    assert 1<=len(views)<=2 and views[0]['ref'].startswith('metric:pitch_spin@') and views[0]['calculable']
    assert not r.passages and not r.memory and r.tools_left==6


def test_tampered_record_never_becomes_prompt_evidence(kb):
    r=kb.inspect('metric:obp');c=sqlite3.connect(kb.path)
    with c:c.execute('update records set body=? where ref=?',(json.dumps(r|{'text':'edited evidence'}),r['ref']))
    c.close()
    with pytest.raises(ValueError):kb.inspect(r['ref'])
    with pytest.raises(ValueError):build.audit(kb.path)
    run=Run();assert bridge.gather(KnowledgeQuery(query='OBP'),run,'OBP?') and not run.passages


def test_assessment_required_local_passage_and_fallback(kb,monkeypatch):
    q='Define OBP.';r=Run();calls=[]
    async def roles(role,p,d,s,run):
        calls.append(role)
        if role=='orchestrator':return s(action='plan' if d['phase']=='initialize' else 'finalize',reason='evidence_ready')
        if role=='planner':return Plan(knowledge=KnowledgeQuery(query='OBP',collection='metric'))
        if role=='judge':
            assert d['passages'][0]['knowledge']['ref'].startswith('metric:obp@');return Verdict(findings={'o0':['p0']})
        return composer.Draft()
    answer=asyncio.run(agent.ask(q,root=None,run=r,call=roles));assert 'HBP' in answer and 'mlb.com/glossary' in answer and r.task.status=='supported'
    assert calls.count('orchestrator')==2 and 'judge' in calls and r.tools_left==5 and r.web_left==8
    revision=kb.inspect('metric:obp')['ref'];assert MemoryService.retrieve(r.memory)['citations'][0]['knowledge']['ref']==revision
    assert r.memory['provenance']['corpus_editions']=={revision:kb.status()['fingerprint']}
    r=Run();used=[]
    async def investigate(*a,**kw):used.append(True);return 'live route unavailable in control'
    monkeypatch.setattr(research,'investigate',investigate)
    r.task.question='What is the current roster?';r.task.add(r.task.question,'coordinator',temporal='current_state')
    work=agent.Execution(r,None,r.task.question,{},False)
    plan=Plan(knowledge=KnowledgeQuery(query='old roster'),research='current roster')
    assert asyncio.run(research.acquire_batch(plan,work,None,set(),None))=='live route unavailable in control' and used and not r.passages


def test_wrong_identity_rejected_even_when_spelled_in_knowledge(kb):
    from ballagent.answer import assess
    r=Run();q='Who won the award?';r.task.question=q;r.task.add(q,'test')
    p=bridge.snapshot(kb.inspect('award:cy-young:AL:2018'));p.knowledge['people']=[];r.retain([p])
    assess(q,[],Verdict(findings={'o0':['p0']},referent={'name':'Blake Snell','passage':0}),r,r.passages)
    assert r.established_subject is None and not r.memory  # modified body fails before admission


def test_wrong_year_and_publisher_survive_neither_assessment_nor_fallback(kb):
    from ballagent.answer import assess
    wrong=bridge.snapshot(kb.inspect('award:cy-young:AL:2014'))
    for q in ('Who won the 2018 AL Cy Young Award?', 'According to Wikipedia, who won the 2014 AL Cy Young Award?', 'Who plays for Cleveland now?', 'What team does Corey Kluber play for?', 'Use ESPN as your only source: who won the 2014 AL Cy Young Award?'):
        r=Run();r.task.question=q;r.task.add(q,'test');r.retain([wrong]);material=assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages)
        assert not material.refs and not r.memory and r.task.status!='supported'
    assert not kb.search('2018 Cy Young Award',year=2014)
    for fmt in ['April 16, 2017','16 Apr 2017','2017年4月16日','2017-04-16']:
        assert not kb.search('appeared on '+fmt,as_of='2017-04-15')
        assert not bridge.scope_ok(fmt,{'years':[2017],'people':[],'scope':{'date':'2017-04-15'}})


def test_named_referent_keeps_id_and_scope(kb):
    from ballagent.domain import Lookup
    r=Run();q='Is this the same Blake Snell?';r.retain([bridge.snapshot(kb.inspect('award:cy-young:AL:2018'))]);r.established_subject=('Blake Snell',0)
    work=agent.Execution(r,None,q,{},False);name,pid,origin,parents=work.binding(Lookup(player='Blake Snell',year=2019,competition='regular',metric='pitch_speed'))
    assert (name,pid,origin,parents)==('Blake Snell',605483,'retrieved passage',[0])


@pytest.mark.parametrize('referent',[{}, {'referent':None}])
def test_early_row_jointly_cited_without_semantic_id_cannot_pay(kb,referent):
    from ballagent.answer import assess
    from ballagent.domain import Observation,Scope
    p=bridge.snapshot(kb.inspect('award:cy-young:AL:2018'));r=Run();q='Identify the award winner and measure his speed.';r.task.question=q;r.task.add(q,'test','both',temporal='historical');r.retain([p])
    other=Observation(Scope(player='Blake Snell',year=2023,competition='regular',metric='pitch_speed'),123,'test namesake',88.,362)
    material=assess(q,[other],Verdict(findings={'o0':['p0','r0']},**referent),r,r.passages)
    assert r.task.status=='partial' and not r.published and 'r0' not in material.refs


@pytest.mark.parametrize('corrupt',['body','vector'])
def test_audit_missing_body_and_wrong_vector(kb,corrupt):
    conn=sqlite3.connect(kb.path)
    with conn:
        if corrupt=='body':conn.execute('delete from records where ref=(select ref from active limit 1)')
        else:conn.execute('update active set vec=zeroblob(length(vec)) where id=\'metric:obp\'')
    conn.close()
    with pytest.raises(ValueError):build.audit(kb.path)


def test_secondary_index_corruption_and_model_transfer_gate(kb):
    import json
    from ballagent import model
    from ballagent.runtime import Stop
    with pytest.raises(Stop,match='not authorized'):asyncio.run(model.complete('planner','',{},Plan,Run(knowledge_local=True)))
    r=kb.inspect('award:cy-young:AL:2014');conn=sqlite3.connect(kb.path)
    with conn:conn.execute('insert into person values(?,?)',(r['id'],12345))
    conn.close()
    with pytest.raises(ValueError,match='secondary'):kb.search('Cy Young Award',entity=12345)
    with pytest.raises(ValueError,match='metadata index'):build.audit(kb.path)


@pytest.mark.parametrize('parts',[
    ('What is the formula?', 'Do walks enter the denominator?', 'Give the provenance.'),
    ('公式是什麼？', '保送算作打數嗎？', '附上兩項的出處。'),
])
def test_shared_native_ref_per_finding_without_copying_quotes(kb,parts):
    from ballagent.answer import assess
    q=' '.join(parts);p=bridge.snapshot(kb.inspect('metric:avg'))
    for second,status in [(['p0'],['supported']*3),([],['supported','open','partial']),(['p9'],['supported','open','partial'])]:
        r=Run();r.task.question=q;r.retain([p])
        for part in parts:r.task.add(part,'planner','original',relation='citations' if part==parts[-1] else None)
        v=Verdict(findings={'o0':['p0'],'o1':second,'o2':['p0']},source_coverage={'o2':['o0','o1']})
        material=assess(q,[],v,r,r.passages)
        assert [item.status for item in r.task.requirements]==status and material.refs==['p0']
        rebuilt=json.loads(json.dumps(r.memory));assert MemoryService.retrieve(rebuilt)==rebuilt
        rebuilt['citations'][0]['text']='changed';assert not MemoryService.retrieve(rebuilt).get('citations')


def test_single_local_finding_does_not_need_a_witness_and_coverage_cannot_add_a_source(kb):
    from ballagent.answer import assess
    parts=['Define a walk.', 'Attach its source.'];q=' '.join(parts);r=Run();r.task.question=q
    for part in parts:r.task.add(part,'planner','original',relation='citations' if part==parts[-1] else None)
    r.retain([bridge.snapshot(kb.inspect(key)) for key in ('metric:walks','metric:era')])
    for targets,status in [(['o0'],'supported'),(['o8'],'open'),(['o1'],'open')]:
        v=Verdict(findings={'o0':['p0'],'o1':['p0','p1']},source_coverage={'o1':targets})
        material=assess(q,[],v,r,r.passages)
        assert material.refs==['p0'] and [req.status for req in r.task.requirements]==['supported',status]


def test_coverage_link_cannot_convert_an_independent_fact_into_a_citation(kb):
    from ballagent.answer import assess
    r=Run();parts=['What was the parking fee?', 'Define a splitter.'];r.task.question=' '.join(parts)
    for part in parts:r.task.add(part,'planner','original')
    p=bridge.snapshot(kb.inspect('pitch:FS'));r.retain([p]);v=Verdict(findings={'o0':['p0'],'o1':['p0']},
        source_coverage={'o0':['o1']})
    assess(r.task.question,[],v,r,r.passages)
    assert not r.task.requirements[0].refs and r.task.requirements[1].refs==('p0',) and r.task.status=='partial'
    # A missing semantic association does not displace the established sibling.
    assess(r.task.question,[],Verdict(findings={'o0':[],'o1':['p0']}),r,r.passages)
    assert [req.refs for req in r.task.requirements]==[(),('p0',)]
    assert [e['outcome'] for e in r.memory['provenance']['assessment']['projection']]==parts[1:]
    assess(r.task.question,[],Verdict(findings={'o0':[],'o1':[]}),r,r.passages)
    assert not r.memory and not r.assessment.refs


def test_only_a_native_identity_edge_exempts_a_measurements_repeated_local_pointer(kb):
    from ballagent.answer import assess
    from ballagent.domain import Observation,Scope
    parts=['Identify the award winner.', 'Measure his pitch speed.'];q=' '.join(parts)
    row=Observation(Scope(player='Blake Snell',year=2018,competition='regular',metric='pitch_speed'),605483,'fixture',92,3)
    for origins in [{0:[0]},{}]:
        r=Run();r.task.question=q
        for part,kind in zip(parts,['original','measurement']):r.task.add(part,'planner',kind,temporal='historical')
        r.retain([bridge.snapshot(kb.inspect('award:cy-young:AL:2018'))]);r.origins=origins
        material=assess(q,[row],Verdict(findings={'o0':['p0'],'o1':['p0','r0']}),r,r.passages,origins=origins)
        if origins:
            assert r.task.status=='supported' and material.refs==['p0','r0']
            assert r.memory['provenance']['origins']=={'r0':['p0']}
            # A nonexistent source cannot be rescued by the measurement.
            v=Verdict(findings={'o0':['p9'],'o1':['p9','r0']})
            material=assess(q,[row],v,r,r.passages,origins=origins)
            assert not material.refs and not r.memory and not r.published
        else:
            assert material.refs==['p0','r0'] and r.task.status=='supported'
            assert r.memory['provenance']['origins']=={'r0':[]}  # not a dependent acquisition


@pytest.mark.parametrize('endorsed', [True,False])
def test_measured_row_can_use_native_assessed_identity_edge(kb,endorsed):
    from ballagent.answer import assess
    from ballagent.domain import Observation, Scope
    r=Run();q='Identify the winner. Measure his speed.';r.task.question=q
    r.task.add('Identify the winner.','planner','original',temporal='historical');r.task.add('Measure his speed.','planner','measurement',temporal='historical')
    p=bridge.snapshot(kb.inspect('award:cy-young:AL:2018'));r.retain([p]);subject={'name':'Blake Snell','passage':0}
    # Successor trace: the model separately found the native passage AND
    # redundantly self-attributed the fact. Coverage alone supplies nothing.
    for ref in ([], ['p9'], ['p0']):
        assess(q,[],Verdict(findings={'o0':ref,'o1':[]},source_coverage={'o0':['o0']},referent=subject),r,r.passages)
        assert bool(r.established_subject)==(ref==['p0'])
    assert r.established_subject==('Blake Snell',0)
    row=Observation(Scope(player='Blake Snell',year=2018,competition='regular',metric='pitch_speed'),605483,'fixture',92,3)
    r.origins={0:[0]}
    assess(q,[row],Verdict(findings={'o0':['p0'],'o1':['r0']},source_coverage={'o0':['o0']},
          referent=subject if endorsed else None),r,r.passages,origins=r.origins)
    assert r.task.requirements[1].refs==(('r0',) if endorsed else ())
    assert r.task.requirements[0].refs==('p0',) and bool(r.published)==endorsed
    if endorsed:assert r.memory['provenance']['origins']=={'r0':['p0']}


def test_self_attributed_fact_wakes_waiting_lookup_before_coordinator_fallback(kb,tmp_path):
    # One scripted turn, a real local record and a *synthetic* season partition.
    from datetime import date
    import pyarrow as pa
    import pyarrow.parquet as pq
    from ballagent.model import ResponseSchemaError

    record=kb.inspect('award:cy-young:AL:2018');pid,name=record['people'][0]
    pq.write_table(pa.table(dict(pitcher=[pid]*3, player_name=[name]*3, game_type=['R','R','W'],
        game_date=[date(2018,7,1)]*3,pitch_type=['FF']*3,release_speed=[88.,92.,99.])),tmp_path/'mlb_statcast_2018.parquet')
    parts=['Who won the 2018 AL Cy Young Award (with source)?','How fast were his four-seamers in the 2018 regular season?']
    async def roles(role,prompt,data,schema,r):
        if role=='orchestrator':
            if data['phase']!='initialize':raise ResponseSchemaError('model_schema_mismatch')
            return schema(action='plan',reason='dependent_work',requirements=[{'quote':p,'evidence':kind,'temporal':'historical'}
                for p,kind in zip(parts,('original','measurement'))])
        if role=='planner':return Plan(knowledge=KnowledgeQuery(query=parts[0],year=2018),lookups=[
            dict(player=name,year=2018,metric='pitch_speed',competition='regular',pitch='FF')])
        assert role=='judge'
        return Verdict(findings={'o0':['p0'],'o1':['r0'] if r.results else []},referent={'name':name,'passage':0},
                       source_coverage={'o0':['o0']})
    run=Run();text=asyncio.run(agent.ask(' '.join(parts),root=tmp_path,run=run,call=roles))
    assert run.origins=={0:[0]} and run.task.status=='supported' and not run.task.gaps
    assert record['text'] in text and record['url'] in text and '90.00 mph (2 measured records;' in text
    assert run.events[-1]['method']=='assessed fallback'


def test_explicit_game_needs_the_actual_game_not_an_unscoped_award(kb):
    from ballagent.answer import assess
    parts=['In game number 876543, when did MLBAM 605483 pitch?', 'Who won the 2018 AL Cy Young Award?'];q=' '.join(parts)
    p=bridge.snapshot(kb.inspect('award:cy-young:AL:2018'));r=Run();r.task.question=q
    for part in parts:r.task.add(part,'planner','original',temporal='historical')
    r.retain([p]);material=assess(q,[],Verdict(findings={'o0':['p0'],'o1':['p0']}),r,r.passages)
    assert material.gaps==parts[:1] and material.refs==['p0']
    assert r.task.requirements[0].refs==() and r.task.requirements[1].refs==('p0',)
    assert [entry['outcome'] for entry in r.memory['provenance']['assessment']['projection']]==parts[1:]


def test_multiple_game_bindings_can_be_partially_then_jointly_established(kb,monkeypatch):
    from ballagent.answer import assess
    from ballagent.knowledge_data import rec
    original=build.authored
    def local():
        yield from original()
        for game,day in [(876540,'2021-06-01'),(876541,'2021-06-02')]:
            yield rec(f'appearance:{game}:10101','history','Observed game',f'In game {game} on {day}, Mae Lynn pitched.',
                      [],'archive','dataset:fixture','test',[2021],[(10101,'Mae Lynn')],game_pk=game,date=day,relation='pitched in game')
    monkeypatch.setattr(build,'authored',local);build.build(kb.path)
    q='Give the dates for games 876540 and 876541.';r=Run(knowledge_local=True);r.task.question=q;r.task.add(q,'planner','original',temporal='historical')
    d={};assert not kb.search(q,diagnostics=d) and d['status']=='scope_limited'
    r.retain([bridge.snapshot(kb.inspect(f'appearance:{game}:10101')) for game in (876540,876541)])
    for refs,status in [(['p1'],'partial'),(['p1','p0'],'supported')]:
        material=assess(q,[],Verdict(findings={'o0':refs}),r,r.passages)
        assert material.refs==sorted(refs) and r.task.status==status


def test_multivalued_join_cannot_be_admitted_as_two_sets_of_keys():
    from ballagent.assessment import check_local_identities
    from ballagent.runtime import Passage
    def p(game,pid):return Passage('test','dataset:test',0,'fixture',{'people':[(pid,'fixture')],'scope':{'game_pk':game}})
    part='Pair game 812340 with MLBAM 20202 and game 812341 with MLBAM 10101.'
    findings={part:['p0','p1']};assert check_local_identities(findings,[p(812340,10101),p(812341,20202)]) and not findings[part]
