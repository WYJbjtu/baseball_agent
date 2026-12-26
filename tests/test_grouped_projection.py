"""A window beside measured groups must not replace their grain or operands."""
import pytest

from ballagent import presentation, sql_tools
from test_presentation import native, request, views
from test_spatial import work, measure
from test_statistical_visuals import chart


ANNUAL = """WITH annual AS (
    SELECT EXTRACT(YEAR FROM game_date) AS season,
           AVG(release_speed) AS v, COUNT(release_speed) AS n
    FROM pitches WHERE game_type='R' AND pitch_type='FF'
    GROUP BY 1 HAVING COUNT(release_speed)>0
) """


@pytest.mark.parametrize('columns', ['season,v,n', '*', 'a.n AS sample,a.season AS yr,a.v AS speed'])
def test_measured_line_survives_projection_beside_a_change(tmp_path,columns):
    w=work(tmp_path,[dict(year=y,release_speed=v) for y,v in
           [(2021,88.),(2021,94.),(2021,None),(2022,93.),(2023,99.)]])
    query=ANNUAL+f"""SELECT {columns},v-LAG(v) OVER (ORDER BY season) AS delta
                    FROM annual AS a ORDER BY season LIMIT 2"""
    # When changing output names, use the actual output key for the selection.
    renamed=' AS yr' in columns
    if renamed:query=query.replace('FROM annual AS a ORDER BY season','FROM annual AS a ORDER BY yr')
    tab=measure(w,query,zone=None)
    assert not tab.get('local_only')
    v,n,y=('speed','sample','yr') if renamed else ('v','n','season')
    run=request(tab);selector=chart('lines',v)
    assert selector in presentation.selectors(run) and not views(run,chart('lines','delta'))
    assert 'delta' not in tab['version']['statistical']['metrics']
    assert tab['version']['statistical']['groups']=={y:'season'}
    item,=views(run,selector)
    assert list(item['records'].values())==[
        dict(group='',year=2021,values=[dict(value=91.,n=2)]),
        dict(group='',year=2022,values=[dict(value=93.,n=1)])]
    spec=item['spec']
    assert spec['metrics'][0]['sample']==n and spec['metrics'][0]['unit']=='mph'
    assert spec['scope']=={'game_type':'R','pitch_type':'FF'}
    assert spec['clauses']==["WHERE game_type = 'R' AND pitch_type = 'FF'",
                            'HAVING COUNT(release_speed) > 0','ORDER BY '+y+' NULLS LAST','LIMIT 2']


def test_projected_ratio_keeps_actual_renamed_operands_and_row_selection():
    source="""WITH grouped AS (
      SELECT stand, COUNT(release_speed) AS tracked, COUNT(*) AS n,
             COUNT(release_speed) / NULLIF(COUNT(*),0) AS fraction
      FROM pitches GROUP BY 1) """
    sql=source+'SELECT stand,tracked AS valid,n,fraction FROM grouped WHERE n>=3'
    tab=native(sql,'stand valid n fraction',[['L',2,4,.5],['R',3,3,1.]])
    selector=chart('bars','fraction')
    item,=views(request(tab),selector)
    assert item['spec']['clauses']==['WHERE n >= 3']
    assert item['records']['t0:0']['values']==[dict(value=.5,counts=dict(numerator=2,denominator=4,columns=['valid','n']))]
    tab['rows'][0][1]=1
    assert not views(request(tab),selector)
    short=native(source+'SELECT stand,n,fraction FROM grouped','stand n fraction',[['L',4,.5],['R',3,1.]])
    assert not views(request(short),selector)


@pytest.mark.parametrize('sql',[
    ANNUAL+'SELECT season,v FROM annual',
    ANNUAL+'SELECT season,n AS v,v AS n FROM annual',
    ANNUAL+'SELECT season,n,LAG(v) OVER (ORDER BY season) AS v FROM annual',
    ANNUAL+'SELECT season,v,MAX(n) OVER () AS n FROM annual',
    ANNUAL+'SELECT season,v,123 AS n FROM annual',
    ANNUAL+'SELECT season,v,n AS speed,n FROM annual',
    ANNUAL+'SELECT season AS pitcher,v,n FROM annual',
    ANNUAL+'SELECT season,v,n FROM annual AS renamed(n,v,season)',
    ANNUAL+'SELECT season,v,n FROM annual GROUP BY 1,2,3',
    ANNUAL+'SELECT DISTINCT season,v,n FROM annual',
    ANNUAL+'SELECT a.season,b.v,a.n FROM annual a JOIN annual b ON a.season=b.season',
    ANNUAL+'SELECT *,LAG(n) OVER (ORDER BY season) AS N FROM annual',
    ANNUAL+'SELECT *,LAG(n) OVER (ORDER BY season) AS previous FROM annual ORDER BY 4 LIMIT 2',
    ANNUAL+'SELECT *,LAG(n) OVER (ORDER BY season) AS previous FROM annual ORDER BY previous LIMIT 2',
    ANNUAL.replace('COUNT(release_speed)','COUNT(launch_speed)')+'SELECT season,v,n FROM annual',
    ANNUAL.replace('AS season,','AS season,stand,').replace('GROUP BY 1','GROUP BY 1,2')+
        'SELECT season,v,n FROM annual',
    ANNUAL.replace('GROUP BY 1','GROUP BY ROLLUP(1)')+'SELECT season,v,n FROM annual',
])
def test_no_grain_change_or_disguised_measure(sql):
    tree=sql_tools.compile_query(sql,'parquet',{'pitches'})[2]
    binding=sql_tools.display_bindings(tree).get('statistical',{})
    assert 'v' not in binding.get('metrics',{})


