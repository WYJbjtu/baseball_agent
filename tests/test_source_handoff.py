"""Source assignments retain local observations and respect exclusive publishers."""
import asyncio

import pytest

from ballagent import agent, knowledge_runtime, planning, product, web
from ballagent.domain import Plan
from test_foundation import staged
from test_research_desk import desk
from test_retrieval_service import edition


@pytest.mark.parametrize('scope',[
    'Using only local pitch tracking, summarize velocity.',
    'Consult the sealed pitch-tracking readings exclusively.',
    'Use only our local Statcast pitch tracking.',
    'Use only our locally archived Statcast.',
    'Consult the sealed Parquet exclusively.',
    'Use only offline pitch-by-pitch.',
    '只用本地 Statcast，计算均速。',
    '仅用離線逐球，求均值。',
    '只用本地投球追踪，计算球速。',
    '仅用本地逐球追蹤，计算均值。',
])
def test_tracking_is_an_observation_source_without_an_extra_noun(scope):
    run=product.Limits().run()
    knowledge_runtime.constrain_request(run,scope)
    assert not run.context.publisher_only
    assert run.context.publisher_scope==() and run.context.local_material_excluded
    assert not web.available(run) and not knowledge_runtime.planner_wiki_allowed(run)
    assert planning.normalize_handoff(Plan(analysis=True),run).analysis


@pytest.mark.parametrize('scope',[
    'Use only Local Pitch Tracking Weekly.',
    'Use only pitch-tracking.example.',
    'Use only Statcast.',
    'Use only local Statcast Weekly.',
    'Use only local Statcast. Consult only record.example.',
    '仅用本地 Statcast 网站。',
    '只用本地投球追踪日报，计算球速。',
    'Use only local pitch tracking. Cite only the local Daily News.',
])
def test_tracking_title_or_mixed_targets_cannot_bypass_a_source_lock(scope):
    run=product.Limits().run()
    knowledge_runtime.constrain_request(run,scope)
    assert run.context.publisher_only
    assert not planning.normalize_handoff(Plan(analysis=True),run).analysis


@pytest.mark.parametrize('feed',['local pitch tracking','local Statcast','sealed Parquet'])
def test_local_only_serves_a_measured_turn_without_reader_or_web(desk,feed):
    q=f'Based on our data, count the 2021 pitches using only {feed}.'
    run=product.Limits().run()
    async def role(name,prompt,data,s,r):
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Pitch count',depth='Brief',requirements=[
                dict(quote='count the 2021 pitches',evidence='measurement')])
        if name=='orchestrator':
            return s() if data['phase']=='initialize' else s(action='finalize',reason='sufficient_evidence')
        if name=='planner':return s(analysis=True)
        if name=='analytics':
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer' and data['analysis_tables'][0]['rows']==[[7]]
        return s(answer='The archive has seven recorded decisions [1].')
    text=asyncio.run(agent.ask(q,root=desk,run=run,call=role))
    assert 'seven recorded decisions' in text
    assert not run.passages and not run.documents and run.task.status=='supported'


