"""SQL → retained table → checked statistical selector → delivery receipt."""
import json

import pytest

from ballagent import foundation, presentation, visual_delivery
from test_foundation import desk, observation, store_day
from test_player_profiles import pair
from test_presentation import native, request, views
from test_spatial import measure, work


def chart(display,*metrics,**options):
    return dict(kind='chart',ref='t0',display=display,metrics=list(metrics),**options)


def test_long_annual_comparison_and_explicit_delivery_scope(tmp_path):
    for year in range(2016,2022):
        rows=[observation(i,game_date=f'{year}-06-10',game_year=year,game_pk=year,pitch_type=kind,release_speed=speed)
              for i,(kind,speed) in enumerate([('FF',92.),('FF',94.),('SI',90.),('SI',None)],1)]
        store_day(tmp_path,rows)
    root=tmp_path/'edition';years=list(range(2016,2022))
    foundation.build(tmp_path/'raw',root,years)
    tab=measure(desk(root),"""SELECT game_year AS yr, pitch_type AS family,
        AVG(release_speed) AS v, COUNT(release_speed) AS n FROM pitches
        WHERE game_type='R' AND pitch_type IN ('FF','SI') GROUP BY 1,2 ORDER BY 1 DESC,2""",zone=None)
    run=request(tab);selector=chart('lines','v')
    assert selector in presentation.suggestions(run)[1]['compatible_selectors']
    q='Plot both series 2016 and 2021.'
    members=[dict(year=y,pitch_type=k,game_type='R') for y in (2016,2021) for k in ('SI','FF')]
    visual_delivery.record(run,q,[visual_delivery.VisualNeed(kind='trend',quote='Plot',members=members)])
    run.presentation=presentation.compile_views(run,json.dumps(selector),q)
    item,=run.presentation['items']
    assert item['spec']['metrics'][0]['unit']=='mph'
    assert views(run,chart('lines','v','unknown'))==[item]
    assert not views(run,chart('scatter','v','unknown'))
    assert len(item['records'])==12 and list(item['records'])[0]=='t0:10'
    for row in item['records'].values():
        assert row['values']==[dict(value=93.,n=2) if row['group']=='pitch type=FF' else dict(value=90.,n=1)]
    assert visual_delivery.delivered(run)=={'trend':1} and not visual_delivery.outstanding(run)
    run.task.visuals[0]['count']=2
    assert visual_delivery.delivered(run)=={'trend':2} and not visual_delivery.outstanding(run)
    run.presentation=presentation.compile_views(run,json.dumps(dict(selector,rows=[0,2,4,6,8,10])),q)
    assert visual_delivery.report(run)['missing']=={'trend':1}
    assert run.presentation['items'][0]['spec']['total']==12


@pytest.mark.parametrize('period',['game_year','YEAR(game_date)','EXTRACT(YEAR FROM game_date)'])
def test_calendar_cast_preserves_grouped_season_not_just_an_alias(period):
    t=native(f'''SELECT CAST({period} AS INTEGER) AS year,pitch_type,AVG(release_speed) AS speed,
        COUNT(release_speed) AS n FROM pitches GROUP BY {period},pitch_type''','year pitch_type speed n',
        [[y,k,92.,3] for y in (2021,2022) for k in ('FF','SI')],(2021,2022))
    assert chart('lines','speed') in presentation.selectors(request(t))


def test_explicit_mean_requires_checked_sample_and_conserves_projected_total():
    tab=native('''SELECT game_year,COUNT(*) AS rows_seen,COUNT(launch_speed) AS measured,
        SUM(launch_speed) AS total,SUM(launch_speed)/NULLIF(COUNT(launch_speed),0) AS speed
        FROM pitches GROUP BY game_year''','game_year rows_seen measured total speed',
        [[2021,20,2,180.,90.],[2022,8,0,None,None],[2023,36,3,288.,96.]],(2021,2022,2023))
    run=request(tab)
    selector=chart('lines','speed')
    assert presentation.selectors(run)[0]==selector
    item,=views(run,selector)
    m,=item['spec']['metrics']
    assert (m['unit'],m['quantity'],m['sample'])==('mph','avg:launch_speed','measured')
    assert [r['values'] for r in item['records'].values()]==[
        [dict(value=90.,n=2)],[dict(value=None,n=0)],[dict(value=96.,n=3)]]
    for i,j,wrong in [(0,2,20),(1,3,0),(2,3,300.),(2,4,99.)]:
        original=tab['rows'][i][j]
        tab['rows'][i][j]=wrong
        assert not views(run,selector)
        tab['rows'][i][j]=original


