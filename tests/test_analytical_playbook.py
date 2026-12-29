"""Synthetic contracts for method hints, actual observation grain and delivery."""
from datetime import date
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import (answer, artifacts, awareness, knowledge_query, knowledge_runtime,
                       lab, planning, product, product_composer, sql_tools)
from ballagent.domain import PlanningContext, ProductVerdict
from ballagent.execution import Execution
from ballagent.prompts import Prompts
from test_presentation import request, views
from test_research_desk import desk


@pytest.fixture
def work(desk,monkeypatch):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_DB',str(desk/'not-installed.sqlite3'))
    run=product.Limits().run()
    run.source_catalog={'archive':{'state':'listed','listed_partition_years':[2021]},
                        'postgres':{'enabled':False,'state':'disabled'}}
    q='How often was measured fair contact hard hit?'
    run.task.question=q;run.task.add(q,'coordinator','measurement')
    return Execution(run,desk,q,{},False)


def test_search_methods_by_concept_language_and_scope():
    _,records=knowledge_query.playbook()
    assert len({r['id'] for r in records})==len(records)
    for r in records:
        assert all(r[k].strip() for k in ('method','direction','meaning','check'))
        assert all(set(fields)<=set(sql_tools.COLUMNS) for fields in r['signals'])
        assert knowledge_query.methods(r['id'])[1][0]['id']==r['id']
    for q,expected in [('Isolated power','batting'),('挥空率','discipline'),('打席结果','terminal'),
                       ('場均投球數','grain'),('配球策略','sequence'),('multiple regression','relationships'),
                       ('membership by game','sides'),('BABIP','batting'),('ERA','pitching'),('foul or swinging_strike_blocked','discipline'),
                       ('catcher_interf','terminal'),('球速趋势','time'),('launch angle vs xBA','expected')]:
        assert expected in [r['id'] for r in knowledge_query.methods(q)[1]],q
    assert not knowledge_query.methods('a paragraph about a vacation')[1]  # no PA or AB substrings
    assert not knowledge_query.methods('',field_sets=[{'game_pk'},{'pitcher'},{'inning'}])[1]


def test_schema_bound_affordances_and_scoped_retrieval(work,desk):
    # No assumption that the newest partition describes an older one.
    table=pq.read_table(desk/'mlb_statcast_2021.parquet')
    extra=dict(plate_z=[2.0]*7,description=['foul']*7,events=[None]*7,launch_speed=[None]*7)
    pq.write_table(pa.table(table.to_pydict()|extra),desk/'mlb_statcast_2022.parquet')
    r=work.run;r.source_catalog['archive']['listed_partition_years'].append(2022)
    cat,fields=planning.capabilities(r,work)
    assert not set(extra)&set(fields['parquet']) and 'postgres' not in fields
    info=cat['analytics'];assert info['parquet']['additional_by_year'][2022]==sorted(extra)
    shared=info['possibilities_on_common_fields']['parquet']
    assert 'pitcher-games' in shared['derive'] and 'fair-contact EV' not in str(shared)
    assert 'contact' in str(info['ideas']) and 'hit_into_play' not in str(info)
    result=knowledge_runtime.planner_context(PlanningContext(dataset='parquet',years=[2022],method='contact quality'),work,{})
    assert 'fair-contact EV' in result['dataset']['possibilities_not_evidence']['derive']
    assert 'hit_into_play' in str(result['methods_not_evidence'])
    assert 'other_source' in shared and 'verified starts' in shared['other_source']
    assert 'angle-based' not in str(awareness.affordances(['launch_speed']))
    available=awareness.affordances(['game_pk','at_bat_number','pitch_number','pitcher','pitching_team'])
    assert 'sequences' in available['derive'] and 'exact pitch order' not in available['other_source']
    assert not r.passages and not r.tables and r.tools_left==r.limits.tools


def test_verified_pg_and_parquet_are_separate_capabilities(work):
    r=work.run
    r.pg_inventory={'state':'reader verified','date_coverage':['2025-03-01','2026-05-10'],
                    'tables':{'public.statcast_pitches':dict.fromkeys(('game_pk','pitcher_id','batter_id','inning','events','plate_x'),'bigint')}}
    r.source_catalog['postgres']={k:r.pg_inventory[k] for k in ('state','date_coverage')}
    info,fields=planning.capabilities(r,work);info=info['analytics']
    assert 'opponent IDs' in info['possibilities_on_common_fields']['postgres']['direct']
    assert 'role from entry' in info['possibilities_on_common_fields']['postgres']['proxy']
    assert 'proxy' not in info['possibilities_on_common_fields']['parquet']
    detail=lab.tool(lab.Action(tool='list_datasets'),work,{})['possibilities_not_evidence']
    assert detail['postgres']['methods']==info['possibilities_on_common_fields']['postgres']
    assert detail['parquet']['pitches']==fields['parquet']
    assert '2026' in info['postgres']['checks'] and '2026' not in info['parquet']['checks']
    assert 'pitcher' in fields['postgres'] and 'pitcher_id' not in fields['postgres']
    r.source_catalog['postgres']['state']='reader unavailable'
    assert 'postgres' not in lab.schema_views(work)


