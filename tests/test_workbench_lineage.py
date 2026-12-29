"""Checked SQL semantics and artifact reuse on synthetic pitch rows."""
import asyncio
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import answer, artifacts, lab, product, product_composer, sql_tools
from ballagent.domain import ProductVerdict
from ballagent.execution import Execution
from ballagent.sql_lineage import row_version
from test_research_desk import desk


def workbench(desk):
    run=product.Limits().run()
    run.source_catalog={'archive':{'listed_partition_years':[2021]}}
    question='Compare measured pitch speeds in the regular season.'
    run.task.question=question
    run.task.add(question,'coordinator','measurement')
    return Execution(run,desk,question,{},False)


def sql(work,statement,source='parquet'):
    action=lab.Action(tool='execute_sql',source=source,years=[2021] if source=='parquet' else [],sql=statement)
    return lab.tool(action,work,work.run.entity_candidates)


def test_detail_and_aggregate_are_retained_with_complete_ancestry(desk):
    w=workbench(desk);r=w.run
    raw="SELECT pitcher,release_speed FROM pitches WHERE game_type='R'"
    detail=sql(w,raw)
    assert detail['columns']==['pitcher','release_speed'] and len(detail['rows'])==6
    assert [101,90.] in detail['rows'] and [101,None] in detail['rows']
    result=sql(w,'SELECT pitcher, AVG(release_speed) AS v, COUNT(release_speed) AS n FROM t0 GROUP BY pitcher ORDER BY pitcher','artifacts')
    assert result['rows']==[[101,80.0,3],[102,83.0,2]]
    assert result['native_bindings']['samples']=={'v':['n']}
    assert result['native_bindings']['filters']=={'game_type':'R'}
    assert result['native_bindings']['aggregate_source']==dict(source='parquet',years=[2021],fields=detail['columns'])
    answer.assess(w.question,[],ProductVerdict(findings={'o0':['t0','t1']}),r)
    assert r.assessment.refs==['t0','t1'] and set(r.memory['native_tables'])=={'t0','t1'}
    data=product_composer.context(w.question,r,True)
    assert [t['ref'] for t in data['analysis_tables']]==['t0','t1']
    assert raw in [m['code'] for m in data['methods']] and r.memory['native_tables']['t0']['code']==raw
    new=product.Limits().run();lab.import_tables(new,r.memory)
    assert new.tables['t0']['rows']==detail['rows'] and new.tables['t1']['inputs']==['t0']


def test_limited_detail_can_feed_artifact_sql_and_python(desk,monkeypatch):
    w=workbench(desk);r=w.run
    detail=sql(w,'SELECT game_pk,release_speed FROM pitches ORDER BY game_pk LIMIT 2')
    assert detail['rows']==[[0,90.],[1,None]]
    one=sql(w,'SELECT AVG(release_speed) AS m,COUNT(release_speed) AS n FROM t0','artifacts')
    assert one['rows']==[[90.,1]]
    def transform(code,inputs,seconds):
        assert inputs['t0']['rows']==detail['rows']
        return [{'adjusted':inputs['t0']['rows'][0][1]+1}]
    monkeypatch.setattr(lab.sandbox,'execute',transform)
    child=lab.tool(lab.Action(tool='execute_python',input_artifacts=['t0'],
                  code="result=[{'adjusted': t0['rows'][0][1]+1}]"),w,{})
    assert child['rows']==[[91.]] and child['inputs']==['t0']
    assert sql(w,'SELECT adjusted FROM t2','artifacts')['rows']==[[91.]]
    assert set(lab.retain_tables(r,['t3']))=={'t0','t2','t3'}


def test_distinct_appearance_keys_are_not_pitch_counts(desk):
    w=workbench(desk)
    source=sql(w,"SELECT DISTINCT pitcher,game_pk FROM pitches WHERE game_type='R'")
    assert len(source['rows'])==6 and source['native_bindings']['input_grain']=='distinct keys'
    v=sql(w,'SELECT pitcher,COUNT(*) AS appearances FROM t0 GROUP BY pitcher ORDER BY pitcher','artifacts')
    assert v['rows']==[[101,4],[102,2]]
    assert v['native_bindings']['input_grain']=='distinct keys' and 'pitch_counts' not in v['native_bindings']


