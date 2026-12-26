"""Synthetic checks of research methods, retention and authorization boundaries."""
import pytest

from ballagent import artifacts, lab, sql_tools
from test_research_desk import desk
from test_workbench_lineage import sql, workbench
from test_foundation import staged, desk as edition


def test_measured_distribution_and_matched_count(desk):
    work=workbench(desk)
    result=sql(work,"""SELECT pitcher, MEDIAN(release_speed) AS mid,
        QUANTILE_CONT(release_speed,0.25) AS lo, QUANTILE_DISC(release_speed,0.75) AS hi,
        COUNT(release_speed) AS measured, COUNT_IF(release_speed>=85) AS fast
        FROM pitches WHERE game_type='R' GROUP BY pitcher ORDER BY pitcher""")
    assert result['rows']==[[101,80.,75.,90.,3,1],[102,83.,80.5,88.,2,1]]
    bindings=result['native_bindings']
    for name in ('mid','lo','hi'):
        assert bindings['units'][name]=='mph' and bindings['samples'][name]==['measured']
        assert bindings['statistical']['metrics'][name]['sample']=='measured'
    assert bindings['measure_labels']['lo']=='continuous quantile 0.25 pitch speed'
    assert bindings['measure_labels']['hi']=='discrete quantile 0.75 pitch speed'
    assert 'fast' in bindings['statistical']['metrics']
    assert 'rows' not in sql(work,'SELECT MEDIAN(release_speed) OVER () FROM pitches')
    assert 'rows' not in sql(work,'SELECT COUNT_IF(release_speed>85) OVER () FROM pitches')
    sql(work,'SELECT release_speed FROM pitches')
    assert 'rows' not in sql(work,'SELECT MEDIAN(release_speed),COUNT(release_speed) FROM t3','artifacts')


@pytest.mark.parametrize('terms',['GROUPING SETS ((pitcher,pitch_type),(pitcher),())','ROLLUP(pitcher,pitch_type)'])
def test_subtotals_release_only_checked_dimensions(desk,terms):
    work=workbench(desk)
    out=sql(work,f"""SELECT pitcher,pitch_type,GROUPING(pitcher) AS all_arms,
        GROUPING(pitch_type) AS all_types,COUNT(*) AS n
        FROM pitches WHERE game_type='R' GROUP BY {terms}""")
    assert [None,None,1,1,6] in out['rows'] and [101,None,0,1,4] in out['rows']
    assert sum(n for _,_,a,b,n in out['rows'] if a==b==0)==6
    assert out['native_bindings']['identity_columns']=={'pitcher':'pitcher'}
    assert 'statistical' not in out['native_bindings']
    assert artifacts.heterogeneous(work.run.tables['t0'])
    assert not artifacts.profile(out['columns'],out['rows'],tab=work.run.tables['t0'])


@pytest.mark.parametrize('query',[
    'SELECT pitcher, release_speed, COUNT(*) FROM pitches GROUP BY GROUPING SETS ((pitcher),(pitcher,release_speed))',
    'SELECT pitcher, release_speed, COUNT(*) FROM pitches GROUP BY GROUPING SETS ((1),(1,2))',
    'SELECT pitcher, release_speed, COUNT(*) FROM pitches GROUP BY ROLLUP(pitcher,release_speed)',
    'SELECT 1 AS release_speed, COUNT_IF(pitcher=101) FROM pitches GROUP BY GROUPING SETS ((release_speed),())',
    'SELECT release_speed, GROUPING(release_speed) FROM pitches GROUP BY GROUPING SETS ((release_speed),())',
    'WITH s AS (SELECT release_speed AS v FROM pitches) SELECT v, MEDIAN(v) FROM s GROUP BY GROUPING SETS ((v),())',
    'SELECT pitch_type, GROUPING(pitch_type) FROM pitches GROUP BY ROLLUP(pitch_type)',
    'SELECT COUNT(*) FROM pitches GROUP BY GROUPING SETS ((release_speed),())',
])
def test_unreleased_grouping_keys(query):
    tree=sql_tools.compile_query(query,'parquet',{'pitches'})[2]
    assert sql_tools.private_result(tree,{})


@pytest.mark.parametrize('query',[
    'SELECT pitch_type, COUNT(*) FROM pitches GROUP BY ROLLUP(pitch_type),ROLLUP(pitcher)',
    'SELECT pitch_type, COUNT(*) FROM pitches GROUP BY GROUPING SETS ((pitch_type),()),ROLLUP(pitcher)',
    'SELECT quantile_cont(release_speed,pitcher) FROM pitches',
    'SELECT quantile_cont(release_speed,1.5) FROM pitches',
    'SELECT median((pitcher,pitch_type)) FROM pitches',
])
def test_invalid_or_unbounded_shapes(query):
    with pytest.raises(sql_tools.ToolError):
        sql_tools.compile_query(query,'parquet',{'pitches'})


def test_credited_lineup_grain_and_nonadditive_team_runs():
    query="""SELECT lineup_slot, player_id, team, game_number, game_date, is_dh, game_type, game_pk, retro_id, gid,
      COUNT(*) AS n, SUM(hits) AS h,SUM(ab) AS ab,SUM(pa) AS pa,
      SUM(hits)*1.0/NULLIF(SUM(ab),0) AS ba, SUM(runs) AS duplicated
      FROM logs WHERE lineup_order=1 AND game_date=DATE '2021-07-02'
      GROUP BY 1,2,3,4,5,6,7,8,9,10"""
    tree=sql_tools.compile_query(query,'parquet',{'logs'})[2]
    assert not sql_tools.private_result(tree,{})
    meta=sql_tools.display_bindings(tree)['statistical']
    assert meta['grain']=='logs' and len(meta['groups'])==10
    assert meta['scope']=={'lineup_order':1,'game_date':'2021-07-02'}
    assert set(meta['metrics'])=={'n','h','ab','pa','ba'}
    assert meta['metrics']['ba']['counts']=={'numerator':'h','denominator':'ab','multiplier':1}
    with pytest.raises(sql_tools.ToolError):
        sql_tools.compile_query(query,'parquet',{'pitches'})
    raw=sql_tools.compile_query('SELECT gid,retro_id FROM logs','parquet',{'logs'})[2]
    assert sql_tools.private_result(raw,{})


