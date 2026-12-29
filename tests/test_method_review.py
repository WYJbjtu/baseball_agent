"""Offline comparisons with authored methods and invented groups."""
from fractions import Fraction

import pytest

from ballagent import (artifacts, comparison, knowledge_runtime, lab, lineups,
                       populations, presentation, product, prompts, sql_tools)
from ballagent.domain import ProductVerdict, Understanding
from test_foundation import desk as workbench
from test_mart_dictionary import indexed, physical
from test_mart_sql import mart
from test_presentation import native, request, views
from test_research_desk import desk


def method(sql, rows):
    tree=sql_tools.compile_query(sql,'parquet',sql_tools.BASES)[2]
    tab=dict(code=sql,source='parquet',years=[2018,2019],inputs=[],version=sql_tools.display_bindings(tree),
             columns=[e.alias_or_name for e in tree.expressions],rows=rows)
    populations.inspect(tree,tab,tab['version'])
    return tab


@pytest.mark.parametrize('factor',[1,100])
def test_opportunity_rate_has_one_direction_and_scale_even_with_reversed_row_order(factor):
    misses="COUNT_IF(description IN ('swinging_strike','swinging_strike_blocked'))"
    eligible="COUNT_IF(description IN ('foul','swinging_strike','swinging_strike_blocked','hit_into_play','foul_tip'))"
    def result(base):
        sql=f"""SELECT game_year, {misses} AS events_seen, {base} AS attempts,
               {factor}.0*{misses}/NULLIF({base},0) AS measured FROM pitches
               WHERE game_type='R' GROUP BY game_year ORDER BY game_year DESC LIMIT 2"""
        return method(sql,[[2019,1,5,factor/5],[2018,2,7,2*factor/7]])
    t=result(eligible)
    checked,=comparison.checked('t0',t)
    pair,=checked['groups']
    assert pair['higher_key']==2018 and pair['lower_key']==2019
    assert pair['second_minus_first']==float(100*(Fraction(1,5)-Fraction(2,7)))<0
    assert checked['difference_unit']=='percentage points'
    assert 'LIMIT 2' in checked['selection']
    assert 'foul_tip' in checked['definitions']['attempts']
    aid,=[item for item in artifacts.comparisons({'t0':t}) if item['column']=='measured']
    assert aid['ordered_rows']==[1,0] and aid['higher_value_row']==1
    assert aid['second_minus_first']==pair['second_minus_first']
    assert aid['difference_unit']==checked['difference_unit']
    assert 'row1_minus_row0' not in aid
    unrelated=result("COUNT_IF(description IN ('foul','swinging_strike'))")
    assert not any(item['value_unit'] in ('fraction','%') for item in comparison.checked('t0',unrelated))
    per_row=result('COUNT(*)')
    assert 'every retained row' in str(per_row['version']['population_checks'])
    t['rows'][0][2]=0
    assert not comparison.checked('t0',t)
    assert not any(item['column']=='measured' for item in artifacts.comparisons({'t0':t}))


def test_separate_distributions_and_joint_groups_do_not_supply_a_flat_ranking():
    t=native('SELECT pitch_type, count(*) AS n FROM pitches GROUP BY 1','pitch_type n',[['FF',7],['SI',4]])
    z=native('SELECT zone, count(*) AS n FROM pitches GROUP BY 1','zone n',[[1,7],[4,4]])
    j=native('SELECT pitch_type, zone, count(*) AS n FROM pitches GROUP BY 1,2',
             'pitch_type zone n',[['FF',1,5],['FF',4,2],['SI',1,2],['SI',4,2]])
    run=product.Limits().run()
    run.tables={f't{i}':dict(v,inputs=[],code='native') for i,v in enumerate((t,z,j))}
    def projection(*refs):
        packet=[artifacts.preview(ref,run.tables[ref]) for ref in refs]
        return comparison.enrich(run,'judge',packet,16000)[0]
    a,b=projection('t0','t1')
    assert 'Separate marginal' in a['scope_check'] and 't1' in a['scope_check']
    assert 'hypothesis' in a['scope_check'] and 'small samples' in a['scope_check']
    assert all('scope_check' not in v for v in projection('t0','t1','t2'))
    run.tables['t2']['local_only']=True
    assert 'scope_check' in projection('t0','t1','t2')[0]
    run.tables['t1']['local_only']=True
    assert 'scope_check' not in projection('t0','t1')[0]
    assert all('descending_row_groups' not in item for item in artifacts.comparisons({'t2':j}))
    axes=comparison.checked('t2',j)
    assert {serie['varying'] for serie in axes}=={'pitch_type','zone'}
    assert all(len(point['fixed'])==1 for serie in axes for point in serie['groups'])


