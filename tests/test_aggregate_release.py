"""Native SQL over synthetic observations, separate from source permission."""
import pytest

from ballagent import answer, product_composer, sql_tools
from ballagent.domain import ProductVerdict
from test_research_desk import desk
from test_workbench_lineage import sql, workbench


def test_case_bands_and_nested_aggregate_survive_review(desk):
    work = workbench(desk)
    measured = sql(work, '''WITH base AS (
         SELECT pitcher, YEAR(game_date) AS season, release_speed AS v,
                CASE WHEN release_speed >= 85 THEN 'fast'
                     WHEN release_speed < 85 THEN 'slow' ELSE 'missing' END AS band
         FROM pitches WHERE game_type = 'R'),
       arms AS (
         SELECT season, band, pitcher, COUNT(*) AS decisions, COUNT(v) AS measured, AVG(v) AS speed
         FROM base GROUP BY season, band, pitcher)
       SELECT season, band, COUNT(*) AS arms, SUM(decisions) AS decisions,
              SUM(measured) AS measured, AVG(speed) AS equal_arm_mean
       FROM arms GROUP BY 1,2 ORDER BY band''')
    assert measured['rows'] == [[2021,'fast',2,2,2,89.], [2021,'missing',1,1,0,None], [2021,'slow',2,3,3,76.5]]
    answer.assess(work.question, [], ProductVerdict(findings={'o0':['t0']}), work.run)
    table, = product_composer.context(work.question, work.run, True)['analysis_tables']
    assert table['rows'] == measured['rows']
    assert work.run.memory['native_tables']['t0']['code'].startswith('WITH base')


def test_population_join_and_conditional_reduction(desk):
    work = workbench(desk)
    result = sql(work, '''WITH eligible AS (
        SELECT pitcher, AVG(release_speed) AS baseline FROM pitches WHERE game_type='R'
        GROUP BY pitcher HAVING COUNT(release_speed) >= 3),
      pairs AS (SELECT p.pitcher, p.release_speed - e.baseline AS delta,
                       p.pitch_type = 'FF' AS is_fastball
                FROM eligible e JOIN pitches p ON e.pitcher=p.pitcher WHERE p.game_type='R')
      SELECT pitcher, COUNT(*) AS rows_seen, COUNT(delta) AS n,
             AVG(delta) FILTER (WHERE is_fastball) AS contrast
      FROM pairs GROUP BY 1''')
    assert result['rows'] == [[101,4,3,10.]]
    scoped = sql(work, '''SELECT COUNT(*) AS rows_seen, AVG(release_speed) AS v
         FROM pitches WHERE game_type='R' AND pitcher IN
              (SELECT DISTINCT pitcher FROM pitches WHERE game_type='W')''')
    assert scoped['rows'] == [[4,80.]]
    joined = sql(work, '''SELECT p.pitcher, COUNT(*) AS n FROM pitches p
        JOIN (SELECT pitcher, AVG(release_speed) AS v FROM pitches GROUP BY pitcher) q
          ON p.pitcher=q.pitcher AND p.release_speed > q.v GROUP BY p.pitcher ORDER BY p.pitcher''')
    assert joined['rows'] == [[101,2],[102,1]]
    # DuckDB's implicit lateral binding preserves individual values.
    correlated = sql(work, '''SELECT q.v,COUNT(*) FROM pitches p JOIN
        (SELECT p.release_speed AS v) q ON true GROUP BY q.v''')
    assert [90.,1] in correlated['rows'] and len(correlated['rows'])==7


def test_window_results_and_grouped_results_are_both_accessible(desk):
    work = workbench(desk)
    cte = '''WITH sequenced AS (
        SELECT *, LAG(pitch_type) OVER (PARTITION BY pitcher ORDER BY game_pk) AS prior_type,
                  LAG(release_speed) OVER (PARTITION BY pitcher ORDER BY game_pk) AS prior_speed
        FROM pitches WHERE game_type='R') '''
    # Sequence here is the fixture's game ID order, not within-game pitch order.
    summary = sql(work, cte + '''SELECT prior_type, COUNT(*) AS n,
        COUNT(release_speed - prior_speed) AS measured, AVG(release_speed - prior_speed) AS delta
        FROM sequenced GROUP BY prior_type ORDER BY prior_type NULLS LAST''')
    assert summary['rows'] == [['CU',1,1,10.], ['FF',3,1,-10.], [None,2,0,None]]
    detail = sql(work, cte + 'SELECT game_pk, prior_speed FROM sequenced ORDER BY game_pk')
    assert detail['rows']==[[0,None],[1,90.],[2,None],[3,70.],[5,None],[6,88.]]
    grouped = sql(work, cte + 'SELECT prior_speed, COUNT(*) FROM sequenced GROUP BY prior_speed')
    assert [None,3] in grouped['rows']


def test_ranked_detail_and_derived_measurement_page(desk):
    work = workbench(desk)
    result = sql(work, """SELECT game_pk, release_speed, release_speed - 80 AS delta,
                       RANK() OVER (ORDER BY release_speed DESC) AS ordinal
                       FROM pitches WHERE release_speed IS NOT NULL
                       ORDER BY ordinal LIMIT 2 OFFSET 1""")
    assert result['rows']==[[0,90.,10.,2],[5,88.,8.,3]]
    assert sql(work,'SELECT DISTINCT delta FROM t0 ORDER BY delta','artifacts')['rows']==[[8.],[10.]]
    best=sql(work,'''SELECT pitcher, game_pk, release_speed FROM pitches
        QUALIFY ROW_NUMBER() OVER (PARTITION BY pitcher ORDER BY release_speed DESC,game_pk)=1
        ORDER BY pitcher''')
    assert best['rows']==[[101,4,100.],[102,5,88.]]