def test_explicit_mean_preserves_witness_aliases_in_grouped_projection():
    tab=native('''WITH means AS (SELECT game_year, COUNT(release_speed) AS n,
        SUM(release_speed) AS s, SUM(release_speed)/COUNT(release_speed) AS v FROM pitches GROUP BY 1)
        SELECT game_year,n AS measured,s AS total,v AS speed FROM means''',
        'game_year measured total speed',[[2021,1,88.,88.],[2022,2,180.,90.]],(2021,2022))
    item,=views(request(tab),chart('lines','speed'))
    m,=item['spec']['metrics']
    assert (m['sample'],m['sum_column'])==('measured','total')


@pytest.mark.parametrize('field,den,projected',[
    ('release_speed','*','*'),
    ('release_speed','launch_speed','launch_speed'),
    ('release_speed','release_speed','*'),
    ('DISTINCT release_speed','release_speed','release_speed'),
    ('release_speed','DISTINCT release_speed','DISTINCT release_speed'),
    ('spin_axis','spin_axis','spin_axis'),
    ('release_speed * 2','release_speed','release_speed'),
])
def test_explicit_mean_rejects_alias_only_or_mismatched_operands(field,den,projected):
    tab=native(f'''SELECT game_year,COUNT({projected}) AS n,
        SUM({field})/NULLIF(COUNT({den}),0) AS speed FROM pitches GROUP BY 1''',
        'game_year n speed',[[2021,2,88.],[2022,3,90.]],(2021,2022))
    assert not views(request(tab),chart('lines','speed'))


def test_wide_means_retain_independent_samples_and_do_not_merge_different_quantities(tmp_path):
    w=work(tmp_path,[dict(year=y,pitch_type=k,release_speed=v,launch_speed=e)
                     for y in (2021,2022) for k,v,e in [('FF',92.,None),('SI',88.,101.),('SI',90.,95.)]])
    sql="""SELECT YEAR(game_date) AS y,
        AVG(CASE WHEN pitch_type='FF' THEN release_speed END) AS a,
        COUNT(CASE WHEN pitch_type='FF' THEN release_speed END) AS na,
        AVG(release_speed) FILTER(WHERE pitch_type='SI') AS b,
        COUNT(release_speed) FILTER(WHERE pitch_type='SI') AS nb FROM pitches GROUP BY 1"""
    run=request(measure(w,sql,zone=None));selector=chart('lines','a','b')
    assert selector in presentation.selectors(run)
    item,=views(run,selector)
    assert [m['split'] for m in item['spec']['metrics']]==[dict(pitch_type='FF'),dict(pitch_type='SI')]
    assert item['records']['t0:0']['values']==[dict(value=92.,n=1),dict(value=89.,n=2)]
    other=sql.replace('(release_speed) FILTER','(launch_speed) FILTER')
    assert not views(request(measure(w,other,zone=None)),selector)
    bad_n=sql.replace("'SI') AS nb","'FF') AS nb")
    assert not views(request(measure(w,bad_n,zone=None)),selector)


