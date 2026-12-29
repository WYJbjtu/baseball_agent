"""Offline release proofs and recovery using synthetic records only."""
import pytest

from ballagent import lab, planning, processing, sql_tools
from test_foundation import desk as sealed
from test_mart_sql import mart
from test_research_desk import desk
from test_research_hardening import research
from test_workbench_lineage import sql, workbench


def test_contract_dimensions_and_qualified_mart_projection(mart,monkeypatch,research):
    for flag in ('WEB_ENABLED','FOUNDATION_LOGS','FOUNDATION_NAMES','RETROSHEET'):
        monkeypatch.setenv('BASEBALL_'+flag,'1')
    work=sealed(mart)
    def read(query):
        return lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],sql=query),work,{})
    direct=read('SELECT home_starter_id, count(*) AS n FROM game_summaries GROUP BY 1')
    via=read('''WITH sides AS (
          SELECT home_starter_id AS arm FROM game_summaries)
        SELECT arm, count(*) AS n FROM sides GROUP BY ALL''')
    assert sorted(direct['rows'])==sorted(via['rows'])==[[201,1],[202,1]]
    joined=read('''WITH combined AS (
        SELECT p.*, b.hits FROM player_season_profiles p
        JOIN player_batting_seasons b USING (season,game_type,team,retro_id))
        SELECT secondary_positions, SUM(hits) AS h FROM combined
        WHERE secondary_positions IS NOT NULL GROUP BY secondary_positions''')
    assert ['SS',4] in joined['rows']
    assert processing.allowed_table(work.run,work.run.tables[joined['ref']])
    for query in (
        'SELECT home_runs AS home_starter_id, COUNT(*) FROM game_summaries GROUP BY ALL',
        'WITH d AS (SELECT home_runs AS secondary_positions FROM game_summaries) '
        'SELECT secondary_positions, COUNT(*) FROM d GROUP BY 1',
        '''WITH combined AS (SELECT p.*, b.hits FROM player_season_profiles p
           JOIN player_batting_seasons b USING (season,game_type,team,retro_id))
           SELECT hits, COUNT(*) FROM combined GROUP BY ALL''',
    ):
        assert 'rows' not in read(query)


@pytest.mark.parametrize('field',['release_speed', 'release_speed AS pitch_type', '*',
                                  'CASE WHEN pitcher IS NULL THEN 0 ELSE release_speed END AS band'])
def test_group_by_all_never_authorizes_raw_fields(field):
    tree=sql_tools.compile_query(f'SELECT {field}, COUNT(*) FROM pitches GROUP BY ALL','parquet',{'pitches'})[2]
    assert sql_tools.private_result(tree,{})


def test_group_by_all_uses_actual_expression_and_measured_samples(desk,research):
    work=workbench(desk)
    query="""SELECT CASE WHEN pitcher=101 THEN 'A' ELSE 'B' END AS band,
                 COUNT(release_speed) AS n, AVG(release_speed) AS v FROM pitches GROUP BY """
    work.run.entity_candidates={'Jane Able':[dict(mlbam=101,name='Jane Able')]}
    direct=sql(work,query+'1 ORDER BY 1')
    implicit=sql(work,query+'ALL ORDER BY 1')
    assert direct['rows']==implicit['rows']==[['A',4,85.],['B',2,83.]]
    assert implicit['columns']==['band','n','v']
    private=sql(work,'SELECT game_pk, AVG(release_speed) AS v FROM pitches GROUP BY ALL')
    assert 'rows' not in private and 'one measured observation' in private['access']


def test_hidden_singletons_in_joined_summaries_and_transforms(desk,research):
    work=workbench(desk)
    for key in ('game_pk','pitcher'):
        query=f'''WITH a AS (SELECT {key} AS id,AVG(release_speed) AS mean_v FROM pitches GROUP BY 1),
                  b AS (SELECT {key} AS id,COUNT(*) AS n FROM pitches GROUP BY 1)
                  SELECT a.id, a.mean_v, b.n FROM a JOIN b USING(id) ORDER BY 1'''
        result=sql(work,query)
        if key=='game_pk':
            assert 'rows' not in result and 'one measured observation' in result['access']
        else:
            assert result['rows']==[[101,85.,5],[102,83.,2]]
    for expr in ('release_speed + 1', 'coalesce(release_speed,0)'):
        result=sql(work,f'''WITH x AS (SELECT {expr} AS v FROM pitches WHERE game_pk<2)
                             SELECT AVG(v) AS speed FROM x''')
        assert 'rows' not in result
    assert 'rows' not in sql(work,'SELECT SUM(IF(game_pk=3,release_speed,0)) AS v FROM pitches')
    repeated=sql(work,'''WITH x AS (SELECT p.release_speed AS v FROM pitches p
                        JOIN pitches q ON true WHERE p.game_pk=3) SELECT AVG(v) AS speed FROM x''')
    assert 'rows' not in repeated and 'verify the pitch measurement' in repeated['access']


