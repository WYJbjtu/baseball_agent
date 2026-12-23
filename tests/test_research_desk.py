"""Product paths with private temp ledgers and synthetic Statcast rows. No network."""
import asyncio
from datetime import date
import json
import os
import time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import access, aggregate, analytics, awareness, composer, model, product, source_http, web
from ballagent.agent import ask
from ballagent.domain import Ranking
from ballagent.execution import Execution
from ballagent.runtime import Run, Stop
from tools.confirm_product_addresses import public_answer


@pytest.fixture
def desk(tmp_path,monkeypatch):
    monkeypatch.setattr(os,'environ',os.environ.copy())  # product startup sets process defaults
    monkeypatch.setenv('HOME',str(tmp_path));monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    monkeypatch.setattr(access,'directory',lambda:tmp_path/'allocation')
    for name in ('BASEBALL_WEB_ENABLED','BASEBALL_WEB_PUBLISHERS','BASEBALL_SEARCH_INDEX','BASEBALL_WIKI_CONTACT','BASEBALL_WEB_CONTACT','BASEBALL_NPS_API_KEY'):
        monkeypatch.delenv(name,raising=False)
    product.configure_research()
    pq.write_table(pa.table(dict(player_name=['Able, Jane']*5+['Gray, Jo']*2,pitcher=[101]*5+[102]*2,
        game_type=['R']*4+['W','R','R'],game_date=[date(2021,5,4)]*7,game_pk=list(range(7)),
        pitch_type=['FF','FF','CU',None,'FF','FF','CU'],release_speed=[90.,None,70.,80.,100.,88.,78.],
        release_spin_rate=[2000.,2400.,None,1900.,2100.,2200.,2400.],plate_x=[1.]*7)),tmp_path/'mlb_statcast_2021.parquet')
    return tmp_path


def test_projection_is_one_bounded_acquisition_per_cohort(desk):
    w=Execution(Run(),desk,'Compare Jane Able and Jo Gray.',{},False)
    s=aggregate.Aggregate(year=2021,players=('Jane Able','Jo Gray'),means=('mph','rpm','horizontal_break_ft'))
    w.groups[s]=False
    assert 'partition lacks horizontal_break_ft' in analytics.drain_groups(w)
    assert w.run.tools_left==5 and [r.samples for r in w.run.results]==[4,2]
    cells=w.run.results[0].breakdown
    assert cells[0]=={'pitch':'FF','rows':2,'usage_pct':50.,'mph':[90.,1],'rpm':[2200.,2]}
    assert sum(c['usage_pct'] for c in cells)==100 and any(c['pitch'] is None for c in cells)
    assert all('horizontal_break_ft' not in c for c in cells)
    assert not analytics.drain_groups(w) and w.run.tools_left==5


def test_ranked_cohort_binds_native_inputs(desk):
    from ballagent.domain import Plan
    w=Execution(Run(),desk,'Compare the two highest mean pitch speeds.',{},False)
    rank=Ranking(scope=dict(player=None,year=2021,competition='regular',metric='pitch_speed'),minimum=1,direction='highest',limit=2)
    assert w.register(Plan(rank=rank));w.groups[aggregate.Aggregate(year=2021,players='ranked')]=False
    assert not analytics.drain_groups(w) and w.run.tools_left==4
    assert w.run.rank_links=={2:0,3:1} and [r.player_id for r in w.run.results[:2]]==[r.player_id for r in w.run.results[2:]]


def test_product_status_holds_and_expired_operator_confirmation(desk,monkeypatch):
    r=product.Limits().run();assert web.available(r)==['web']
    c=awareness.catalog(r,desk);assert c['web']['last_http']=={} and c['example_partition']['break_fields_present'] is False
    path=product.directory()/'verified-addresses.json';path.write_text(json.dumps({'expires':time.time()-1,'addresses':{'api.mwmbl.org':'1.1.1.1'}}));path.chmod(0o600)
    assert not web.available(r) and 'expired' in awareness.catalog(r,desk)['web']['origin_limitations']['api.mwmbl.org']
    with pytest.raises(Stop,match='expired'):
        asyncio.run(source_http.get('api.mwmbl.org','/api/v1/search/',{},'discovery',r,web.JSON))
    assert not access.directory().exists() and not r.events
    path.unlink();access.directory().mkdir(mode=0o700);ledger=access.directory()/'api.mwmbl.org'
    ledger.write_text('{"held":"provider restriction"}');ledger.chmod(0o600)
    assert web.available(r)==[] and 'held' in web.host_limitation('api.mwmbl.org',r)
    assert 'crossref' not in web.available(r)
    monkeypatch.setenv('BASEBALL_WEB_ENABLED','0');product.configure_research();assert web.available(r)==[]


def test_publisher_stop_is_scoped_but_model_refusal_stops_the_turn(desk):
    r=product.Limits().run();r.web_closed.add('www.nps.gov')
    r.event('read_stop',provider='www.nps.gov',refused=True,reason='publisher robots policy restricts acquisition')
    r.outbound();assert 'web' in web.available(r)
    assert not web.remember(r,[('Article','https://www.nps.gov/places/subject.htm')],web.publishers())
    r.event('model_refusal',role='judge')
    with pytest.raises(Stop):r.outbound()