def test_role_projections_use_methods_not_facts_and_yield_to_evidence(work,monkeypatch):
    run=work.run;prompts=Prompts(run,work,{})
    a=lab.Action(tool='retrieve_context',query='batting components')
    found=lab.tool(a,work,{})
    assert 'sac_fly_double_play' in str(found) and 'OBP' in str(found)
    assert not run.passages and not run.tables and not run.task.assessments
    payload=prompts.build('analytics',{'objective':'batting components','recent_tools':[
        {'tool':'retrieve_context','result':found}]},lab.Action)
    assert 'sac_fly_double_play' not in str(payload.get('playbook_not_evidence'))
    # Review and synthesis can discover a method from an actual projection,
    # even when the user's wording doesn't include a field or metric name.
    run.task.question='Interpret these results.'
    run.tables['t0']={'version':{'method_fields':['estimated_ba_using_speedangle']}}
    run.tables['t1']={'version':{'method_fields':['launch_angle']},'local_only':True}
    run.tables['t2']={'version':{'method_fields':['pitch_number']}}
    tables=[{'ref':'t0'},{'ref':'t1','access':'private'}]
    for role,word in [('judge','identical'),('composer','luck')]:
        data=prompts.build(role,{'analysis_tables':tables},ProductVerdict)
        hit,=data['playbook_not_evidence'];assert word in hit['guidance']
        assert hit['ref'].startswith('playbook:expected:') and len(hit['guidance'])<280
    assert 'playbook_not_evidence' not in prompts.build('composer',{},ProductVerdict)
    assert 'playbook_not_evidence' not in prompts.build('orchestrator',{},ProductVerdict)
    assert 'playbook_not_evidence' not in prompts.build('web_research',{},ProductVerdict)
    monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_JUDGE','8192')
    data=prompts.project('judge',{'analysis_tables':tables,'playbook_not_evidence':['x'*9000]},ProductVerdict)
    assert data['analysis_tables']==tables and 'playbook_not_evidence' not in data
    monkeypatch.setenv('BASEBALL_PRODUCT_CONTEXT_PLANNER','8192')
    info={'analytics':{'ideas':['x'*9000],'postgres':{'state':'disabled'}}}
    data=prompts.project('planner',{'capabilities_not_evidence':info},PlanningContext)
    assert data['capabilities_not_evidence']=={'analytics':{'postgres':{'state':'disabled'}}}


@pytest.mark.parametrize('gate',['off','strict','collection','excluded','publisher','verify'])
def test_optional_guidance_respects_controls(work,monkeypatch,gate):
    r=work.run
    if gate=='off':monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','0')
    if gate=='strict':r.strict_campaign=True
    if gate=='collection':r.context.required_collection='park'
    if gate=='excluded':r.context.local_material_excluded=True
    if gate=='publisher':r.context.publisher_scope=('some.example',)
    if gate=='verify':r.context.verify_prior=True
    assert not lab.tool(lab.Action(tool='retrieve_context',query='plate appearances'),work,{})
    assert not knowledge_runtime.analytical_hints('whiffs',r,'planner')
    assert not knowledge_runtime.analytical_hints('whiffs',r,'composer')


def test_compact_advice_not_an_analysis_whitelist(work):
    r=work.run
    q='pitch sequence, plate appearances, membership, matchups, contact quality, correlation, chase, career trends'
    for caller,budget in [('planner',600),('analytics',2000),('judge',800),('composer',650)]:
        hints=knowledge_runtime.analytical_hints(q,r,caller)
        assert len(hints)==2 and artifacts.size(hints)<budget
        assert all(set(h)=={'guidance','title','ref'} for h in hints)
    assert not knowledge_runtime.analytical_hints('calendar concentration',r,'analytics')
    result=lab.dispatch(lab.Action(tool='execute_sql',years=[2021],sql='SELECT COUNT(DISTINCT game_date) AS days FROM pitches'),work,{})
    assert result['rows']==[[1]] and not r.passages