@pytest.mark.parametrize('statement',[
    'SELECT release_speed FROM t0',
    'SELECT release_speed AS pitcher, COUNT(*) AS n FROM t0 GROUP BY 1',
    'SELECT release_speed, COUNT(*) AS n FROM t0 GROUP BY release_speed',
    'SELECT pitcher, COUNT(*) AS n FROM t0 AS x(speed,pitcher) GROUP BY pitcher',
    'SELECT COUNT(*) OVER () AS n, release_speed FROM t0',
    'SELECT COUNT(*) AS n FROM t0 UNION ALL SELECT release_speed FROM t0',
    'SELECT MAX(release_speed) AS speed FROM t0',
    'SELECT AVG(release_speed) AS speed, COUNT(*) AS n FROM t0',
    'SELECT pitcher,COUNT(*) AS n FROM t0 GROUP BY pitcher ORDER BY AVG(release_speed)',
    'SELECT COUNT(*) AS n FROM t0 WHERE release_speed=86',
    'SELECT AVG(release_speed) AS speed, COUNT(pitcher) AS n FROM t0',
    'SELECT AVG(release_speed) AS speed, COUNT(release_speed) AS n FROM t0 GROUP BY ALL',
    'WITH x AS (SELECT * FROM t0) SELECT COUNT(*) AS n FROM x',
])
def test_detail_supports_general_artifact_queries(desk,statement):
    w=workbench(desk);sql(w,'SELECT pitcher,release_speed FROM pitches')
    result=sql(w,statement,'artifacts')
    assert result['rows'] and result['inputs']==['t0']
    assert w.run.tables[result['ref']]['code']==statement


def two_way(desk):
    table=pa.table(dict(game_date=[date(2021,5,1)]*5,game_type=['R']*5,pitcher=[101,101,102,102,102],
                        player_name=['Able, Jane']*2+['Gray, Jo']*3,batter=[102,102,101,101,101],
                        pitch_type=['FF','FF','CU','FF','CU'],release_speed=[90.,None,70.,93.,75.],
                        description=['called_strike','ball','hit_into_play','hit_into_play','foul'],
                        launch_speed=[None,None,105.,101.,71.]))
    pq.write_table(table,desk/'mlb_statcast_2021.parquet')
    work=workbench(desk);work.run.entity_candidates={'Jane Able':[dict(mlbam=101,name='Jane Able')]}
    return work


def test_singleton_mean_does_not_depend_on_display_lineage(desk,monkeypatch):
    w=two_way(desk)
    sql(w,'SELECT pitcher,release_speed FROM pitches')
    # Two pitches from 101, only one measured speed and no visual metadata.
    monkeypatch.setattr(sql_tools,'display_bindings',lambda *a,**kw:{})
    out=sql(w,'SELECT pitcher,COUNT(*) AS pitches_seen,AVG(release_speed) AS v,COUNT(release_speed) AS n FROM t0 GROUP BY pitcher','artifacts')
    assert [101,2,90.,1] in out['rows'] and not w.run.tables['t1']['local_only']


def test_conditional_role_keeps_the_opponent_from_the_outer_filter(desk):
    w=two_way(desk);w.run.entity_candidates['Jo Gray']=[dict(mlbam=102,name='Jo Gray')]
    sql(w,"SELECT AVG(CASE WHEN pitcher=101 THEN release_speed END) AS v FROM pitches WHERE batter=102")
    scope=row_version(w.run.tables['t0'],{},'pitcher')
    assert {s['role']:s['mlbam'] for s in scope['subjects']}=={'pitcher':101,'batter':102}


@pytest.mark.parametrize('style',['case','filter'])
def test_two_way_same_row_only_matching_measurements_and_non_null_counts(desk,style):
    w=two_way(desk)
    def aggregate(op,col,cond):
        if style=='filter':return f'{op}({col}) FILTER (WHERE {cond})'
        return f'{op}(CASE WHEN {cond} THEN {col} END)'
    pitch="pitcher=101 AND pitch_type='FF'";contact="batter=101 AND description='hit_into_play'"
    q=f'''SELECT EXTRACT(YEAR FROM game_date) AS season,
          {aggregate('AVG','release_speed',pitch)} AS speed,{aggregate('COUNT','release_speed',pitch)} AS measured,
          {aggregate('AVG','launch_speed',contact)} AS velocity,{aggregate('COUNT','launch_speed',contact)} AS contacts,
          COUNT(launch_speed) AS all_ev, COUNT(*) AS all_pitches
          FROM pitches WHERE game_type='R' AND (pitcher=101 OR batter=101) GROUP BY EXTRACT(YEAR FROM game_date)'''
    v=sql(w,q);t=w.run.tables['t0']
    assert v['rows']==[[2021,90.,1,103.,2,3,5]]
    assert 'role_bindings' in v['native_bindings']
    assert not row_version(t,{})['aggregate_columns']
    for role,name,label,denominator,scope in [('pitcher','speed','mean pitch speed','measured',{'pitch_type':'FF'}),
                                             ('batter','velocity','mean exit speed','contacts',{'description':'hit_into_play'})]:
        b=row_version(t,{},role)
        assert b['subjects']==[dict(mlbam=101,name='Jane Able',role=role)]
        assert b['measure_labels']=={name:label} and b['samples']=={name:[denominator]}
        assert b['units']=={name:'mph'} and b['filters']=={'game_type':'R',**scope}
        assert b['season_column']=='season' and b['aggregate_columns']==[name,denominator]
    assert 'role_bindings' in artifacts.review_views(w.run.tables,12000)[0]['native_bindings']
    assert 'role_bindings' in artifacts.evidence_views(w.run.tables,method=False)[0]['native_bindings']