@pytest.mark.parametrize('quoted', [True,False])
@pytest.mark.parametrize('semantic,upgrade', [(False,'both'),(True,'both'),(True,'original')])
def test_review_only_adds_missing_original_read_when_anchored(desk,quoted,semantic,upgrade):
    directive='independently read the original release'
    q=f'Count 2021 pitches and {directive} to confirm.' if quoted else 'Count 2021 pitches.'
    anchor='Count 2021 pitches' if semantic else q
    run=product.Limits().run()
    async def role(name,prompt,data,s,r):
        if name=='semantic_interpreter':
            needs=[dict(quote=anchor,evidence='measurement',temporal='historical')] if semantic else []
            return s(intent=q,outcome='Count',depth='Short',requirements=needs)
        if name=='orchestrator':
            if data['phase']=='initialize':return s()
            return s(action='finalize',reason='no_feasible_path',requirements=[
                dict(quote=anchor,evidence=upgrade,original_quote=directive if quoted else 'a fabricated scope')])
        if name=='planner':return s(analysis=True)
        if name=='analytics':
            return s(tool='execute_sql',years=[2021],sql='SELECT COUNT(*) AS n FROM pitches',complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer'
        return s(answer='Seven pitches in the archive [1]. No separate confirmation.')
    asyncio.run(agent.ask(q,root=desk,run=run,call=role))
    outcome,=run.task.requirements
    assert outcome.kinds==({'p','r'} if quoted else {'r'})
    assert outcome.quote==anchor and outcome.refs==('t0',)
    assert outcome.status==('partial' if quoted else 'supported')
    if semantic:
        assert outcome.origin=='semantic' and outcome.temporal=={'historical'}


@pytest.fixture
def with_log_slots(staged,tmp_path,monkeypatch):
    from datetime import date
    import pyarrow as pa
    import pyarrow.parquet as pq
    from ballagent import foundation, foundation_logs, foundation_store, retrosheet
    schema=foundation_logs.LOG_SCHEMA
    defaults={f.name:'text' if pa.types.is_string(f.type) else False if pa.types.is_boolean(f.type)
              else None if f.nullable else 0 for f in schema}
    rows=[defaults | dict(gid='SEA202104020',game_date=date(2021,4,2),game_pk=1,game_type='R',
              team='SEA',opponent='BOS',retro_id=f'test{i}',player_id=900000+i,lineup_slot=i,lineup_order=1)
          for i in range(1,10)]
    table=pa.Table.from_pylist(rows,schema=schema).replace_schema_metadata(dict(
        pitch_file_sha256=foundation_store.digest(staged/'mlb_statcast_2021.parquet'),
        zip_sha256='a'*64,register_sha256='b'*64,credit=retrosheet.CREDIT))
    logs=tmp_path/'logs'
    logs.mkdir()
    pq.write_table(table,logs/'logs_2021.parquet')
    linked=tmp_path/'linked'
    foundation.build(tmp_path/'raw',linked,[2021],logs=logs,reuse=staged)
    for name in ('BASEBALL_WEB_ENABLED','BASEBALL_RETROSHEET','BASEBALL_FOUNDATION_LOGS'):
        monkeypatch.setenv(name,'1')
    return linked


def test_recorded_card_gets_covered_log_reader_instead_of_unavailable_season(with_log_slots,edition):
    from ballagent import visual_delivery
    q='Show the Mariners starting order card from April 2, 2021.'
    run=product.Limits().run()
    calls=[]
    async def role(name,prompt,data,s,r):
        calls.append(name)
        if name=='semantic_interpreter':
            return s(intent=q,outcome='Starting order',depth='Short',visuals=[
                dict(kind='lineup',quote='starting order card',members=[dict(year=2021,mode='recorded')])])
        if name=='orchestrator':
            if data['phase']=='initialize':
                assert knowledge_runtime.ready(r)
                return s(action='plan',direct_knowledge=dict(query='Mariners starts'))
            return s(action='finalize',reason='sufficient_evidence',requirements=[
                dict(quote=q,evidence='original',temporal='historical')])
        if name=='planner':
            cat=data['capabilities_not_evidence']
            assert 2021 not in cat['web_research']['retrosheet']['seasons']
            assert cat['analytics']['recorded_batting_order']['check_game_in_seasons']==[2021]
            return s(research='Find the recorded starts',strategy='structured',research_first=True)
        if name=='analytics':
            return s(tool='execute_sql',years=[2021],sql="""SELECT game_date,game_number,team,lineup_slot,
              player_id,COUNT(*) AS n FROM logs WHERE team='SEA' AND game_date=DATE '2021-04-02'
              AND lineup_order=1 GROUP BY 1,2,3,4,5 ORDER BY lineup_slot""",complete_on_success=True)
        if name=='judge':return s(findings={'o0':['t0']})
        assert name=='composer' and len(data['analysis_tables'][0]['rows'])==9
        return s(answer='The starting order follows [1].\n:::visuals\n{"kind":"lineup","mode":"recorded","ref":"t0"}')
    asyncio.run(agent.ask(q,root=with_log_slots,run=run,call=role))
    assert calls.count('analytics')==calls.count('judge')==1
    assert 'web_research' not in calls and not run.passages
    assert run.task.status=='supported' and not run.task.requirements[0].kinds
    assert any(e['event']=='source_upgrade_ignored' for e in run.events)
    assert visual_delivery.report(run)['delivered']=={'lineup':1}


@pytest.mark.parametrize('block',['disabled','website','document','prerequisite','missing_year','proposed','paired'])
def test_recorded_assignment_does_not_redirect_other_sources(with_log_slots,block,monkeypatch):
    from test_foundation import desk as make_work
    work=make_work(with_log_slots)
    r=work.run
    r.task.question='Give the recorded batting order.'
    member=dict(mode='recorded',year=2021)
    r.task.visuals=[dict(kind='lineup',members=[member])]
    plan=Plan(research=True,strategy='structured')
    if block=='disabled':monkeypatch.setenv('BASEBALL_FOUNDATION_LOGS','0')
    if block=='website':knowledge_runtime.constrain_request(r,'According to record.example, who started?')
    if block=='document':r.task.add(r.task.question,'semantic','document')
    if block=='prerequisite':r.external_prerequisite='the recorded batting order'
    if block=='missing_year':member['year']=2022
    if block=='proposed':member['mode']='proposed'
    if block=='paired':plan=plan.model_copy(update={'analysis':'Independent comparison'})
    assert planning.normalize_handoff(plan,r,work=work)==plan


@pytest.mark.parametrize('measure',[
    '2017 postseason plate appearances',
    'regular season walks and strikeouts',
    '2020–2022 stolen bases',
    '2022 release speed',
])
def test_statistic_restriction_preserves_analytics_and_separate_origin_locks(measure):
    q=f'Using only {measure}, compare the groups.'
    run=product.Limits().run()
    knowledge_runtime.constrain_request(run,q)
    assert not run.context.publisher_only
    assert planning.normalize_handoff(Plan(analysis=True),run).analysis
    for locked in (q+' Consult only stats.example.',f'Use only {measure} Weekly.',
                   f'Use only {measure}.example.',f'Cite only {measure}.'):
        other=product.Limits().run()
        knowledge_runtime.constrain_request(other,locked)
        assert other.context.publisher_only
        assert not planning.normalize_handoff(Plan(analysis=True),other).analysis
