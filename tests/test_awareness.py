"""Synthetic UTC clock, local edition and archive. Scripted proposals, never a live role or source."""
import asyncio
from datetime import datetime, UTC
import json

import pytest

from ballagent import agent, awareness, composer, knowledge_build, knowledge_runtime
from ballagent.answer import assess
from ballagent.domain import KnowledgeQuery, Observation, Plan, Scope, Verdict
from ballagent.knowledge import Knowledge
from ballagent.runtime import Document, Passage, Run


@pytest.fixture
def edition(tmp_path,monkeypatch):
    path=tmp_path/'private-edition.sqlite3';monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(path))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1');knowledge_build.build(path)
    return Knowledge(path)


def test_catalog_projection_is_request_owned_and_not_a_health_probe(tmp_path,monkeypatch):
    for name in ('mlb_statcast_2009.parquet','mlb_statcast_2013.parquet','private-token.txt'):(tmp_path/name).touch()
    (tmp_path/'mlb_statcast_2099.parquet').symlink_to(tmp_path/'private-token.txt')
    monkeypatch.setenv('BASEBALL_PG_ENABLED','1');monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(tmp_path/'private-token.txt'))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    monkeypatch.setattr(Knowledge,'archive_summary',lambda *a:pytest.fail('private manifest read in processor mode'))
    snapshot=awareness.archive_inventory;calls=[]
    def inventory(root):calls.append(1);return snapshot(root)
    monkeypatch.setattr(awareness,'archive_inventory',inventory)
    monkeypatch.setattr(knowledge_runtime,'hints',lambda *a,**kw:[])
    r=Run(requested_at=datetime(2034,1,1,tzinfo=UTC));views=[]
    async def roles(role,p,d,s,run):
        if role!='composer':
            views.append(d['source_catalog_not_evidence']);assert d['request_utc']=='2034-01-01T00:00:00+00:00'
        if role=='orchestrator':return s(action='finalize',reason='no_feasible_path')
        if role=='planner':return Plan(no_alternative=True)
        return composer.Draft()
    asyncio.run(agent.ask('Scope of the measurements?',root=tmp_path,run=r,call=roles))
    assert len(views)>=3 and len(calls)==1 and all(v==views[0] for v in views)
    view=views[0];assert view['archive']['listed_partition_years']==[2009,2013] and view['postgres']['enabled']
    assert 'not probed' in view['health'] and 'private-token' not in json.dumps(view) and 'local_knowledge_build' not in view
    trace=next(e for e in r.events if e['event']=='request_context')
    assert trace['inventory_ref']==view['archive']['inventory_ref'] and trace['listed_utc']==view['archive']['listed_utc']
    assert trace['listed_utc']!=trace['request_utc'] and 'local_build_ref' not in trace
    assert r.db_left==20 and r.web_left==8 and r.tools_left==6
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0');assert 'local_knowledge_build' not in awareness.catalog(Run(knowledge_local=True),None)


def test_only_local_consumer_gets_manifest_projection(edition):
    d=awareness.catalog(Run(knowledge_local=True),None)['local_knowledge_build']
    assert d['partition_years']==[] and d['records']==edition.status()['records'] and 'historical' in d['freshness']
    assert awareness.archive_inventory(edition.path)['state']=='unavailable'


@pytest.mark.parametrize('text',[
    'Whose colors is that southpaw wearing as the bus pulls away?',
    '開打前的名單上，他究竟披著哪一隊的戰袍？',
    '¿Con qué uniforme sale al diamante al abrirse las puertas?'])
def test_temporal_need_cannot_be_rewritten_as_a_historical_candidate(edition,text):
    r=Run();r.task.question=text;r.task.add(text,'coordinator',temporal='current_state')
    assert knowledge_runtime.gather(KnowledgeQuery(query='2018 Cy Young AL'),r,text) and not r.passages and r.tools_left==6
    old=knowledge_runtime.snapshot(edition.inspect('award:cy-young:AL:2018'));r.retain([old])
    v=Verdict(findings={'o0':['p0']},temporal={'o0':'historical'},disputed=[0])
    out=assess(text,[],v,r,r.passages)
    assert not r.memory and not out.refs and not out.disputed and old.text not in '\n'.join(out.lines)