def test_measured_count_rate_preserved_through_review_composition_and_card(work,desk):
    data=pa.table(dict(game_date=[date(2021,5,2)]*5,game_type=['R']*5,batter=[123456]*5,
                       player_name=['Test, A']*5,description=['hit_into_play']*3+['foul','ball'],
                       launch_speed=[95.,83.,None,105.,None]))
    pq.write_table(data,desk/'mlb_statcast_2021.parquet')
    sql="""SELECT batter, COUNT(*) AS fair, COUNT(launch_speed) AS measured,
             COUNT(*) FILTER(WHERE launch_speed>=95) AS hard,
             100.0 * COUNT(*) FILTER(WHERE launch_speed>=95) / NULLIF(COUNT(launch_speed),0) AS hard_pct
             FROM pitches WHERE game_type='R' AND description='hit_into_play' GROUP BY batter"""
    table=lab.dispatch(lab.Action(tool='execute_sql',years=[2021],sql=sql),work,{})
    assert table['rows']==[[123456,3,2,1,50.]]
    r=work.run;t=r.tables['t0']
    answer.assess(work.question,[],ProductVerdict(findings={'o0':['t0']}),r)
    for row in [artifacts.review_views(r.tables,5000)[0],product_composer.context(work.question,r,True)['analysis_tables'][0]]:
        b=row['native_bindings'];assert b['filters']=={'description':'hit_into_play','game_type':'R'}
        assert b['ratio_components']=={'hard_pct':dict(numerator='hard',denominator='measured',multiplier=100)}
    assert '100 × hard / measured' in artifacts.display('t0',t,5000)
    spec={'kind':'players','ref':'t0','metrics':[{'column':'hard_pct','unit':'%','n':'fair'}]}
    card,=views(request(t),spec);m=card['records']['t0:0']['metrics']['m0']
    assert m['counts']==dict(numerator=1,denominator=2,columns=['hard','measured'])
    assert m['n'] is None and m['value']==50 and m['unit']=='%'
    assert not views(request(t),dict(spec,metrics=[{'column':'hard_pct','unit':'fraction'}]))
    # Neither an alias nor a similar-looking conditional count is sufficient.
    bad=sql.replace('>=95) AS hard','>95) AS hard')
    tree=sql_tools.compile_query(bad,'parquet',{'pitches'})[2]
    assert 'ratio_components' not in sql_tools.display_bindings(tree)


@pytest.mark.parametrize('source',['parquet','postgres'])
def test_no_default_grand_total_for_multiple_conditional_counts(source):
    hits="SUM(CASE WHEN events='single' THEN 1 ELSE 0 END)"
    measured='SUM(CASE WHEN launch_speed IS NOT NULL THEN 1 ELSE 0 END)'
    query=f'SELECT COUNT(*) AS total,{hits} AS singles,{measured} AS tracked,1.0*{hits}/NULLIF(COUNT(*),0) AS share FROM pitches'
    def tree(sql):return sql_tools.compile_query(sql,source,{'pitches'})[2]
    def pairs(sql):return sql_tools.display_bindings(tree(sql)).get('ratio_components',{})
    assert not sql_tools.ratio_columns(tree(query))
    assert pairs(query)=={'share':dict(numerator='singles',denominator='total',multiplier=1)}
    assert not pairs(query.replace('1.0*','1*'))
    assert not pairs(query.replace(' AS tracked',' AS singles'))
    assert not pairs(query.replace(measured,hits))
    assert not pairs(query.replace("'single'","'double'",1))


def test_checks_distinguish_state_comparisons_from_sequence_and_average_from_pooled_rate():
    def notes(sql):
        tree=sql_tools.compile_query(sql,'parquet',{'pitches'})[2]
        return ' '.join(sql_tools.method_notes(tree))
    state='SELECT balls,strikes,stand,pitch_type,COUNT(*) AS offers FROM pitches GROUP BY 1,2,3,4'
    assert 'adjacency' not in notes(state)
    joined='''SELECT a.balls,a.strikes,b.pitch_type,COUNT(*) AS n FROM pitches a
        JOIN pitches b ON a.game_pk=b.game_pk AND a.batter=b.batter AND a.inning=b.inning GROUP BY 1,2,3'''
    assert 'adjacency' in notes(joined)
    assert 'adjacency' in notes('SELECT COUNT(*) AS n FROM pitches WHERE rowid>1')
    query='''WITH rates AS (SELECT pitcher,COUNT(launch_speed)*1.0 / NULLIF(COUNT(*),0) AS share
            FROM pitches GROUP BY pitcher) SELECT AVG(share),COUNT(*) FROM rates'''
    assert 'usable pairs' in notes(query)
    assert 'usable pairs' not in notes('SELECT AVG(release_speed), COUNT(launch_speed)*1.0/COUNT(*) FROM pitches')


def test_grouping_evidence_survives_derived_results_without_private_cells(work):
    sql="""WITH outings AS (SELECT pitcher,game_pk,COUNT(*) AS workload FROM pitches GROUP BY 1,2)
           SELECT pitcher,COUNT(*) AS outings,AVG(workload) AS mean_pitches FROM outings GROUP BY pitcher"""
    result=lab.dispatch(lab.Action(tool='execute_sql',years=[2021],sql=sql),work,{})
    assert result['native_bindings']['groupings_sql']==[['pitcher'],['pitcher','game_pk']]
    assert planning.table_index(work.run)['t0']['groupings_sql']==result['native_bindings']['groupings_sql']
    parent,=artifacts.methods(work.run.tables,['t0'])
    assert parent['code']==sql
    raw=lab.dispatch(lab.Action(tool='execute_sql',years=[2021],
                                sql='SELECT release_speed FROM pitches ORDER BY game_pk LIMIT 1'),work,{})
    assert raw['rows']==[[90.]] and raw['columns']==['release_speed']
    ref=raw['ref']
    restricted=artifacts.preview(ref,dict(work.run.tables[ref],local_only=True))
    assert restricted['access'] and not {'rows','native_bindings','version'} & restricted.keys()
    assert 'method_fields' not in json.dumps(restricted)
