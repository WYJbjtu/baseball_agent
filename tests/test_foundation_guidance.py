"""Schema-bound guidance and native measurements; no installed data or Wiki needed."""
from itertools import combinations

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import (artifacts, awareness, knowledge_query, knowledge_runtime,
                       product, sql_tools)
from test_presentation import native, request, views
from test_research_desk import desk
from test_workbench_lineage import sql, workbench


LEGACY = {'game_pk','pitcher','batter','inning','pitch_type','description','events',
          'balls','strikes','launch_angle','plate_x','plate_z','release_speed'}
RICH = LEGACY | {'batting_team','pitching_team','at_bat_number','pitch_number','sequence_ok',
                 'automatic','on_1b','on_2b','on_3b','outs_when_up','bat_score','fld_score',
                 'bb_type','launch_speed_angle','delta_run_exp','delta_home_win_exp',
                 'pfx_x','pfx_z','spin_axis','bat_speed','swing_length','fielder_2'}


def test_affordances_require_the_relevant_inputs_not_a_source_name():
    narrow=awareness.affordances(LEGACY)
    for proxy in ('count-conditioned','inning-ordered','angle-based','role from entry'):
        assert proxy in narrow['proxy']
    rich=awareness.affordances(RICH)
    for field in ('movement','bat speed','score context','base-out state','club binding','exact pitch order'):
        assert field in narrow['other_source'] and field not in rich['other_source']
    for field in ('catcher-view movement (ft)','spin axis','bat speed','automatic decisions','catcher IDs'):
        assert field in rich['direct']
    for field in ('RISP','base-out state','PA-ordered','sequences','sequence_ok','game sides','barrels'):
        assert field in rich['derive']
    assert 'proxy' not in rich
    assert 'verified starts' in rich['other_source'] and 'credited outs' in rich['other_source']
    # A PA order without a pitch number can rank meetings but not adjacent throws.
    partial=awareness.affordances(RICH-{'pitch_number','outs_when_up','fld_score'})
    assert 'PA-ordered' in partial['derive'] and 'exact pitch order' in partial['other_source']
    assert 'RISP' in partial['derive'] and 'base-out state' in partial['other_source']
    assert 'score context' in partial['other_source']
    assert 'other_source' not in awareness.affordances(RICH | {'is_starter','outs'})


def test_coverage_checks_follow_actual_fields_and_years():
    legacy=awareness.coverage_checks('parquet',[2016,2021],LEGACY)
    assert '2017' in legacy and '2020' in legacy and '2026' not in legacy
    assert 'sequence_ok' not in legacy and 'bat tracking' not in legacy and 'schema_days' not in legacy
    rich=awareness.coverage_checks('parquet',[2026],RICH | {'api_break_x_arm'})
    for cue in ('schema_days','non_null','sequence_ok','completed','decisions','bat tracking','api_break','2026'):
        assert cue in rich
    assert '2026' not in awareness.coverage_checks('postgres',[2026],{'pfx_x','pfx_z'})


@pytest.mark.parametrize('query,method,terms',[
    ('single pitch','grain',('individual pitches','keys','automatic decisions','doubleheaders')),
    ('plate_appearances','terminal',('completed','pitcher_count','last observed','truncated_pa')),
    ('previous_pitch_type','sequence',('sequence_ok','1..N','automatic','Without order')),
    ('pitcher_order','appearances',('observed_order','Retrosheet','game_pk + player_id','not verified starts')),
    ('n_thruorder_pitcher','matchups',('at_bat_number','Without PA order')),
    ('得点圈','situation',('on_2b','on_3b','outs_when_up','first_*','post_*')),
    ('barrels','contact',('launch_speed_angle','bb_type','6 barrel','proxy')),
    ('pfx_z','movement',('feet','catcher','circular','not plate_x')),
    ('挥棒速度','tracking',('bat_speed','75 mph','top 90%')),
    ('delta_home_win_exp','expectancy',('pitch change','across a PA')),
    ('fielder_2','defense',('catcher ID','not documented park feet')),
    ('pitcher_days_since_prev_game','rest',('full days off','December 31','June 30')),
])
def test_on_demand_methods_keep_grain_units_and_fallbacks(monkeypatch,query,method,terms):
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED','1')
    run=product.Limits().run()
    hints=knowledge_runtime.analytical_hints(query,run,'analytics',detail=True)
    hit,=[h for h in hints if h['ref'].startswith('playbook:'+method+':')]
    assert all(term in hit['guidance'] for term in terms)
    assert not run.passages and not run.tables


def test_structural_hints_and_pairwise_projection_budgets():
    edition,rows=knowledge_query.playbook()
    for field,method in [('pfx_x','movement'),('bat_speed','tracking'),('sequence_ok','sequence'),
                         ('delta_run_exp','expectancy'),('outs_when_up','situation')]:
        assert knowledge_query.methods('',field_sets=[{field}])[1][0]['id']==method
    assert not knowledge_query.methods('',field_sets=[{'on_2b'},{'on_3b'}])[1]
    for section,limit in [('direction',600),('method',2000),('check',800),('meaning',650)]:
        cards=[dict(ref='playbook:'+r['id']+':'+edition.split(':')[-1],title=r['title'],guidance=r[section]) for r in rows]
        assert max(artifacts.size(pair) for pair in combinations(cards,2))<limit