def test_curated_components_reach_arithmetic_chart_player_and_proposed_order():
    sql="""SELECT player_id, SUM(pa) AS opportunities, SUM(walks) AS taken,
                  SUM(walks)/NULLIF(SUM(pa),0) AS rate
           FROM player_batting_seasons WHERE game_type='R' GROUP BY player_id"""
    rows=[[700001+i,50,5+i,(5+i)/50] for i in range(9)]
    t=method(sql,rows)
    t['version']['relations']=['player_batting_seasons']
    t['labels']={str(row[0]):f'Person {i}' for i,row in enumerate(rows)}
    run=request(t)
    assert artifacts.preview('t0',t,method=True)['runtime_filter']=={'player_batting_seasons.season IN':[2018,2019]}
    series,=comparison.checked('t0',t)
    assert series['credit_role']=='batter' and series['value_unit']=='fraction'
    assert series['components']['rate']['denominator']=='opportunities'
    assert series['groups'][0]['operands'][-1]['descending_rank']==1
    selectors=list(lineups.proposals('t0',t,{'lineup'}))
    choice,=[s for s in selectors if s['kind']=='lineup']
    assert choice['metrics']==['rate']
    player=dict(kind='players',ref='t0',metrics=['rate'],rows=[0])
    chart=dict(kind='chart',ref='t0',metrics=['rate'],display='bars')
    order,=views(run,choice)
    assert len(order['records'])==9
    card,=views(run,player)
    assert card['records']['t0:0']['role']=='batter'
    bars,=views(run,chart)
    assert bars['records']['t0:0']['values'][0]['counts']['denominator']==50
    for replacement in ([700001,0,0,None],[700001,5,8,1.6]):
        bad=method(sql,[replacement,*rows[1:]])
        assert not views(request(bad),choice)
    # A score as a runner does not establish batting participation.
    runners=method('SELECT player_id, SUM(runs) AS pa FROM player_batting_seasons GROUP BY 1',
                   [[r[0],1] for r in rows])
    assert not list(lineups.proposals('t0',runners,{'lineup'}))


def test_batting_strikeouts_cannot_substitute_for_pitching_strikeouts():
    def team(col):
        return method(f"""SELECT team, SUM({col}) AS k, SUM(outs) AS n,
                 27*SUM({col}) / NULLIF(SUM(outs),0) AS per_nine
                 FROM club_seasons GROUP BY team""",[['AA',6,18,9.],['BB',5,27,5.]])
    checked,=comparison.checked('t0',team('pitching_strikeouts'))
    assert checked['value_unit']=='K / 9 IP' and checked['groups'][0]['second_minus_first']==-4
    assert not any('per_nine' in s['chart_metrics'] for s in comparison.checked('t0',team('strikeouts')))


def test_actual_mart_average_prompts_definition_behind_alias_and_preserves_scope(physical,indexed,monkeypatch):
    work=workbench(physical)
    run=work.run
    run.task.question='What does this estimate show?'
    sql="SELECT team, AVG(obp) AS opaque FROM player_batting_seasons GROUP BY 1"
    result=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],sql=sql),work,{})
    tab=run.tables[result['ref']]
    assert 'equal weight' in str(result['population_checks']) and 'pooled rate' in str(result['population_checks'])
    assert 'review_calculation' not in tab['version']
    ref=indexed.inspect('schema:player_batting_seasons:obp')['ref']
    for caller in ('judge','composer'):
        view=artifacts.preview('t0',tab,method=caller=='judge')
        notes=knowledge_runtime.baseball_hints(run,caller,views=[view])
        definition,=[row for row in notes if row['ref']==ref]
        assert 'nullif(ab + walks + hbp + sf, 0)' in definition['guidance']
        projected=prompts.Prompts(run,work,{}).project(caller,dict(analysis_tables=[view]),ProductVerdict)
        assert definition in projected['knowledge_guidance_not_evidence']
        assert ref not in str(knowledge_runtime.baseball_hints(run,caller,views=[dict(view,access='private')]))
    monkeypatch.setenv('BASEBALL_PRODUCT_PROCESSING','common')
    assert ref not in str(knowledge_runtime.baseball_hints(run,'judge',views=[view]))


def test_delegated_choice_retrieves_role_tradeoffs_without_authorizing_facts(physical,indexed):
    run=product.Limits().run()
    run.task.question='What would you change?'
    run.task.understanding=Understanding(intent='Consider alternatives',outcome='Explain choice',depth='Evaluate',
                                       delegated='Compare bench versatility and opportunity cost')
    data=prompts.Prompts(run,None,{}).project('judge',{},ProductVerdict)
    assert 'strategy:role-cost@' in str(data['knowledge_guidance_not_evidence'])
    assert not run.tables and not run.passages and not run.task.requirements


def test_isolated_mart_query_one_bound_player_and_nine_unresolved_identities(physical):
    work=workbench(physical)
    pooled=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],
            sql="""SELECT player_id, SUM(pa) AS chances FROM player_batting_seasons
                   WHERE team='ATH' AND game_type='R' GROUP BY 1 HAVING SUM(pa)>0"""),work,{})
    assert len(pooled['rows'])==2 and 'pool unrelated players' in str(pooled['population_checks'])
    sql="""SELECT team,player_id,retro_id,SUM(pa) AS chances, SUM(walks) AS successful,
                  SUM(walks)/NULLIF(SUM(pa),0) AS share
           FROM player_batting_seasons WHERE team='ATH' AND game_type='R'
           GROUP BY 1,2,3 HAVING SUM(pa)>0 ORDER BY player_id NULLS LAST"""
    result=lab.tool(lab.Action(tool='execute_sql',source='parquet',years=[2018],sql=sql),work,{})
    table=work.run.tables[result['ref']]
    assert not table.get('local_only') and len(table['rows'])==10
    assert 'pool unrelated players' not in str(result['population_checks'])
    run=request(table)
    assert not any(s['kind']=='lineup' for s in presentation.selectors(run))
    card,=views(run,dict(kind='players',ref='t0',rows=[0],metrics=['share']))
    assert card['records']['t0:0']['metrics']['m0']['value']==.25
    bars,=views(run,dict(kind='chart',display='bars',ref='t0',metrics=['share']))
    shares=[r['values'][0] for r in bars['records'].values()]
    assert sum(s['counts']['numerator'] for s in shares)==18
    assert sum(s['counts']['denominator'] for s in shares)==74