def test_archive_and_clock_relative_rows_keep_independently_scoped_sibling(tmp_path):
    for year in (2010,2012):(tmp_path/f'mlb_statcast_{year}.parquet').touch()
    run=Run(requested_at=datetime(2030,1,1,tzinfo=UTC));run.source_catalog=awareness.catalog(run,tmp_path)
    last='開檔中壓軸那一季的球速';prior='日曆剛剛翻篇的那一年呢';q=last+'；'+prior
    run.task.question=q;run.task.add(last,'planner','measurement',temporal='latest_archive');run.task.add(prior,'coordinator','measurement',temporal='previous_year')
    def row(year):return Observation(Scope(player='Edda Crow',year=year,competition='regular',metric='pitch_speed'),12,f'mlb_statcast_{year}.parquet',90,2)
    out=assess(q,[row(2010),row(2012)],Verdict(findings={'o0':['r1'],'o1':['r0']},temporal={'o1':'historical'}),run)
    assert out.refs==['r1'] and run.task.status=='partial' and '2010 regular season' not in '\n'.join(out.lines)
    out=assess(q,[row(2010),row(2012),row(2029)],Verdict(findings={'o0':['r1'],'o1':['r2']}),run)
    assert out.refs==['r1','r2'] and run.task.status=='supported'


def test_historical_vocabulary_does_not_preempt_role_or_publisher_policy(edition):
    q='Now, take me back to the 2018 AL Cy Young Award.';r=Run();r.task.question=q
    r.task.add(q,'coordinator',temporal='historical')
    assert not knowledge_runtime.gather(KnowledgeQuery(query=q,collection='history'),r,q)
    out=assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages)
    assert out.refs==['p0'] and r.memory and r.task.status=='supported'
    assert not edition.search('According to Wikipedia, '+q)


def test_current_original_requires_actual_request_document_not_old_link():
    q='Is the delay still in effect?';r=Run();r.task.question=q;r.task.add(q,'planner',temporal='current_state')
    p=Passage('Updates','https://example.test/log',0,'Play has resumed.');r.retain([p]);v=Verdict(findings={'o0':['p0']})
    assert not assess(q,[],v,r,r.passages).refs
    r.documents[p.url]=Document(p.title,p.url,[]);assert not assess(q,[],v,r,r.passages).refs
    r.documents[p.url].blocks=[p.text];assert assess(q,[],v,r,r.passages).refs==['p0']


def test_newly_fetched_original_is_not_automatically_evidence_for_last_year():
    r=Run(requested_at=datetime(2033,1,1,tzinfo=UTC));q='Who led the parade last calendar year?'
    r.task.question=q;r.task.add(q,'planner',temporal='previous_year')
    for y in (1958,2032):
        p=Passage('Programs','https://example.test/program',0,f'In {y} Mara led the parade.')
        r.documents[p.url]=Document(p.title,p.url,[p.text]);text=assess(q,[],Verdict(findings={'o0':['p0']}),r,[p])
        assert bool(text.refs)==(y==2032)


def test_unseen_relative_ask_uses_clock_not_the_last_available_file(tmp_path):
    from test_cognitive import file,measure
    file(tmp_path);r=Run(requested_at=datetime(2030,1,1,tzinfo=UTC));q='Le calendrier vient de tourner : quelle était la vitesse de Ella Cruz pendant l’année écoulée ?'
    async def roles(role,p,d,s,run):
        if role=='orchestrator':return s(action='plan' if d['phase']=='initialize' else 'finalize',reason='evidence_ready',requirements=[{'quote':q,'temporal':'previous_year','evidence':'measurement'}])
        if role=='planner':return Plan(lookups=[measure('Ella Cruz')],no_alternative=True)
        if role=='judge':return Verdict(findings={'o0':['r0']})
        return composer.Draft()
    text=asyncio.run(agent.ask(q,root=tmp_path,run=r,call=roles));assert r.results and not r.published and not r.memory
    assert r.task.status!='supported' and '81.00 mph' not in text


@pytest.mark.parametrize('retry',['knowledge','dependent_row'])
def test_freshness_applies_to_reused_article_even_if_requested_with_a_pronoun(edition,retry):
    q='About that article: is he still wearing their colors?';old=knowledge_runtime.snapshot(edition.inspect('award:cy-young:AL:2018'));r=Run()
    previous={'question':'Who received the 2018 AL award?','cited_name':'Blake Snell','observations':[],'citations':[old.native()]}
    async def roles(role,p,d,s,run):
        if role=='orchestrator':return s(action='plan' if d['phase']=='initialize' else 'finalize',reason='dependent_work',use_prior_subject=True,requirements=[{'quote':q,'temporal':'current_state'}])
        if role=='planner':
            if retry=='dependent_row':return Plan(no_alternative=True,lookups=[{'player':None,'year':2019,'competition':'regular','metric':'pitch_speed'}])
            return Plan(no_alternative=True,knowledge=KnowledgeQuery(query='Blake Snell 2018 award'))
        return composer.Draft()
    text=asyncio.run(agent.ask(q,root=None,run=r,call=roles,previous=previous));assert text and not r.passages and not r.results and not r.cited_name and not r.memory and old.text not in text