@pytest.mark.parametrize('statement',[
    'SELECT AVG(release_speed) AS overall, SUM(release_speed) FILTER (WHERE game_pk>0) AS part FROM pitches',
    'SELECT SUM(release_speed) - SUM(CASE WHEN game_pk>0 THEN release_speed ELSE 0 END) AS delta FROM pitches',
    'SELECT game_type,AVG(release_speed) AS v FROM pitches GROUP BY ROLLUP(game_type) HAVING COUNT(release_speed)>=2',
])
def test_overlapping_summaries_stay_private(desk,research,statement):
    work=workbench(desk)
    private=sql(work,statement)
    assert 'rows' not in private and 'subtraction' in private['access']
    assert lab.local_reason(work.run.tables['t0'])=='overlapping pitch samples'
    processing.authorize(work.run,dict(analysis_tables=[private]))


@pytest.mark.parametrize('reverse',[False,True])
def test_differencing_across_queries_does_not_discard_independent_counts(desk,research,reverse):
    work=workbench(desk)
    methods=['SELECT AVG(p.release_speed) AS speed FROM pitches p',
             "SELECT COUNT(release_speed) n,SUM(release_speed) s FROM pitches WHERE game_type='R'"]
    if reverse:methods.reverse()
    first=sql(work,methods[0])
    assert 'rows' in first and '__ba_' not in str(first)
    second=sql(work,methods[1])
    assert 'rows' not in second and 'subtraction' in second['access']
    assert 'subtraction' in planning.table_index(work.run)['t1']['release_feedback']
    assert sql(work,'SELECT game_type, COUNT(release_speed) n FROM pitches GROUP BY 1 ORDER BY 1')['rows']==[
        ['R',5],['W',1]]
    assert not work.run.tables['t0']['local_only']
    assert 'rows' in sql(workbench(desk),methods[1])  # no cross-conversation ledger


def test_group_and_total_cannot_reveal_the_suppressed_population(desk,research):
    work=workbench(desk)
    hidden=sql(work,'SELECT game_type, AVG(release_speed) FROM pitches GROUP BY game_type')
    assert 'rows' not in hidden and 'one measured observation' in hidden['access']
    assert not any(k in hidden for k in ('method','columns','labels'))
    safe=sql(work,'SELECT game_type, AVG(release_speed) FROM pitches GROUP BY game_type HAVING COUNT(release_speed)>1')
    assert safe['rows']==[['R',81.2]]
    total=sql(work,'SELECT SUM(release_speed) FROM pitches')
    assert 'rows' not in total and 'subtraction' in total['access']
    assert sql(work,'SELECT COUNT(*) AS decisions,COUNT(release_speed) AS measured FROM pitches')['rows']==[[7,6]]


@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.parametrize('path',['derived','cte','extract'])
def test_equivalent_alias_and_private_aggregate_do_not_bypass_subtraction(desk,research,path,reverse):
    work=workbench(desk)
    def total():
        return sql(work,'SELECT SUM(release_speed) AS total FROM pitches')
    def subset():
        if path=='derived':
            return sql(work,"""SELECT AVG(v) AS speed FROM
                         (SELECT release_speed AS v FROM pitches WHERE game_type='R') p""")
        if path=='cte':
            return sql(work,"""WITH filtered AS (SELECT p.release_speed AS v,p.game_type AS g FROM pitches p)
                           SELECT SUM(v) AS total FROM filtered WHERE g='R'""")
        parent=sql(work,"SELECT release_speed FROM pitches WHERE game_type='R'")
        assert 'rows' not in parent and parent.get('aggregate_input')==['release_speed']
        return sql(work,f"SELECT AVG(release_speed) AS v,COUNT(release_speed) AS n FROM {parent['ref']}",'artifacts')
    first,last=(total,subset) if reverse else (subset,total)
    assert 'rows' in first()
    blocked=last()
    assert 'rows' not in blocked and 'subtraction' in blocked['access']
    assert 'method' not in blocked
    assert sql(work,'SELECT COUNT(release_speed) AS measured FROM pitches')['rows']==[[6]]


@pytest.mark.parametrize('order',[(0,1,2),(2,1,0),(1,0,2)])
def test_multiple_disjoint_categories_cannot_complete_a_complement(desk,research,order):
    work=workbench(desk)
    # Three, two and one measured speed respectively in FF, CU and unclassified.
    queries=["SELECT SUM(release_speed) AS total FROM pitches WHERE pitch_type='FF'",
             "SELECT AVG(release_speed) AS mean_v FROM pitches WHERE pitch_type='CU'",
             "SELECT AVG(release_speed) AS mean_v FROM pitches"]
    for i in order[:-1]:assert 'rows' in sql(work,queries[i])
    private=sql(work,queries[order[-1]])
    assert 'rows' not in private and 'subtraction' in private['access']
    assert 'rows' in sql(work,"SELECT COUNT(*) n FROM pitches WHERE pitch_type IS NULL")