def test_position_filters_keep_only_direct_batting_measures_and_identities():
    stmt="""WITH totals AS (
        SELECT player_id,team,SUM(pa) AS total,SUM(hits) AS h
        FROM logs WHERE game_type='R' GROUP BY 1,2
    ), ordered AS (
        SELECT t.*,ROW_NUMBER() OVER (ORDER BY total DESC,player_id) AS seq FROM totals t
    ), chosen AS (
        SELECT * FROM ordered WHERE seq<=9
    ) SELECT player_id,team,total,h,seq,
       CASE WHEN total>0 THEN CAST(h AS DOUBLE)/total END AS fraction FROM chosen ORDER BY seq"""
    tree=sql_tools.compile_query(stmt,'parquet',{'logs'})[2]
    assert not sql_tools.private_result(tree,{})
    version=sql_tools.display_bindings(tree)
    assert version['identity_columns']=={'player_id':'player_id'}
    assert version['club_columns']=={'team':'team'}
    b=version['statistical']
    assert b['groups']=={'player_id':'player_id','team':'team'} and b['scope']=={'game_type':'R'}
    assert set(b['metrics'])=={'total','h'} and b['metrics']['total']['definition']=='SUM(pa)'
    assert 'SUM(pa) AS total' in b['clauses'] and 'WHERE seq <= 9' in b['clauses']
    assert any('ROW_NUMBER()' in c for c in b['clauses']) and not version.get('rank_columns')
    tab=dict(source='parquet',years=[2023],version=version,columns=['player_id','team','total','h','seq','fraction'],
             rows=[[900000+i,'COL',60-i,i,i,i/(60-i)] for i in range(1,10)])
    selector=dict(kind='lineup',mode='proposed',ref='t0',rows=list(reversed(range(9))),metrics=['total','h'])
    run=request(tab)
    item,=views(run,selector)
    assert item['records']['player:900009']['slot']==1
    assert [m['value'] for m in item['records']['player:900009']['measurement']['metrics'].values()]==[51,9]
    assert not views(run,selector|{'metrics':['fraction']},selector|{'metrics':['seq']})


def test_annual_chain_preserves_measured_denominator_and_skips_auxiliary_values(tmp_path):
    w=work(tmp_path,[dict(year=2022,release_speed=90.),dict(year=2023,release_speed=96.),
                     dict(year=2023,release_speed=None),dict(year=2023,release_speed=92.)])
    sql=ANNUAL+""", deltas AS (
        SELECT a.*,v-LAG(v) OVER (ORDER BY season) AS delta FROM annual a
    ), only_measured AS (
        SELECT season,v,n,delta FROM deltas WHERE n>0
    ) SELECT season,v AS speed,n AS measured,delta FROM only_measured ORDER BY season"""
    tab=measure(w,sql,zone=None)
    run=request(tab)
    item,=views(run,chart('lines','speed'))
    assert [r['values'] for r in item['records'].values()]==[[dict(value=90.,n=1)],[dict(value=94.,n=2)]]
    assert item['spec']['metrics'][0]['definition']=='AVG(release_speed)'
    assert not views(run,chart('lines','delta'))


@pytest.mark.parametrize('middle,outer',[
    ('SELECT season,v FROM annual','SELECT season,v,1 AS n FROM stage'),
    ('SELECT season,v,n,CASE WHEN n>1 THEN v ELSE NULL END AS c FROM annual','SELECT season,c AS v,n FROM stage'),
    ('SELECT season,v AS x,n AS y FROM annual','SELECT season,x AS n,y AS v FROM stage'),
    ('SELECT * FROM annual AS a(n,v,season)','SELECT * FROM stage'),
    ('SELECT season,v,n,LAG(n) OVER (ORDER BY season) AS prev FROM annual','SELECT * FROM stage WHERE prev>5'),
    ('SELECT * FROM annual','SELECT * FROM annual'),
    ('SELECT * FROM annual','SELECT * FROM stage WHERE n>0 GROUP BY 1,2,3'),
    ('SELECT * FROM annual','SELECT a.* FROM stage a JOIN annual b ON a.season=b.season'),
    ('SELECT * FROM annual','SELECT DISTINCT * FROM stage'),
])
def test_no_measurement_inheritance_through_false_or_hidden_witnesses(middle,outer):
    sql=ANNUAL+f', stage AS ({middle}) {outer}'
    tree=sql_tools.compile_query(sql,'parquet',{'pitches'})[2]
    assert 'v' not in sql_tools.display_bindings(tree).get('statistical',{}).get('metrics',{})