def test_duckdb_shadowed_columns_require_distinct_aliases():
    statement='WITH x AS (SELECT pitcher, release_speed AS PITCHER FROM pitches) SELECT COUNT(*) FROM x'
    with pytest.raises(sql_tools.ToolError, match='same column'):
        sql_tools.compile_query(statement,'parquet',{'pitches'})


@pytest.mark.parametrize('statement', [
    'SELECT release_speed, COUNT(*) FROM pitches GROUP BY (1)',
    'SELECT 1 AS release_speed, COUNT(*) FROM pitches GROUP BY release_speed',
    'SELECT pitcher, COUNT(*) OVER () FROM pitches',
    'SELECT release_speed, COUNT(*) FILTER (WHERE release_speed > 80) OVER () FROM pitches',
    'SELECT (SELECT release_speed FROM pitches LIMIT 1), COUNT(*) FROM pitches',
    'SELECT q.v,COUNT(*) FROM pitches p JOIN (SELECT p.release_speed AS v) q ON true GROUP BY q.v',
    'SELECT q.v,COUNT(*) FROM pitches p JOIN (SELECT release_speed AS v) q ON true GROUP BY q.v',
    'SELECT q.release_speed,COUNT(*) FROM pitches p JOIN (SELECT p.* FROM pitches p) q ON true GROUP BY q.release_speed',
    'SELECT q.v,COUNT(*) FROM pitches p JOIN (WITH s AS (SELECT p.release_speed AS v) SELECT * FROM s) q '
    'ON true GROUP BY q.v',
    'SELECT COUNT(*) FROM pitches WHERE release_speed IN (SELECT release_speed FROM pitches)',
    'SELECT MAX(v) FROM (SELECT release_speed AS v FROM pitches LIMIT 1) chosen',
    'WITH x AS (SELECT release_speed AS k FROM pitches) SELECT k,COUNT(*) FROM x GROUP BY k',
    'WITH x AS (SELECT release_speed AS k FROM pitches), y AS (SELECT k AS stand FROM x) '
    'SELECT stand, COUNT(*) FROM y GROUP BY 1',
    'WITH x AS (SELECT CASE WHEN pitcher IS NULL THEN 0 ELSE release_speed END AS band FROM pitches) '
    'SELECT band, COUNT(*) FROM x GROUP BY 1',
    'WITH x AS (SELECT LAG(pitcher,1,release_speed) OVER (ORDER BY game_pk) AS k FROM pitches) '
    'SELECT k, COUNT(*) FROM x GROUP BY 1',
    'WITH x AS (SELECT ROW_NUMBER() OVER (ORDER BY game_pk) AS ord, release_speed FROM pitches) '
    'SELECT MAX(release_speed) FROM x WHERE ord=1',
    'WITH x AS (SELECT pitcher, release_speed FROM pitches) '
    'SELECT AVG(release_speed) FROM x UNION ALL SELECT release_speed FROM x',
    'WITH x AS (SELECT pitcher, release_speed FROM pitches), y AS (SELECT COUNT(*) FROM x) '
    'SELECT x.release_speed FROM x JOIN y ON TRUE',
    'WITH x AS (SELECT AVG(release_speed) AS m FROM pitches), y AS '
    '(SELECT p.release_speed AS xval, x.m FROM pitches p JOIN x ON TRUE) '
    'SELECT xval, COUNT(*) FROM y GROUP BY xval',
])
def test_unrecognized_lineage_keeps_native_results(desk,statement):
    work=workbench(desk)
    result=sql(work,statement)
    table=work.run.tables[result['ref']]
    assert result['rows'] and result['rows']==table['rows']
    assert table['code']==statement and table['version']['source_relations']==['pitches']


def test_relation_tracking_inside_window_or_mixed_logical_grains():
    # Compiling names does not grant source access.
    expected_sources=({'appearances','player_seasons'},{'pitches'},{'appearances','logs'})
    statements=('''WITH candidates AS (SELECT DISTINCT a.player_id, a.team FROM appearances a JOIN player_seasons s
                        ON a.player_id=s.player_id AND a.team=s.team WHERE a.role='pitcher' AND s.role='pitcher')
                    SELECT team, COUNT(*) FROM candidates GROUP BY team''',
                 '''SELECT pitcher, RANK() OVER (ORDER BY COUNT(*) DESC) AS workload_rank
                    FROM pitches GROUP BY pitcher''',
                 '''WITH paired AS (SELECT a.role, a.team, a.pitch_rows, l.outs,
                       CASE WHEN l.pitcher_order = 1 THEN 'starter' ELSE 'other' END AS bin
                       FROM appearances a JOIN logs l ON a.player_id=l.player_id AND a.team=l.team
                         AND a.game_pk=l.game_pk WHERE a.role='pitcher' AND l.pitcher_order IS NOT NULL)
                    SELECT team, bin, SUM(outs), SUM(pitch_rows) FROM paired GROUP BY team,bin''')
    for expected,stmt in zip(expected_sources,statements,strict=True):
        _,used,_=sql_tools.compile_query(stmt, 'parquet', {'pitches','appearances','logs','player_seasons'})
        assert used==expected