@pytest.mark.parametrize('calendar_basis',['current_utc_year','request_year'])
def test_continuation_does_not_rebase_calendar_requirement_at_new_year(tmp_path,calendar_basis):
    from ballagent.stores import ConversationStore
    from test_cognitive import file,measure
    q='How fast were Ella Cruz’s cutters during the year that just began?'
    old=Run(requested_at=datetime(2016,12,31,23,59,tzinfo=UTC));old.task.question=q
    old.task.add(q,'coordinator','measurement',temporal=calendar_basis)
    old.event('objective_terminal',status='partial',requirements=old.task.view(diagnostic=True))
    store=ConversationStore();store.commit('a',q,old);file(tmp_path);r=Run(requested_at=datetime(2017,1,1,tzinfo=UTC))
    async def roles(role,p,d,s,run):
        if role=='orchestrator':return s(action='plan' if d['phase']=='initialize' else 'finalize',reason='dependent_work',resume_unresolved=True)
        if role=='planner':return Plan(no_alternative=True,lookups=[measure('Ella Cruz')])
        if role=='judge':return Verdict(findings={'o0':['r0']},context_only=[1])
        return composer.Draft()
    asyncio.run(agent.ask('Continue the unresolved part.',root=tmp_path,run=r,call=roles,previous=store.get('a')))
    assert 'unresolved' in r.task.requirements[0].temporal and not r.published


@pytest.fixture
def observed_edition(tmp_path,monkeypatch):
    from datetime import date
    import pyarrow as pa
    import pyarrow.parquet as pq
    root=tmp_path/'archive';root.mkdir()
    for y,code,pid,name in [(2031,'R',81,'Lark, Edda'),(2033,'W',19,'Oak, Ana')]:
        pq.write_table(pa.Table.from_pylist([{'pitcher':pid,'player_name':name,'game_date':date(y,6,7),'game_type':code,'game_pk':100000+y,'release_speed':86.}]),root/f'mlb_statcast_{y}.parquet')
    p=tmp_path/'corpus.sqlite3';knowledge_build.build(p,root)
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1');monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(p))
    return root,Knowledge(p)


def test_actual_inventory_and_edition_are_not_the_same_coverage(observed_edition,tmp_path):
    root,k=observed_edition;r=Run(knowledge_local=True);view=awareness.catalog(r,root);a=view['archive'];build=view['local_knowledge_build']
    assert a['state']=='listed' and a['listed_partition_years']==[2031,2033] and build['ref']==k.status()['fingerprint']
    assert build['observed_date_span']==['2031-06-07','2033-06-07'] and build['observed_game_types']==['R','W'] and build['coverage_years']==[2031,2033]
    assert view['postgres']['date_coverage']=='unknown' and 'current partition contents not checked' in build['relation_to_archive']
    f=root/'mlb_statcast_2033.parquet';f.write_bytes(b'Unverified replacement with the same filename')
    assert awareness.archive_inventory(root)['inventory_ref']!=a['inventory_ref']
    f.unlink();other=awareness.catalog(r,root);assert 'may be stale' in other['local_knowledge_build']['relation_to_archive']
    assert other['archive']['listed_partition_years']==[2031] and other['local_knowledge_build']['observed_date_span']==build['observed_date_span']
    assert '2033-06-07' not in json.dumps(awareness.catalog(Run(),root))
    assert awareness.archive_inventory(tmp_path/'missing')['state']=='unavailable'


def test_corrupted_summary_cannot_become_verified_metadata(observed_edition):
    import sqlite3
    root,k=observed_edition
    with sqlite3.connect(k.path) as c:c.execute("UPDATE records SET body='{}' WHERE ref LIKE 'coverage:%'")
    view=awareness.catalog(Run(knowledge_local=True),root)
    assert view['local_knowledge_build']=={'metadata':'unavailable'} and view['archive']['state']=='listed'