@pytest.mark.parametrize('fields',[
    't.*, 1 AS player_id', 't.*, 1 AS PLAYER_ID', 't.player_id+1 AS player_id',
    'CASE WHEN t.player_id IS NULL THEN 0 ELSE t.player_id END AS player_id',
])
def test_qualified_star_or_computed_alias_cannot_forge_player_labels(fields):
    sql=f'WITH totals AS (SELECT player_id, COUNT(*) AS n FROM logs GROUP BY player_id) SELECT {fields} FROM totals t'
    tree=sql_tools.compile_query(sql,'parquet',{'logs'})[2]
    assert not sql_tools.display_bindings(tree).get('identity_columns')


def test_derived_scalar_siblings_do_not_mask_or_replace_native_lineup_metrics():
    sql="""WITH people AS (
        SELECT player_id,MAX(retro_id) AS retro_id,SUM(pa) AS total,SUM(rbi) AS driven_in
        FROM logs WHERE game_type='R' GROUP BY player_id
    ), ordered AS (
        SELECT *,driven_in*1.0/NULLIF(total,0) AS rate,
            ROW_NUMBER() OVER (ORDER BY driven_in DESC,total ASC) AS seq,
            RANK() OVER (ORDER BY driven_in DESC) AS placing
        FROM people WHERE total>=50
    ) SELECT player_id,retro_id,total,driven_in,rate,seq,placing,
        (total-driven_in) AS other FROM ordered WHERE seq<=9 ORDER BY seq"""
    tree=sql_tools.compile_query(sql,'parquet',{'logs'})[2]
    assert not sql_tools.private_result(tree,{})
    version=sql_tools.display_bindings(tree)
    assert version['identity_columns']=={'player_id':'player_id'}
    b=version['statistical']
    assert b['groups']=={'player_id':'player_id'} and set(b['metrics'])=={'total','driven_in'}
    assert b['metrics']['driven_in']['definition']=='SUM(rbi)'
    assert 'WHERE seq <= 9' in b['clauses'] and 'WHERE total >= 50' in b['clauses']
    assert any('ROW_NUMBER' in c for c in b['clauses'])
    tab=dict(source='parquet',years=[2023],version=version,
             columns='player_id retro_id total driven_in rate seq placing other'.split(),
             rows=[[900000+i,'alias'+str(i),70,10-i,(10-i)/70,i,i,60+i] for i in range(1,10)])
    run=request(tab)
    choice,=[s for s in presentation.selectors(run) if s['kind']=='lineup']
    assert choice['metrics']==['total','driven_in']
    item,=views(run,choice)
    assert len(item['records'])==9
    assert [m['value'] for m in item['records']['player:900001']['measurement']['metrics'].values()]==[70,9]
    for field in ('rate','retro_id','seq','placing','other'):
        assert not views(run,choice|{'metrics':[field]})


@pytest.mark.parametrize('suffix',[
    'SELECT season,v,n FROM ratios WHERE auxiliary>0',
    'SELECT season,v,n,auxiliary FROM ratios ORDER BY auxiliary LIMIT 1',
    'SELECT season,v,auxiliary AS n FROM ratios',
    'SELECT season,auxiliary AS v,n FROM ratios',
    'SELECT season,v,n,ROW_NUMBER() OVER (ORDER BY auxiliary) AS seq FROM ratios',
])
def test_hidden_scalar_is_never_a_denominator_metric_or_qualification(suffix):
    sql=ANNUAL+', ratios AS (SELECT *,v/NULLIF(n,0) AS auxiliary FROM annual) '+suffix
    tree=sql_tools.compile_query(sql,'parquet',{'pitches'})[2]
    assert 'v' not in sql_tools.display_bindings(tree).get('statistical',{}).get('metrics',{})


def test_duplicate_derived_witness_is_refused_before_measurement_inheritance():
    sql=ANNUAL+', stage AS (SELECT a.*,2 AS n FROM annual a) SELECT * FROM stage'
    with pytest.raises(sql_tools.ToolError,match='same column'):
        sql_tools.compile_query(sql,'parquet',{'pitches'})