def test_movement_cards_bind_axes_and_per_component_samples_not_aliases(desk):
    path=desk/'mlb_statcast_2021.parquet'
    pitches=pq.read_table(path).slice(0,4)
    pitches=pitches.append_column('pfx_x',pa.array([-.5,-.75,None,-.25]))
    pitches=pitches.append_column('pfx_z',pa.array([1.,1.5,.25,None]))
    pq.write_table(pitches,path)
    work=workbench(desk)
    assert 'pfx_x' not in sql_tools.schema('parquet',[2021],work)
    staged=pitches.replace_schema_metadata(dict(foundation='savant-1',relation='pitches',partition='a'*64))
    pq.write_table(staged,path)
    with pytest.raises(ValueError,match='incompatible foundation'):
        sql_tools.schema('parquet',[2021],workbench(desk))
    from test_foundation import observation, store_day
    from ballagent import foundation
    store_day(desk,[observation(i,pitcher=101,pitch_type=kind,pfx_x=x,pfx_z=z)
        for i,(kind,x,z) in enumerate(zip(pitches['pitch_type'].to_pylist(),pitches['pfx_x'].to_pylist(),pitches['pfx_z'].to_pylist()),1)])
    foundation.build(desk/'raw',desk/'edition',[2021]);work=workbench(desk/'edition')
    query='''SELECT pitcher, AVG(pfx_x) AS vertical, COUNT(pfx_x) AS nx,
        AVG(pfx_z) FILTER (WHERE pitch_type='FF') AS z,
        COUNT(pfx_z) FILTER (WHERE pitch_type='FF') AS nz, COUNT(pfx_z) AS all_z,
        COUNT(*) AS pitches FROM pitches GROUP BY pitcher'''
    result=sql(work,query)
    assert result['rows']==[[101,-.5,3,1.25,2,3,4]]
    tab=work.run.tables['t0']
    card=dict(kind='players',ref='t0')
    item,=views(request(tab),card | {'metrics':['vertical',dict(column='z',n='all_z')]})
    x,z=item['records']['t0:0']['metrics'].values()
    assert (x['unit'],x['n'],x['sampleColumn'])==('ft',3,'nx') and 'horizontal' in x['label']
    assert (z['unit'],z['n'],z['sampleColumn'])==('ft',2,'nz') and 'vertical' in z['label'] and 'FF' in z['label']
    assert not views(request(tab),card | {'metrics':[dict(column='vertical',unit='in')]})
    assert not views(request(tab),dict(kind='locations',ref='t0'))
    # Measurements remain usable even when the display needs a different input.
    raw=sql(work,'SELECT pitcher,pfx_x FROM pitches ORDER BY at_bat_number')
    assert raw['rows']==[[101,-.5],[101,-.75],[101,None],[101,-.25]]
    assert not views(request(work.run.tables['t1']),dict(kind='locations',ref='t0'))
    child=sql(work,'SELECT pitcher,AVG(pfx_x) AS x,COUNT(pfx_x) AS nx FROM t1 GROUP BY pitcher','artifacts')
    assert child['rows']==[[101,-.5,3]] and work.run.tables[child['ref']]['inputs']==['t1']


def test_projected_pitch_splits_keep_native_names_and_missing_groups():
    query='''SELECT pitcher, previous_pitch_type AS prior, AVG(release_extension) AS reach,
        COUNT(release_extension) AS n FROM pitches GROUP BY 1,2'''
    tab=native(query,'pitcher prior reach n',[[123456,'FF',6.5,8],[123456,None,6.,7]])
    card,=views(request(tab),dict(kind='players',ref='t0'))
    a,b=card['records'].values()
    assert a['filters']=='previous pitch type: FF' and b['filters']=='previous pitch type: unknown'
    assert a['metrics']['m0']['unit']=='ft' and a['metrics']['m0']['n']==8


def test_spin_axis_records_linear_statistic_but_not_a_linear_trend():
    query='''SELECT pitcher, EXTRACT(YEAR FROM game_date) AS season,
        AVG(spin_axis) AS angle, COUNT(spin_axis) AS n, AVG(arm_angle) AS arm
        FROM pitches GROUP BY 1,2'''
    tab=native(query,'pitcher season angle n arm',[[123456,2024,359.,9,40.],[123456,2025,1.,8,39.]],(2024,2025))
    trend=dict(kind='trend',ref='t0')
    card,=views(request(tab),dict(kind='players',ref='t0'))
    angle=card['records']['t0:0']['metrics']['m0']
    assert angle['unit']=='°' and angle['n']==9 and 'linear' in angle['label'] and '360°' in angle['label']
    assert not views(request(tab),trend | {'metrics':['angle']})
    assert views(request(tab),trend | {'metrics':['arm']})


def test_native_swing_units_do_not_transfer_to_transforms_or_uncertain_scales():
    query='''SELECT batter, AVG(bat_speed) AS v, COUNT(bat_speed) AS nv,
        AVG(swing_length) AS l, COUNT(swing_length) AS nl, AVG(attack_angle) AS angle,
        AVG(pfx_x*12) AS converted, AVG(api_break_x_arm) AS arm, AVG(miss_distance) AS gap
        FROM pitches GROUP BY batter'''
    tree=sql_tools.compile_query(query,'parquet',{'pitches'})[2]
    binding=sql_tools.display_bindings(tree)
    assert binding['units']=={'v':'mph','l':'ft','angle':'°'}
    assert binding['samples']['v']==['nv'] and binding['samples']['l']==['nl']
    assert binding['samples']['angle']==[]