def test_latest_entity_needs_directory_not_merely_latest_file_or_any_appearance(observed_edition):
    root,k=observed_edition;q='Take Edda Lark’s last represented pitching season and report her measured speed in it.'
    r=Run(knowledge_local=True);r.source_catalog=awareness.catalog(r,root);r.task.question=q;r.task.add(q,'planner',temporal='latest_entity_season')
    assert knowledge_runtime.gather(KnowledgeQuery(query='Edda Lark',collection='player'),r,q) is None
    directory=r.passages[0];assert awareness.directory_season(r,directory)==(81,2031)
    def row(y,pid=81):return Observation(Scope(player='Edda Lark',year=y,competition='regular',metric='pitch_speed'),pid,f'mlb_statcast_{y}.parquet',86,1)
    rows=[row(2033),row(2031),row(2031,13)]
    for pointers,expected,disputed in [(['r1'],[],[]),(['p0','r1'],[],[0]),(['p0','r0'],['p0'],[]),(['p0','r2'],['p0'],[]),(['p0','r1'],['p0','r1'],[])]:
        out=assess(q,rows,Verdict(findings={'o0':pointers},disputed=disputed),r,r.passages);assert out.refs==expected
    # A literal last-partition request is different: Edda's directory cannot
    # establish a 2033 observation, but a player directory with that year can.
    newer=Run(knowledge_local=True);newer.source_catalog=r.source_catalog;newer.task.question=q;newer.task.add(q,'planner',temporal='latest_archive')
    assert not awareness.eligible(newer,q,directory)
    ana=knowledge_runtime.snapshot(k.inspect('player:mlbam:19'));assert awareness.eligible(newer,q,ana)
    assert not awareness.eligible(newer,q,knowledge_runtime.snapshot(k.inspect('appearance:102033:19')))


def test_native_day_is_temporal_evidence_without_a_redundant_role_label(observed_edition):
    _,k=observed_edition;p=knowledge_runtime.snapshot(k.inspect('appearance:102033:19'))
    for when,basis,valid in [('on 2033-06-07',None,True),('on 2033-06-08',None,False),('on 2033-06-07','current_state',False),
                             ('strictly before 2033-06-07',None,False),('after 2033-06-07','historical',False)]:
        r=Run(knowledge_local=True);q=f'What appearance was recorded {when}?';r.task.question=q
        r.task.add(q,'planner','original',temporal=basis);r.retain([p])
        material=assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages)
        assert bool(material.refs)==bool(r.memory)==valid
    # Even a shortened role label belongs to the original clause. Compare
    # native days with a strict bound; don't treat its year/day as equality.
    for cutoff,ok in [('2033-06-07',False),('2033-06-08',True),('2034-01-01',True)]:
        label='Describe one pitching appearance';q=f'{label} before {cutoff}.'
        r=Run(knowledge_local=True);r.task.question=q;r.task.add(label,'planner','original',temporal='historical');r.retain([p])
        out=assess(q,[],Verdict(findings={'o0':['p0']}),r,r.passages)
        assert bool(out.refs)==bool(r.memory)==ok
        diag={};hits=k.search(f'Ana Oak before {cutoff}',entity=19,collection='history',diagnostics=diag)
        assert (p.knowledge['ref'] in [h['ref'] for h in hits+diag['leads']])==ok


def test_retained_inactive_directory_cannot_establish_latest_season(observed_edition):
    import pyarrow as pa
    import pyarrow.parquet as pq
    root,k=observed_edition;q='Last observed pitching year for Edda Lark?';r=Run(knowledge_local=True)
    r.source_catalog=awareness.catalog(r,root);r.task.question=q;r.task.add(q,'planner',temporal='latest_entity_season')
    old=knowledge_runtime.snapshot(k.inspect('player:mlbam:81'));assert awareness.eligible(r,q,old)
    f=root/'mlb_statcast_2033.parquet';rows=pq.read_table(f).to_pylist();rows.append(rows[0]|{'player_name':'Lark, Edda','pitcher':81});pq.write_table(pa.Table.from_pylist(rows),f)
    knowledge_build.build(k.path,root);assert knowledge_runtime.intact(old.native()) and not awareness.eligible(r,q,old)
    current=knowledge_runtime.snapshot(k.inspect('player:mlbam:81'));assert not awareness.eligible(r,q,current)
    r.source_catalog=awareness.catalog(r,root);assert awareness.directory_season(r,current)==(81,2033)