def test_wide_shares_bind_all_rows_and_false_count_comparisons_fail_closed():
    sql="""SELECT game_year,
        AVG(CASE WHEN pitch_type='FF' THEN 1 ELSE 0 END) AS ff,
        AVG(CASE WHEN pitch_type='SI' THEN 1 ELSE 0 END) AS si,
        COUNT(*) AS n FROM pitches GROUP BY 1"""
    tab=native(sql,'game_year ff si n',[[2021,.25,.50,4],[2022,.50,.25,8]],(2021,2022))
    run=request(tab);selector=chart('lines','ff','si')
    assert selector in presentation.selectors(run)
    item,=views(run,selector)
    assert item['records']['t0:0']['values']==[dict(value=.25,n=4),dict(value=.5,n=4)]
    # Same split key and plausible column names cannot turn different count
    # operands into comparable series, or mark one as another's sample.
    for operand in ('DISTINCT game_pk','release_speed',"CASE WHEN stand='R' THEN 1 END"):
        stmt=f"""SELECT game_year,COUNT(*) FILTER(WHERE pitch_type='FF') AS ff,
                 COUNT({operand}) FILTER(WHERE pitch_type='SI') AS si FROM pitches GROUP BY 1"""
        t=native(stmt,'game_year ff si',[[2021,7,4],[2022,9,8]],(2021,2022))
        assert not views(request(t),selector)


def shares(a,b,den,scale='1.0'):
    sql=f"""SELECT game_year, {a} AS ca, {b} AS cb, {den} AS n,
        {a} * 1.0 / NULLIF({den},0) AS x, {b} * {scale} / NULLIF({den},0) AS y
        FROM pitches WHERE game_type='R' GROUP BY 1"""
    return native(sql,'game_year ca cb n x y',[[2018,3,1,4,.75,.25],[2019,3,2,5,.60,.40]],(2018,2019))


@pytest.mark.parametrize('a,b,den',[
    ("COUNT_IF(stand='L' AND automatic=false)", "COUNT_IF(automatic=false AND stand='R')",
     'COUNT_IF(stand IS NOT NULL AND automatic=false)'),
    ("COUNT(*) FILTER(WHERE stand='L')", "SUM(CASE WHEN stand='R' THEN 1 ELSE 0 END)",'COUNT(stand)'),
    ("COUNT_IF(stand='L')", "COUNT_IF(stand='R')",'COUNT(*)'),
])
def test_common_denominator_shares_offer_one_scoped_plot_with_counts(a,b,den):
    run=request(shares(a,b,den))
    q='Plot both series together.'
    visual_delivery.record(run,q,[visual_delivery.VisualNeed(kind='trend',quote='Plot',
        members=[dict(year=y,stand=k) for k in ('L','R') for y in (2018,2019)])])
    selector=chart('lines','x','y')
    assert presentation.selectors(run)[0]==selector
    run.presentation=presentation.compile_views(run,json.dumps(selector),q)
    item,=run.presentation['items']
    assert not visual_delivery.outstanding(run)
    assert [m['split'] for m in item['spec']['metrics']]==[dict(stand='L'),dict(stand='R')]
    assert all(m['unit']=='fraction' for m in item['spec']['metrics'])
    assert item['records']['t0:0']['values']==[
        dict(value=.75,counts=dict(numerator=3,denominator=4,columns=['ca','n'])),
        dict(value=.25,counts=dict(numerator=1,denominator=4,columns=['cb','n']))]
    same=dict(kind='trend',ref='t0',metrics=[dict(column='x'),'y'])
    assert views(run,same)==[item]
    assert not views(run,dict(same,role='pitcher'),dict(same,metrics=['x',dict(column='y',unit='%')]))
    run.task.visuals[0]['members'][0]['stand']='S'
    assert visual_delivery.outstanding(run)


def test_share_chart_requires_equivalent_filters_scales_and_valid_arithmetic():
    sel=chart('lines','x','y')
    a,b="COUNT_IF(stand='L')","COUNT_IF(stand='R')"
    for tab in [shares(a,b,'COUNT(*)','100.0'),shares(a,b,'COUNT(pitch_type)'),
                shares(a,"COUNT_IF(p_throws='R')",'COUNT(*)'),
                shares(a,"COUNT_IF(stand='R' OR stand IS NULL)",'COUNT(*)'),
                shares(a,"COUNT_IF(stand='R' AND automatic=false)",'COUNT(*)'),
                shares(a,"COUNT(*) FILTER(WHERE NOT stand='L')",'COUNT(*)')]:
        assert not views(request(tab),sel)
    for value in [[2018,5,1,4,1.25,.25],[2018,2,1,4,.75,.25],[2018,3,None,4,.75,.25]]:
        tab=shares(a,b,'COUNT(*)')
        tab['rows'][0]=value
        assert not views(request(tab),sel)