def test_unverified_group_by_feedback_identifies_problem_without_copying_sql():
    query="""SELECT release_speed,launch_speed AS secret_alias,COUNT(*) FROM pitches
        WHERE game_type='secret_literal' GROUP BY release_speed,2"""
    tree=sql_tools.compile_query(query,'parquet',{'pitches'})[2]
    feedback=sql_tools.release_blocker(tree,{})
    assert 'release_speed' in feedback and 'output 2' in feedback and 'secret' not in feedback


def test_isolated_group_keys_missing_cells_and_duplicate_names():
    from ballagent import sandbox
    pytest.importorskip('pandas')
    if sandbox.health()['state']!='verified isolated interpreter':
        pytest.skip('isolated interpreter unavailable')
    data={'t0':{'columns':['side','n'],'rows':[['R',3],['L',6],['R',5]]}}
    code="""import pandas as pd
frame=pd.DataFrame(t0['rows'], columns=t0['columns'])
by_side=frame.groupby('side')['n'].sum()
result={'groups':by_side, 'diff':by_side.to_frame().diff()}"""
    out=sandbox.execute(code,data,10)
    assert out['groups']==[{'side':'L','n':6},{'side':'R','n':8}]
    assert out['diff']==[{'side':'L','n':None},{'side':'R','n':2.}]
    with pytest.raises(sql_tools.ToolError,match='distinct names'):
        sandbox.execute(code+"\nresult=pd.concat([frame,frame],axis=1)",data,10)
    with pytest.raises(sql_tools.ToolError,match='JSON'):
        sandbox.execute(code+"\nresult=by_side / 0",data,10)


def test_program_line_wire_validation_and_execution(desk):
    a=lab.Action.model_validate_json('{"tool":"execute_sql","years":[2021],"sql":["SELECT COUNT(*) AS n","FROM pitches"],"also_sql":{"source":"parquet","years":[2021],"sql":["SELECT COUNT(DISTINCT (game_pk,pitcher)) AS n","FROM pitches"]}}')
    assert a.sql=="SELECT COUNT(*) AS n\nFROM pitches"
    assert isinstance(a.also_sql.sql,str)
    results=lab.dispatch(a,workbench(desk),{})['separate_results']
    assert [item['rows'] for item in results]==[[[7]],[[7]]]
    assert lab.Action(tool='execute_python',code=['if True:','    result=2']).code=='if True:\n    result=2'
    for invalid in [['x'*12000,''],['x']*513,['x',1],[[1]],{'value':'x'}]:
        with pytest.raises(ValueError):lab.Action(tool='execute_sql',sql=invalid)
    with pytest.raises(ValueError):lab.Action(tool='execute_python',code=['x'*16000,'x'])
    with pytest.raises(ValueError):lab.ParallelSQL(source='parquet',sql=[])


def test_inventory_discloses_verified_columns_and_exact_missing_years(staged,monkeypatch):
    w=edition(staged)
    inventory=lab.schema_views(w)['parquet']
    assert 'completed_pa' in inventory['relation_columns']['player_seasons'].split()
    assert 'logs' not in inventory['relation_columns']
    assert inventory['statcast_competition_years_not_census']=={'R':[2021]}
    assert any('bat_speed' in row['fields'].split() and row['years']==[2021] for row in inventory['pitches_all_null'])
    assert not any('release_speed' in row['fields'].split() for row in inventory['pitches_all_null'])
    info=lab.tool(lab.Action(tool='inspect_schema',source='auto',query='plate_appearances',years=[2021]),w,{})
    assert 'completed' in info['plate_appearances']
    assert 'completed' in lab.tool(lab.Action(tool='describe_field',query='plate_appearances.completed'),w,{})
    assert 'unavailable' in lab.tool(lab.Action(tool='describe_field',query='logs.hits'),w,{})
    monkeypatch.setattr(lab.pg,'reader',lambda *args:pytest.fail('disabled reader called'))
    monkeypatch.setattr(lab.knowledge,'available',lambda:False)
    assert lab.resolve('Not A Real Player',w)==[]


def test_batch_resolution_preserves_namesakes_partial_matches_and_permissions(staged,monkeypatch):
    w=edition(staged)
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    monkeypatch.setattr(lab.knowledge,'available',lambda:False)
    monkeypatch.setattr(lab.foundation_names,'directory',lambda *args:{
        101:'A.B. Example Jr.',102:'AB Example Jr.',103:'AB Example Sr.',104:'Sam Jay'})
    params=lab.Action(tool='resolve_entity',queries=['AB Example Jr','Sam Jay','Nobody'])
    batch=lab.tool(params,w,w.run.entity_candidates)
    assert [v['mlbam'] for v in batch['candidates']['AB Example Jr']]==[101,102]
    assert batch['unresolved']==['Nobody'] and 'shared name' in batch['status']
    assert w.run.entity_candidates['Sam Jay']==[{'mlbam':104,'name':'Sam Jay'}]
    w.run.context.local_material_excluded=True
    assert not lab.tool(params,w,{})['candidates']
