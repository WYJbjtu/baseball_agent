"""Recoverable grain errors, using synthetic aggregate data and the real SQL executor."""
from datetime import date
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import lab, sql_tools
from test_research_desk import desk
from test_workbench_lineage import sql, workbench


@pytest.fixture
def sample(desk):
    pq.write_table(pa.table(dict(
        pitcher=[101,101,101,102,102,102,None,None],
        pitch_type=['CA','CA','FS','CA','CA','FS','FS','FS'],
        game_type=['R']*8,player_name=['Example']*8,
        game_date=[date(2021,4,6)]*8,game_pk=list(range(8)),
        release_speed=[70.,74.,93.,91.,95.,72.,80.,88.],
    )),desk/'mlb_statcast_2021.parquet')
    return workbench(desk)


def query(style='case', statistic='AVG', tail='SELECT * FROM p WHERE nr>=2', count='release_speed'):
    def arm(column):
        match style:
            case 'case':return f"MAX(CASE WHEN game_type='R' THEN {column} END)"
            case 'filter':return f"MAX({column}) FILTER (WHERE g.game_type='R')"
            case 'if':return f"MAX(IF(g.game_type='R',g.{column},NULL))"
    return f"""WITH groups_in AS (
       SELECT pitcher, game_type, pitch_type, COUNT({count}) AS n, {statistic}(release_speed) AS mph
       FROM pitches GROUP BY 1,2,3
    ), p AS (
       SELECT g.pitcher, {arm('n')} AS nr, {arm('mph')} AS speed
       FROM groups_in AS g GROUP BY g.pitcher
    ) {tail}"""


@pytest.mark.parametrize('style',['case','filter','if'])
@pytest.mark.parametrize('statistic',['AVG','MEDIAN'])
def test_paired_pivot_threshold_conflict_is_repairable(sample,style,statistic):
    pooled = query(style,statistic).replace('pitch_type, ','').replace('1,2,3','1,2')
    first = sql(sample,pooled+' ORDER BY pitcher')
    assert first['rows'][0][:2]==[101,3]
    flagged=sql(sample,query(style,statistic))
    assert [101,2,93.] in flagged['rows'] and flagged['columns']==['pitcher','nr','speed']
    assert any('No source group' in msg and 'Pivot drops pitch_type' in msg
               for msg in flagged['population_checks'])
    assert set(sample.run.tables)=={'t0','t1'}
    assert '__ba_pivot' not in sample.run.tables['t0']['executed']
    # Retaining the dimension is also valid. Apply the minimum per subgroup.
    separate=query(style,statistic).replace('g.pitcher','g.pitcher,g.pitch_type')
    assert [101,'CA',2,72.] in sql(sample,separate)['rows']


def test_checked_pivot_preserves_aligned_rows_null_keys_and_aliases(sample):
    out=sql(sample,query(tail="""SELECT a.pitcher, a.nr AS n, a.speed, a.speed-80 AS vs80
        FROM p a WHERE a.nr>1 AND (a.pitcher IS NULL OR a.pitcher<>101) ORDER BY a.pitcher"""))
    assert out['columns']==['pitcher','n','speed','vs80']
    assert out['rows']==[[102,2,93.,13.],[None,2,84.,4.]]
    registered=sample.run.tables['t0']
    assert registered['rows']==out['rows'] and registered['columns']==out['columns']
    assert '__ba_pivot_mismatch' in registered['executed']
    assert 'Pivot drops pitch_type' in registered['version']['population_checks'][0]


def test_paired_pivot_cross_join_and_reusable_sibling(sample):
    conflict=query('filter',count='*',tail=""", total AS (SELECT COUNT(*) AS players FROM p WHERE nr>=2)
        SELECT total.players, p.pitcher, p.nr, p.speed FROM p CROSS JOIN total
        WHERE p.nr>=2 ORDER BY p.speed DESC LIMIT 3""")
    request=lab.Action(tool='execute_sql',source='parquet',years=[2021],sql=conflict,
        also_sql={'source':'parquet','years':[2021],'sql':'SELECT COUNT(*) AS n FROM pitches'})
    result=lab.dispatch(request,sample,sample.run.entity_candidates)
    assert 'Pivot drops pitch_type' in str(result)
    flagged,counts=result['separate_results']
    assert [3,101,2,93.] in flagged['rows'] and 'No source group' in str(flagged['population_checks'])
    assert counts['rows']==[[8]] and list(sample.run.tables)==['t0','t1']
    assert all('93.0' not in str(event) for event in sample.run.events)


@pytest.mark.parametrize('tail',[
    'SELECT pitcher,nr AS peak_usage,speed AS top_speed FROM p',
    'SELECT AVG(speed) AS avg_speed FROM p WHERE nr>=2',
    'SELECT nr, speed FROM p WHERE nr>=2 OR pitcher IS NULL',
    'SELECT nr, speed AS __ba_pivot_mismatch FROM p WHERE nr>=2',
    'SELECT nr, speed FROM p AS __ba_pivot_source WHERE nr>=2',
])
def test_review_only_when_no_unambiguous_sample_filter_or_alias_conflict(sample,tail):
    out=sql(sample,query(tail=tail))
    assert out['rows']
    registered=sample.run.tables['t0']
    assert 'Pivot drops pitch_type' in registered['version']['population_checks'][0]
    assert 'NOT EXISTS' not in registered['executed']


def test_check_keeps_empty_groups_by_measured_value(sample):
    out=sql(sample,query().replace('pitch_type','release_speed'))
    assert out['rows']==[] and not sample.run.tables['t0']['local_only']
    assert 'Pivot drops an extra dimension' in sample.run.tables['t0']['version']['population_checks'][0]


def test_direct_pivot_without_eligibility_filter_retains_review_cue(sample):
    direct=query('filter').replace('), p AS (',')').split(') SELECT * FROM p')[0]
    out=sql(sample,direct)
    assert [101,2,93.] in out['rows']
    assert 'Pivot drops pitch_type' in sample.run.tables['t0']['version']['population_checks'][0]


def test_pivot_arithmetic_complexity_limit_preserves_method_review(sample):
    projections=', '.join('a.speed+'+'+'.join(['1']*30)+f' AS speed_{i}' for i in range(9))
    statement=query(tail=f'SELECT a.nr, {projections} FROM p a WHERE a.nr>=2')
    out=sql(sample,statement)
    assert out['rows']
    table=sample.run.tables['t0']
    assert 'Pivot drops pitch_type' in table['version']['population_checks'][0]
    assert '__ba_pivot' not in table['executed']


def test_lower_extrema_and_quantiles_flag_only_missing_pairs(sample):
    q=query('filter',tail='SELECT pitcher, nr, speed FROM p WHERE nr>=1').replace('MAX(','MIN(')
    q=q.replace('AVG(release_speed)','quantile_cont(release_speed,0.5)')
    flagged=sql(sample,q)
    assert [101,1,72.] in flagged['rows'] and 'No source group' in str(flagged['population_checks'])
    ok=sql(sample,q+' AND p.pitcher<>101')
    assert ok['rows']==[[102,1,72.]] and 'No source group' not in str(ok['population_checks'])


def test_probe_cannot_supply_new_positional_sort_key(sample):
    q=query(tail='SELECT speed FROM p WHERE nr>=2 ORDER BY 2')
    with pytest.raises(sql_tools.ToolError,match='DuckDB'):
        sql(sample,q)
    assert not sample.run.tables