def test_confirm_only_verified_exact_name_or_cname():
    def record(name,kind,data):return dict(name=name,type=kind,data=data)
    rows=[record('origin.example.',5,'alias.example.'),record('alias.example.',1,'1.1.1.1')]
    assert public_answer(dict(Status=0,Answer=rows),'origin.example')=='1.1.1.1'
    with pytest.raises(ValueError):public_answer(dict(Status=0,Answer=rows+[record('alias.example.',1,'127.0.0.1')]),'origin.example')
    with pytest.raises(ValueError):public_answer(dict(Status=0,Answer=rows),'other.example')


def test_followup_specialist_receives_assessed_season_not_just_name(desk):
    async def role(name,instruction,d,s,r):
        if name=='semantic_interpreter':
            assert 'analytical_focus' not in str(d) and 'rows' not in str(d)
            return s(intent=d['question'],outcome='Pitch mix',depth='Compare players',use_prior_subject='conversation' in d)
        if name=='orchestrator':return s() if d['phase']=='initialize' else s(action='finalize',reason='sufficient_evidence')
        if name=='planner':return s(analysis=True)
        if name=='analytics':
            follow='prior' in r.task.question
            if follow:assert d['earlier']['analytical_focus']['tables'][0]['years']==[2021]
            if not d['entities'] and not follow:return s(tool='resolve_entity',query='Jane Able',years=[2021])
            if any(t['tool']=='execute_sql' for t in d['recent_tools']):return s(tool='finish')
            where=" WHERE game_type='R'"+(" AND pitcher=101" if not follow else '')
            return s(tool='execute_sql',source='parquet',years=[2021],sql='SELECT pitcher, count(*) AS n FROM pitches'+where+' GROUP BY pitcher ORDER BY pitcher')
        if name=='judge':return s(findings={'o0':[list(r.tables)[-1]]})
        assert name=='composer';return s(answer='The observed pitch mix includes both fast and slow pitches. [1]')
    r=product.Limits().run();asyncio.run(ask('Analyze Jane Able in 2021.',root=desk,run=r,call=role))
    s=product.Limits().run();out=asyncio.run(ask('Compare her mix with Jo Gray in that prior season.',root=desk,run=s,call=role,previous=r.memory))
    assert s.tables['t1']['rows']==[[101,4],[102,2]] and 'Evidence:' in out and s.memory is not None


@pytest.mark.parametrize('replans,idle,reason,plans',[(3,2,'no_progress',2),(1,4,'planning_limit',2),(0,2,'planning_limit',1)])
def test_progress_controls(desk,replans,idle,reason,plans):
    async def decide(role,prompt,data,schema,run):
        if role=='semantic_interpreter':return schema(intent=data['question'],outcome='Event details',depth='Historical account')
        if role=='orchestrator':return schema(action='plan') if 'reason' not in schema.model_fields else schema(action='plan',reason='change_strategy')
        assert role in ('planner','composer');return schema()
    r=product.Limits(replan_rounds=replans,no_progress_rounds=idle).run()
    asyncio.run(ask('What happened at the ballpark?',root=desk,run=r,call=decide))
    assert r.task.terminal==reason and sum(e['event']=='plan' for e in r.events)==plans


def test_last_research_round_composes_from_current_evidence(desk,monkeypatch):
    async def compound(query,run,*args,**kwargs):
        # An index handshake, robots and a read are ONE assigned public objective.
        for stage in ('initialize','ready','search','robots','article'):
            run.event('web_status',provider='www.nps.gov',stage=stage,status=200)
        return [],'no usable original passage'
    monkeypatch.setattr(web,'search_collection',compound)
    calls=[]
    async def decide(role,prompt,data,schema,run):
        calls.append(role)
        if role=='semantic_interpreter':return schema(intent=data['question'],outcome='Pitch speed',depth='One measurement')
        if role=='orchestrator':return schema(action='plan')
        if role=='planner':return schema(search='baseball',source='web',lookups=[dict(player='Jo Gray',year=2021,competition='regular',metric='pitch_speed')])
        if role=='judge':return schema(findings={'o0':['r0']})
        assert role=='composer' and data['basis_lines'];return schema(answer='The measured mean was 83 mph. [1]')
    r=product.Limits(research_rounds=1).run();text=asyncio.run(ask('How fast did Jo Gray pitch in 2021?',root=desk,run=r,call=decide))
    assert r.research_rounds==1 and calls==['semantic_interpreter','orchestrator','planner','judge','composer']
    assert r.task.terminal=='research_limit' and 'The measured mean was 83 mph.' in text


def test_product_correction_does_not_buy_an_extra_assessment(desk):
    seen=[]
    async def roles(role,prompt,d,s,r):
        seen.append(role)
        if role=='semantic_interpreter':return s(intent=d['question'],outcome='Player profile',depth='Season overview')
        if role=='orchestrator' and d['phase']!='initialize':return s(action='finalize',reason='sufficient_evidence')
        if role=='orchestrator' or role=='analytics' and seen.count(role)==1:raise model.ResponseSchemaError('model_schema_mismatch')
        if role=='planner':return s(analysis=True)
        if role=='analytics':return s(tool='finish') if r.tables else s(tool='execute_sql',source='parquet',years=[2021],sql="SELECT count(*) AS n FROM pitches WHERE game_type='R' GROUP BY pitcher ORDER BY n DESC")
        if role=='judge':return s(findings={'o0':['t0']})
        return s(answer='The sample contains a mix of pitches. [1]')
    r=product.Limits().run();out=asyncio.run(ask('Describe Jo Gray in 2021.',root=desk,run=r,call=roles))
    assert 'The sample contains' in out and seen==['semantic_interpreter','orchestrator','orchestrator','planner','analytics','analytics','analytics','judge','orchestrator','composer']