def test_ambiguous_or_incompatible_predicates_do_not_supply_role_or_n(desk):
    w=two_way(desk)
    sql(w,"""SELECT AVG(CASE WHEN pitcher=101 OR batter=101 THEN release_speed END) AS ambig,
             AVG(CASE WHEN pitcher=101 THEN release_speed ELSE 0 END) AS zeroed,
             AVG(CASE WHEN batter=101 THEN launch_speed END) AS exit_mph,
             COUNT(CASE WHEN batter=101 AND description='hit_into_play' THEN launch_speed END) AS unrelated,
             COUNT(*) AS n FROM pitches""")
    version=w.run.tables['t0']['version']
    assert set(version['role_bindings'])=={'batter'} and 'zeroed' not in version['units']
    assert version['samples']['exit_mph']==[] and version['samples']['ambig']==[]


def test_branch_specific_metrics_even_under_identical_alias_and_unit(desk):
    w=two_way(desk)
    left="SELECT 'P' AS side, pitcher AS id, AVG(release_speed) AS mph, COUNT(release_speed) AS n FROM pitches WHERE pitcher=101 GROUP BY pitcher"
    right="SELECT 'B' AS side, batter AS id, AVG(launch_speed) AS mph, COUNT(launch_speed) AS n FROM pitches WHERE batter=101 AND description='hit_into_play' GROUP BY batter"
    sql(w,left);sql(w,right)
    assert not artifacts.comparisons(w.run.tables)
    result=sql(w,left+' UNION ALL '+right);tab=w.run.tables['t2']
    assert result['rows']==[['P',101,90.,1],['B',101,103.,2]]
    assert not artifacts.comparisons({'t2':tab}) and not artifacts.profile(tab['columns'],tab['rows'],tab=tab)
    for tag,role,label in [('P','pitcher','mean pitch speed'),('B','batter','mean exit speed')]:
        branch=row_version(tab,{'side':tag})
        assert branch['role_columns']=={role:'id'} and branch['measure_labels']=={'mph':label}
        assert branch['units']=={'mph':'mph'} and branch['samples']=={'mph':['n']}
    assert not row_version(tab,{'side':'unknown'})['aggregate_columns']


def test_finished_detail_reuses_unchanged_inputs_and_resumes_on_specific_repair(desk):
    w=workbench(desk);calls=[]
    async def role(name,prompt,data,schema,run):
        calls.append(data)
        if len(calls)==1:return schema(tool='execute_sql',source='parquet',years=[2021],sql='SELECT pitcher,release_speed FROM pitches')
        if len(calls)==2:return schema(tool='finish')
        if len(calls)==3:
            assert data['artifacts'][0]['columns']==['pitcher','release_speed']
            return schema(tool='execute_sql',source='artifacts',sql='SELECT COUNT(*) AS n FROM t0',complete_on_success=True)
        return schema(tool='execute_sql',source='artifacts',sql='SELECT AVG(release_speed) AS mean, COUNT(release_speed) AS measured FROM t0',complete_on_success=True)
    def run():asyncio.run(lab.analyze(w.question,w,role))
    run();run()
    assert len(calls)==2 and w.run.events[-1]['reason']=='unchanged inputs'
    w.run.task.assessments.append({'repair_suggestion':'Count rows in the existing sample.','conflicts':[]})
    run();run()
    assert len(calls)==3 and w.run.tables['t1']['rows']==[[7]]
    assert w.run.events[-1]['reason']=='unchanged inputs'
    w.run.task.assessments.append({'repair_suggestion':'Use the measured speed denominator.','conflicts':[]})
    run()
    assert len(calls)==4 and w.run.tables['t2']['rows'][0][1]==6
    assert sum(e['event']=='sql_execution' for e in w.run.events)==3


def test_display_parser_failure_preserves_detail_and_mandatory_source_scope(desk,monkeypatch):
    from ballagent import processing
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','research')
    w=workbench(desk)
    def unsupported(*args,**kwargs):
        raise ValueError('synthetic unsupported binding')
    monkeypatch.setattr(sql_tools,'display_bindings',unsupported)
    monkeypatch.setattr(sql_tools,'result_bindings',unsupported)
    statement='SELECT release_speed AS measured FROM pitches ORDER BY game_pk LIMIT 1'
    view=sql(w,statement)
    assert view['rows']==[[90.]] and view['native_bindings']['binding_warning']
    table=w.run.tables['t0']
    assert table['code']==statement and table['version']['source_relations']==['pitches']
    processing.authorize(w.run,dict(analysis_tables=[view]))
    w.run.context.local_source='logs'
    with pytest.raises(sql_tools.ToolError,match='scope'):
        sql(w,statement)
    assert not processing.allowed_table(w.run,table)
