"""Independent synthetic populations and corrected findings."""
from fractions import Fraction

import pytest

from ballagent import answer, artifacts, comparison, populations, sql_tools
from ballagent.domain import ProductVerdict
from test_presentation import native, request, views
from test_research_desk import desk
from test_workbench_lineage import workbench, sql


def test_scalar_alias_and_matching_units_do_not_merge_different_method_or_scope():
    query="SELECT AVG(release_speed) AS v, COUNT(release_speed) AS n FROM pitches WHERE game_type='R'"
    base=dict(native(query,'v n',[[91.,30]]),code=query)
    later=dict(base,rows=[[94.,12]],years=[2022])
    result,=artifacts.comparisons({'t0':base,'t1':later})
    assert result['same_named_columns_only']['v']['difference']==3
    revised=query.replace("'R'","'D'")
    narrowed=dict(native(revised,'v n',[[94.,12]]),code=revised)
    for other in [narrowed,dict(narrowed,code=query),dict(later,inputs=['t3'])]:
        assert not artifacts.comparisons({'t0':base,'t1':other})
    assert 'game_type=R' in artifacts.display('t0',dict(base,inputs=[]),1000)


@pytest.mark.parametrize('scale,unit',[(1,'fraction'),(100,'%')])
def test_threshold_share_uses_conditional_denominator_and_exact_signed_points(scale,unit):
    subset="COUNT_IF(automatic=false AND balls>=2)"
    base="COUNT_IF(automatic=false)"
    statement=f"""SELECT game_year,{subset} AS high,{base} AS eligible,
        {'1.0' if scale==1 else scale}*{subset}/NULLIF({base},0) AS rate
        FROM pitches WHERE game_type='R' GROUP BY 1"""
    samples=[(2021,5,17),(2022,2,9)]
    tab=native(statement,'game_year high eligible rate',
               [[year,k,n,scale*k/n] for year,k,n in samples],(2021,2022))
    series,=comparison.checked('t0',tab)
    group,=series['groups']
    assert series['value_unit']==unit and series['difference_unit']=='percentage points'
    assert series['fixed_scope']=={'game_type':'R'} and series['years']==[2021,2022]
    expected=float(100*(Fraction(2,9)-Fraction(5,17)))
    assert group['second_minus_first']==expected<0 and group['higher']=='first'
    assert 'Δ -' in group['renders'] and ' pp' in group['renders']
    selector=dict(kind='chart',display='lines',ref='t0',metrics=['rate'])
    item,=views(request(tab),selector)
    assert item['spec']['metrics'][0]['unit']==unit
    tab['rows'][0]=[2021,18,17,18*scale/17]
    assert not comparison.checked('t0',tab)
    assert not views(request(tab),selector)


def test_credit_roles_and_ordinal_positions_do_not_compete_as_values():
    query='SELECT role, team, SUM(strikeouts) AS k FROM team_seasons GROUP BY 1,2'
    tree=sql_tools.compile_query(query,'parquet',{'team_seasons'})[2]
    tab=dict(source='parquet',years=[2021],version=sql_tools.display_bindings(tree),
             columns=['role','team','k'],rows=[[role,team,k] for role in ('batter','pitcher')
                                                for team,k in [('AA',18),('BB',12)]])
    assert not artifacts.comparisons({'t0':tab})
    series,=comparison.checked('t0',tab)
    assert {g['fixed']['role'] for g in series['groups']}=={'batter','pitcher'}
    rows=dict(columns=['standing','runs'],rows=[[1,12],[2,10]],version=dict(rank_columns=['standing']))
    aid,=artifacts.comparisons({'t0':rows})
    assert aid['column']=='runs'


@pytest.mark.parametrize('multiplier',[1,100])
def test_credited_rates_require_a_proven_population_and_matching_filters(multiplier):
    def checked(denominator,second,filtering=''):
        factor='100*' if multiplier==100 else ''
        num=f'SUM(hits) {filtering}'
        den=f'SUM({denominator})'
        query=f"""SELECT team,{num} AS first,{den} AS second,
                  {factor}{num}/NULLIF({den},0) AS rate FROM team_seasons
                  WHERE role='batter' GROUP BY team"""
        tree=sql_tools.compile_query(query,'parquet',{'team_seasons'})[2]
        tab=dict(source='parquet',years=[2021],version=sql_tools.display_bindings(tree),
                 columns=['team','first','second','rate'],rows=[['BOS',2,8,multiplier/4],
                                                              ['CWS',3,second,3*multiplier/second]])
        return comparison.checked('t0',tab)
    rate,=checked('at_bats',12)
    assert rate['difference_unit']=='percentage points'
    assert rate['groups'][0]['higher']=='tie'
    assert not checked('at_bats',2)
    for unmatched in [checked('walks',2),checked('at_bats',12,"FILTER (WHERE game_type='R')")]:
        assert not any(s['difference_unit']=='percentage points' for s in unmatched)


@pytest.mark.parametrize('stmt,reason,inspect',[
    ('SELECT SUM(hits) FROM team_seasons','batter and pitcher',True),
    ('SELECT SUM(outs)/NULLIF(SUM(pa),0) AS value FROM logs','crosses pitching',True),
    ('SELECT SUM(runs) FROM logs','equal scores',True),
    ('SELECT SUM(l.outs) FROM pitches p JOIN logs l ON l.player_id=p.pitcher','multiply',True),
    ('SELECT AVG(delta_run_exp) FROM pitches','adverse',False),
    ("SELECT AVG(hits/NULLIF(at_bats,0)) FROM player_seasons WHERE role='batter'",'each defined row',False),
    ("SELECT RANK() OVER(ORDER BY ROUND(release_speed,1), pitcher) FROM pitches",'rounded values',False),
])
def test_method_checks_separate_actionable_review_from_non_blocking_advice(stmt,reason,inspect):
    tree=sql_tools.compile_query(stmt,'parquet',sql_tools.BASES)[2]
    version={}
    populations.inspect(tree,dict(rows=[]),version)
    assert reason in ' '.join(version['population_checks'])
    assert bool(version.get('review_calculation'))==inspect


@pytest.mark.parametrize('mixed',[False,True])
def test_independent_correction_can_replace_bad_operand_in_one_assessment(desk,mixed):
    work=workbench(desk)
    run=work.run
    sql(work,'SELECT COUNT(*) AS n FROM pitches')
    sql(work,'SELECT COUNT(DISTINCT pitcher) AS players FROM pitches')
    answer.assess(work.question,[],ProductVerdict(findings={'o0':['t0','t1']}),run)
    sql(work,'SELECT COUNT(release_speed) AS n FROM pitches')
    refs=['t2','t0'] if mixed else ['t2']
    verdict=ProductVerdict(findings={'o0':refs},notes=[
        dict(outcome='o0',ref='t0',status='incorrect',summary='Wrong sample denominator.'),
        dict(outcome='o0',ref='t2',status='supported',summary='The measured denominator is now correct.')])
    material=answer.assess(work.question,[],verdict,run)
    assert material.refs==['t1','t2']
    assert run.task.status==('partial' if mixed else 'supported')
    assert set(run.memory['analytical_focus']['usage'])=={'t1','t2'}
    assert run.memory['native_tables']['t2']['rows']==[[6]]
    assert len(run.tables)==3 and len(run.task.assessments)==2