def test_derived_team_totals_ratio_and_scope(tmp_path):
    rows=[observation(i,inning_topbot=side,events=outcome) for i,(side,outcome) in enumerate([
        ('Top','strikeout'),('Top','single'),('Bot','walk')],1)]
    store_day(tmp_path,rows);root=tmp_path/'edition';foundation.build(tmp_path/'raw',root,[2021])
    tab=measure(desk(root),"""SELECT team,SUM(strikeouts) AS k,SUM(completed_pa) AS n,
        SUM(strikeouts)/NULLIF(SUM(completed_pa),0) AS share
        FROM team_seasons WHERE role='batter' AND game_type='R' GROUP BY team HAVING SUM(completed_pa)>0 ORDER BY team""",zone=None)
    run=request(tab);selector=chart('bars','share')
    assert selector in presentation.selectors(run)
    item,=views(run,selector)
    assert item['spec']['grain']=='team_seasons'
    assert item['records']['t0:1']==dict(group='team=VIS',year=2021,values=[dict(value=.5,
        counts=dict(numerator=1,denominator=2,columns=['k','n']))])
    assert not views(run,dict(selector,display='lines'))


def test_scatter_uses_paired_group_rows_not_binned_plate_locations():
    t=native('SELECT stand,AVG(release_speed) AS v,COUNT(release_speed) AS nv,AVG(release_spin_rate) AS s,COUNT(release_spin_rate) AS ns FROM pitches GROUP BY stand',
             'stand v nv s ns',[['L',91.1,214,2250.,213],['R',92.4,200,2211.,199]],(2021,2023))
    run=request(t);selector=chart('scatter','v','s')
    assert selector in presentation.selectors(run)
    run.presentation=presentation.compile_views(run,json.dumps(selector),'')
    item,=run.presentation['items']
    assert [m['unit'] for m in item['spec']['metrics']]==['mph','rpm']
    assert item['records']['t0:0']==dict(group='stand=L',year=None,values=[dict(value=91.1,n=214),dict(value=2250.,n=213)])
    assert visual_delivery.delivered(run)=={'relationship':1}
    assert visual_delivery.missing({'chart':1,'locations':1},visual_delivery.delivered(run))=={'locations':1}
    t['rows'][0][1:3]=[None,0]
    assert not views(run,selector)


def test_ranking_preserves_positions_and_ties_and_discloses_subset():
    tab=native('''WITH a AS (SELECT pitcher,AVG(release_speed) AS v,COUNT(release_speed) AS n FROM pitches GROUP BY pitcher)
        SELECT *,DENSE_RANK() OVER (ORDER BY v DESC) AS pos FROM a''',
        'pitcher v n pos',[[100001+i,99.-i//2,50,i//2+1] for i in range(124)])
    run=request(tab);selector=chart('bars','v',rows=list(range(20)))
    assert selector in presentation.selectors(run)
    item,=views(run,selector)
    assert item['spec']['total']==124
    assert item['records']['t0:18']['rank']==item['records']['t0:19']['rank']==10
    assert not views(run,dict(selector,rows=[0,0]),dict(selector,metrics=['pos']),dict(selector,rows=[1,99,124]))


def test_merged_single_season_sources_need_disjoint_years_and_same_method():
    sql='SELECT stand,AVG(release_speed) AS v,COUNT(release_speed) AS n FROM pitches GROUP BY stand'
    t=native(sql,'stand v n',[['L',91.,7],['R',92.,8]])|{'code':sql}
    other=t|dict(years=[2022],source='postgres')
    run=pair(t,other);selector=dict(kind='chart',refs=['t0','t1'],display='lines',metrics=['v'])
    assert selector in presentation.selectors(run)
    item,=views(run,selector)
    assert item['spec']['sources']==dict(t0='[1] t0 · parquet',t1='[2] t1 · postgres')
    other['years']=[2021];assert not views(run,selector)
    other.update(years=[2022],code=sql.replace('stand','p_throws'));assert not views(run,selector)
    other.update(code=sql,local_only=True);assert not views(run,selector)


def test_transparent_filter_and_repair_preserve_measure_and_selection():
    t=native("""WITH base AS (SELECT YEAR(game_date) AS yr, pitch_type,release_speed FROM pitches WHERE game_type='R')
        SELECT yr,pitch_type,AVG(release_speed) AS v,COUNT(release_speed) AS n FROM base GROUP BY 1,2""",
        'yr pitch_type v n',[[y,k,93.,10] for y in (2021,2022) for k in ('FF','SI')],(2021,2022))
    run=request(t);selector=chart('lines','v',after=1)
    assert chart('lines','v') in presentation.selectors(run) and views(run,selector)
    old=dict(kind='trend',ref='t0',metrics=['v'],after=1)
    errors=[]
    assert not presentation.compile_views(run,json.dumps(old),'',failures=errors)['items']
    assert errors[0]['checked_alternative']==selector
    assert presentation.same_component(old,selector)
    for change in [dict(rows=[0,1]),dict(metrics=['n']),dict(display='bars'),dict(after=2)]:
        assert not presentation.same_component(old,selector|change)
    assert not presentation.same_component(old|dict(metrics=[dict(column='v',unit='mph')]),selector)


@pytest.mark.parametrize('sql',[
    'SELECT 2021 AS year,COUNT(*) AS n FROM pitches GROUP BY 1',
    'SELECT stand AS pitcher,COUNT(*) AS n FROM pitches GROUP BY 1',
    'SELECT stand,COUNT(*) AS n FROM pitches GROUP BY stand,pitch_type',
    'SELECT stand,98 AS n,COUNT(*) AS rows_n FROM pitches GROUP BY 1',
    'SELECT stand,COUNT(*) AS n,COUNT(launch_speed) AS n FROM pitches GROUP BY 1',
])
def test_aliases_literals_and_hidden_splits_do_not_authorize_a_chart(sql):
    run=request(native(sql,'stand n',[['L',1],['R',2]]))
    assert not views(run,chart('bars','n'))


def test_no_composer_values_unauthorized_references_or_private_chart():
    t=native('SELECT stand,COUNT(*) AS n FROM pitches GROUP BY 1','stand n',[['L',1],['R',2]])
    selector=chart('bars','n');run=request(t)
    assert views(run,selector)
    for extra in [dict(label='new label'),dict(values=[5,6]),dict(metrics=[dict(column='n',unit='mph')]),dict(ref='t8')]:
        assert not views(run,selector|extra)
    for extra in [dict(source='python'),dict(local_only=True),dict(inputs=['t4'])]:
        assert not views(request(t|extra),selector)
    run.assessment.unreviewed=('t0',)
    assert not views(run,selector)


def test_zone_supplement_needs_native_pitch_counts():
    selector=chart('bars','total')
    def spec(field='zone',metric='COUNT(*)',rows=None,**options):
        tab=native(f'SELECT {field} AS cell, {metric} AS total FROM pitches GROUP BY 1',
                   'cell total',rows or [[3,23],[11,19],[None,5]])
        return views(request(tab),dict(selector,**options))[0]['spec']
    assert spec()['gameday_zones']==[3,11,None]
    assert 'gameday_zones' not in spec('inning')
    assert 'gameday_zones' not in spec(metric='COUNT(release_speed)')
    assert 'gameday_zones' not in spec(rows=[[3,12],[10,13]])
    assert "gameday_zones" not in spec(metric="COUNT(*) FILTER (WHERE stand='L')")
