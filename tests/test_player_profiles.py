"""Measured selectors keep the exact table, SQL role, scope and sample per row."""
from ballagent import presentation, visual_delivery
from test_presentation import native, request, views
from test_spatial import measure, work


def pair(left, right):
    run = request(left)
    run.assessment.refs.append('t1')
    run.assessment.basis_lines = (0, 1)
    run.assessment.table_lines += (('t1', 2),)
    run.memory['native_tables']['t1'] = right
    run.memory['analytical_focus']['tables'].append(dict(ref='t1', citation=2))
    return run


def test_native_population_trend_matches_only_the_selected_verified_role():
    # Misleading aliases share a unit and a row, but measure different roles.
    t = native("""SELECT EXTRACT(YEAR FROM game_date) AS yr,
                   AVG(release_speed) AS bat, COUNT(release_speed) AS n1,
                   AVG(bat_speed) AS arm, COUNT(bat_speed) AS n2
                 FROM pitches WHERE game_type='R' AND pitch_type='CH' GROUP BY 1""",
               'yr bat n1 arm n2', [[2023, 86., 50, 71., 20], [2024, 87., 45, 72., 19]], [2023, 2024])
    run = request(t)
    members = [dict(year=y, role='pitcher', game_type='R', pitch_type='CH') for y in (2023, 2024)]
    run.task.visuals = [dict(kind='trend', count=1, members=members)]
    for col, side in [('bat', 'pitcher'), ('arm', 'batter')]:
        trend = dict(kind='trend', ref='t0', metrics=[col])
        item, = views(run, trend)
        run.presentation = dict(v=1, request=run.id, items=[item])
        assert all(r['player'] is None for r in item['records'].values())
        for m in members:
            m['role'] = side
        assert visual_delivery.report(run)['matched_items'] == [0]
        for change in [dict(role='batter' if side=='pitcher' else 'pitcher'),
                       dict(pitch_type='FF'), dict(subject='123456'), dict(year=2022)]:
            run.task.visuals[0]['members'] = [members[0], members[1] | change]
            assert visual_delivery.report(run)['missing'] == {'trend': 1}
        run.task.visuals[0]['members'] = members


def test_native_population_trend_does_not_guess_an_ambiguous_role():
    for field, filters in [('launch_speed', ''), ('launch_speed', "AND p_throws='R'"),
                           ('launch_speed', "AND p_throws='R' AND stand='L'")]:
        t = native(f"""SELECT EXTRACT(YEAR FROM game_date) AS yr,
                        AVG({field}) AS pitch_speed, COUNT({field}) AS n
                       FROM pitches WHERE game_type='R' {filters} GROUP BY 1""",
                   'yr pitch_speed n', [[2021, 90., 25], [2022, 91., 30]], [2021, 2022])
        run = request(t)
        item, = views(run, dict(kind='trend', ref='t0', metrics=['pitch_speed']))
        run.presentation = dict(v=1, request=run.id, items=[item])
        for side in ('pitcher', 'batter'):
            run.task.visuals = [dict(kind='trend', count=1, members=[dict(role=side)])]
            assert visual_delivery.report(run)['missing'] == {'trend': 1}


def test_two_way_measurement_in_one_tagged_union_has_two_separate_series(tmp_path):
    w = work(tmp_path, [dict(year=y, pitcher=p, batter=b, release_speed=v, launch_speed=ev)
        for y in (2021, 2022) for p,b,v,ev in [(123456,765432,93.,None),(123456,765432,95.,None),
                                              (234567,123456,92.,101.),(234567,123456,93.,None)]])
    t = measure(w, """
        SELECT 'arm' AS side, pitcher AS id, EXTRACT(YEAR FROM game_date) AS yr,
               AVG(release_speed) AS speed, COUNT(release_speed) AS n
        FROM pitches WHERE pitcher=123456 AND game_type='R' GROUP BY 2,3
        UNION ALL
        SELECT 'bat', batter, EXTRACT(YEAR FROM game_date), AVG(launch_speed), COUNT(launch_speed)
        FROM pitches WHERE batter=123456 AND game_type='R' GROUP BY 2,3
        ORDER BY 1,3""", zone=None)
    run = request(t)
    choices = presentation.selectors(run)
    profile, arm, bat = views(run, *choices)
    assert profile['spec']['profile']
    assert [item['spec']['refs'] for item in (arm, bat)] == [['t0:0','t0:1'], ['t0:2','t0:3']]
    for item, role, label, value, n in [(arm,'pitcher','mean pitch speed',94.,2),(bat,'batter','mean exit speed',101.,1)]:
        for r in item['records'].values():
            assert (r['player'],r['period'],r['role']) == (123456,'Regular season',role)
            m = r['metrics']['m0']
            assert (m['label'],m['unit'],m['n'],m['value']) == (label,'mph',n,value)
    assert not views(run, dict(kind='trend',ref='t0',metrics=['speed'],rows=[0,3]))
    visual_delivery.record(run, 'Two trends for 123456, 2021 and 2022.', [visual_delivery.VisualNeed(
        kind='trend',quote='Two trends',count=2,members=[dict(subject='123456',year=y,role=role)
                 for role in ('pitcher','batter') for y in (2021,2022)])])
    run.presentation = dict(v=1,request=run.id,items=[arm,bat])
    assert not visual_delivery.report(run)['missing']
    run.presentation['items'] = [arm,arm]
    assert visual_delivery.report(run)['missing']=={'trend':1} and visual_delivery.delivered(run)=={'trend':1}
    q = 'Give two cards in 2021 for 123456 as a pitcher and batter.'
    visual_delivery.record(run, q, [visual_delivery.VisualNeed(kind='players',quote='two cards',members=[
        dict(year=2021,role=role,subject='123456',game_type='R') for role in ('pitcher','batter')])])
    run.presentation = dict(v=1,request=run.id,items=views(run,dict(kind='players',ref='t0',rows=[0,2])))
    assert 'profile' not in run.presentation['items'][0]['spec']
    assert not visual_delivery.report(run)['missing']
    # Each of two requested role cards can combine that role's annual rows.
    run.presentation['items']=views(run,dict(kind='players',ref='t0',rows=[0,1]),
                                    dict(kind='players',ref='t0',rows=[2,3]))
    assert all(item['spec']['profile'] for item in run.presentation['items'])
    assert not visual_delivery.report(run)['missing']


def test_tagged_cte_projection_distinguishes_verified_annual_rows_from_a_pooled_card(tmp_path):
    w = work(tmp_path,[dict(year=2021,release_speed=94.),dict(year=2022,release_speed=90.)])
    sql = """WITH annual AS (
        SELECT EXTRACT(YEAR FROM game_date) AS yr, AVG(release_speed) AS v, COUNT(release_speed) AS n
        FROM pitches WHERE pitcher=123456 AND game_type='R' GROUP BY 1),
        combined AS (SELECT NULL AS yr, AVG(release_speed) AS speed, COUNT(release_speed) AS measured
        FROM pitches WHERE pitcher=123456 AND game_type='R')
        SELECT 'arm' AS label, yr AS season, v AS mph, n FROM annual
        UNION ALL SELECT 'arm', yr, speed, measured FROM combined ORDER BY 2 NULLS LAST"""
    t = measure(w,sql,zone=None)
    run=request(t)
    choices=presentation.selectors(run)
    assert dict(kind='trend',ref='t0',rows=[0,1],metrics=['mph']) in choices
    card=dict(kind='players',ref='t0',rows=[2])
    assert card in choices
    item,=views(run,card,dict(kind='trend',ref='t0',metrics=['mph']))
    row=item['records']['t0:2']
    assert row['year'] is None and row['pooledYears']==[2021,2022]
    assert row['metrics']['m0']['value']==92 and row['metrics']['m0']['n']==2
    visual_delivery.record(run,'A 2021 card',[visual_delivery.VisualNeed(kind='players',quote='card',members=[dict(year=2021)])])
    run.presentation=dict(v=1,request=run.id,items=[item])
    assert visual_delivery.report(run)['missing']=={'players':1}
    for changed in (sql.replace('NULL AS yr','2020 AS yr'),sql.replace('yr, speed, measured','yr, speed + 20, measured'),
                    sql.replace('FROM combined ORDER','FROM annual AS combined(yr, speed, measured) ORDER')):
        invalid=measure(w,changed,zone=None)
        assert not presentation.selectors(request(invalid))


def test_conditional_role_means_bind_independent_samples_and_multilingual_identity(tmp_path):
    # Synthetic rows for a known asset ID. One season has no measured pitch speed.
    w = work(tmp_path, [dict(year=y, pitcher=p, batter=b, release_speed=v, launch_speed=ev,
                             description='hit_into_play') for y in (2021,2022,2023) for p,b,v,ev in
                        [(660271,765432,None if y==2022 else 90.,None),
                         (234567,660271,91.,101.),(234567,660271,90.,99.)]])
    w.run.entity_candidates['test'] = [dict(mlbam=660271,name='Shohei Ohtani')]
    t = measure(w, """
        SELECT EXTRACT(YEAR FROM game_date) AS season,
               AVG(CASE WHEN pitcher=660271 AND pitch_type='FF' THEN release_speed END) AS first_mean,
               COUNT(CASE WHEN pitcher=660271 AND pitch_type='FF' THEN release_speed END) AS first_n,
               AVG(CASE WHEN batter=660271 AND description='hit_into_play' THEN launch_speed END) AS second_mean,
               COUNT(CASE WHEN batter=660271 AND description='hit_into_play' THEN launch_speed END) AS second_n
        FROM pitches WHERE game_type='R' GROUP BY 1 ORDER BY 1""", zone=None)
    run = request(t)
    choices = presentation.selectors(run)
    profile, arm, bat = views(run, *choices)
    assert profile['spec']['profile'] and len(profile['records']) == 6
    assert arm['spec']['refs'] == ['t0:0:pitcher','t0:2:pitcher']
    assert bat['spec']['refs'] == ['t0:0:batter','t0:1:batter','t0:2:batter']
    assert arm['records']['t0:0:pitcher']['metrics']['m0']['n'] == 1
    assert bat['records']['t0:0:batter']['metrics']['m0']['n'] == 2
    assert 'hit_into_play' in bat['records']['t0:0:batter']['filters']
    assert not views(run, dict(kind='players',ref='t0',role='batter',metrics=['first_mean']))
    q = '大谷翔平 2021 投打对比卡'
    visual_delivery.record(run, q, [visual_delivery.VisualNeed(kind='players',quote='投打对比卡',members=[
        dict(year=2021,role=role,subject='大谷翔平',game_type='R') for role in ('pitcher','batter')])])
    run.presentation = dict(v=1,request=run.id,items=views(run,dict(kind='players',ref='t0',rows=[0])))
    assert not visual_delivery.report(run)['missing']


def test_conditional_split_and_null_filter_belong_only_to_the_selected_measure():
    tab=native("""SELECT pitcher, EXTRACT(YEAR FROM game_date) AS season,
        AVG(release_speed) AS all_v, COUNT(release_speed) AS all_n,
        AVG(CASE WHEN pitch_type='FF' AND release_speed IS NOT NULL THEN release_speed END) AS ff_v,
        COUNT(CASE WHEN pitch_type='FF' AND release_speed IS NOT NULL THEN 1 END) AS ff_n,
        COUNT(CASE WHEN pitch_type='FF' AND release_spin_rate IS NOT NULL THEN 1 END) AS spin_n
        FROM pitches GROUP BY 1,2""",'pitcher season all_v all_n ff_v ff_n spin_n',
        [[123456,2021,90.,80,93.,42,37],[123456,2022,91.,71,95.,31,29]],[2021,2022])
    run=request(tab)
    card,line=views(run,dict(kind='players',ref='t0'),dict(kind='trend',ref='t0',metrics=['ff_v']))
    metric=card['records']['t0:0']['metrics']['m1']
    assert 'FF' in metric['label'] and metric['n']==42 and metric['sampleColumn']=='ff_n'
    assert not card['records']['t0:0']['filters']
    assert line['records']['t0:1']['filters']=='FF'
    assert presentation.bound_scope(run,line['spec'],'t0:1',line['records']['t0:1'])['pitch_type']=='FF'
    assert 'pitch_type' not in presentation.bound_scope(run,card['spec'],'t0:0',card['records']['t0:0'])


def test_independent_tables_share_only_the_identity_and_retain_their_citations():
    arm = native('SELECT pitcher, AVG(release_spin_rate) AS spin, COUNT(release_spin_rate) AS n FROM pitches GROUP BY 1',
                 'pitcher spin n', [[123456,2199.,124]])
    bat = native('SELECT batter AS player_id, AVG(launch_speed) AS exit_speed, COUNT(launch_speed) AS m FROM pitches GROUP BY 1',
                 'player_id exit_speed m', [[123456,91.3,16]])
    run = pair(arm, bat)
    choice = dict(kind='players', refs=['t0','t1'])
    assert choice in presentation.selectors(run)
    item, = views(run, choice)
    assert item['spec']['profile'] and item['spec']['refs']==['t0:0','t1:0']
    assert [(r['source'], r['role'], r['metrics']['m0']['unit'], r['metrics']['m0']['n']) for r in item['records'].values()] == [
        ('[1] t0 · parquet','pitcher','rpm',124), ('[2] t1 · parquet','batter','mph',16)]
    assert not views(run, dict(choice,kind='trend'))
    bat['local_only'] = True
    assert choice not in presentation.selectors(run) and not views(run, choice)


def test_same_method_on_disjoint_native_sources_can_form_a_trend_not_just_matching_aliases():
    sql = 'SELECT pitcher, AVG(release_speed) AS speed FROM pitches GROUP BY 1'
    left = native(sql, 'pitcher speed', [[123456,92.]], [2023]) | {'code':sql}
    right = native(sql, 'pitcher speed', [[123456,94.]], [2024]) | {'code':sql, 'source':'postgres'}
    run = pair(left, right)
    trend = dict(kind='trend',refs=['t0','t1'],metrics=['speed'])
    assert trend in presentation.selectors(run)
    item, = views(run, trend)
    assert [r['year'] for r in item['records'].values()] == [2023,2024]
    right['code'] = sql.replace('release_speed','launch_speed')
    assert not views(run,trend) and trend not in presentation.selectors(run)
    right['code'] = sql
    right['version']['filters'] = dict(stand='L')
    assert not views(run, trend)


def test_aliased_split_and_literal_name_cannot_disguise_a_different_population():
    sql = ("SELECT pitcher,EXTRACT(YEAR FROM game_date) AS season,stand AS side,"
           "'Fabricated Name' AS player_name,AVG(release_speed) AS v FROM pitches GROUP BY 1,2,3")
    t = native(sql,'pitcher season side player_name v',
               [[654321,2021,'L','Fabricated Name',94.],[654321,2022,'R','Fabricated Name',95.]], [2021,2022])
    run = request(t)
    card, = views(run, dict(kind='players',ref='t0'),dict(kind='trend',ref='t0',metrics=['v']))
    row=card['records']['t0:0']
    assert row['name']=='MLBAM 654321' and row['filters']=='Bats L'
    assert presentation.bound_scope(run,card['spec'],'t0:0',row)['stand']=='L'
    t['version']=native(sql.replace("'Fabricated Name'",'MAX(player_name)'),'',[])['version']
    t['rows'][0][3]='Able, Jane'
    item,=views(run,dict(kind='players',ref='t0',rows=[0]))
    assert item['records']['t0:0']['name']=='Jane Able'


def test_matchup_perspectives_and_trend_checks_apply_to_selected_rows():
    t = native('SELECT pitcher,batter,EXTRACT(YEAR FROM game_date) AS season,stand,AVG(release_speed) AS v '
               'FROM pitches GROUP BY 1,2,3,4', 'pitcher batter season stand v',
               [[123456,765432,2021,'L',94.],[123456,765432,2022,'L',95.],[123456,654321,2022,'L',97.]], [2021,2022])
    run = request(t)
    choices = presentation.selectors(run)
    assert {s['role'] for s in choices if s['kind']=='players'} == {'pitcher','batter'}
    trend = dict(kind='trend',ref='t0',metrics=['v'],role='pitcher',rows=[0,1])
    assert trend in choices
    item, = views(run, trend)
    assert all('vs batter MLBAM 765432' in r['filters'] for r in item['records'].values())
    assert not views(run, dict(trend,rows=[0,2]), dict(kind='players',ref='t0'))


def test_pooled_native_groups_preserve_subject_role_period_and_conditional_sample():
    t=native("""SELECT batter AS player_id,
        COUNT(launch_speed) FILTER (WHERE p_throws='L') AS measured,
        AVG(launch_speed) FILTER (WHERE p_throws='L') AS speed
        FROM pitches WHERE game_type='R' GROUP BY 1""",
        'player_id measured speed',[[123456,50,91.25]],(2019,2022))
    run=request(t)
    card=dict(kind='players',ref='t0')
    assert card in presentation.selectors(run)
    item,=views(run,card)
    row=item['records']['t0:0']
    assert row['year'] is None and row['pooledYears']==[2019,2022]
    assert row['team'] is None and row['player']==123456 and row['role']=='batter'
    assert row['metrics']['m0']['n']==50 and row['metrics']['m0']['unit']=='mph'
    assert set(row['metrics'])=={'m0'}
    scope=presentation.bound_scope(run,item['spec'],'t0:0',row)
    assert scope['p_throws']=='L' and scope['game_type']=='R' and scope['year'] is None
    for change in [dict(role='pitcher'),dict(kind='trend',metrics=['speed']),
                   dict(metrics=[dict(column='speed',unit='rpm')]),dict(metrics=['player_id'])]:
        assert not views(run,card|change)
    t['rows'][0][1]=0
    assert not views(run,card)


def test_per_nine_and_large_group_offer_do_not_invent_a_rank_or_mix_log_roles():
    from test_lineups import measured
    sql="""SELECT player_id,SUM(outs) AS ip_outs,SUM(earned_runs) AS er,
           COUNT(DISTINCT gid) AS appearances,27.0*SUM(earned_runs)/NULLIF(SUM(outs),0) AS rate
           FROM logs WHERE pitcher_order>=2 AND game_type='R' GROUP BY player_id"""
    run=measured(sql,'player_id ip_outs er appearances rate',[[812345+i,54,7,18,3.5] for i in range(70)])
    proposal,=[v for v in presentation.selectors(run) if v['kind']=='players']
    assert proposal['rows']==[0,1,2]
    item,=views(run,proposal|dict(rows=[69]))
    row=item['records']['t0:69']
    assert 'rank' not in row and row['role']=='pitcher' and 'Relief' in row['filters']
    m=row['metrics']['m0']
    assert (m['value'],m['counts']['multiplier'],m['counts']['numerator'],m['counts']['denominator'])==(3.5,27,7,54)
    assert not views(run,proposal|dict(role='batter'))
    run.memory['native_tables']['t0']['rows'][0][-1]=3.6
    assert not views(run,proposal)
    wrong=measured(sql.replace('SUM(outs),0','SUM(pa),0'),'player_id ip_outs er appearances rate',[[812345,54,7,18,3.5]])
    assert not views(wrong,dict(kind='players',ref='t0',metrics=['rate']))


def test_outing_bridge_requires_verified_keys_and_role_not_pitch_multiplied_credits():
    from ballagent import sql_tools
    query="""SELECT p.pitcher,COUNT(p.release_speed) AS n,AVG(p.release_speed) AS velocity
             FROM pitches p JOIN logs g ON p.game_pk=g.game_pk AND g.team=p.pitching_team
             AND p.pitcher=g.player_id WHERE p.game_type='R' AND g.pitcher_order=1 GROUP BY p.pitcher"""
    def compiled(stmt):
        tree=sql_tools.compile_query(stmt,'parquet',{'pitches','logs'})[2]
        return request(dict(source='parquet',years=[2022,2023],columns=['pitcher','n','velocity'],
                            rows=[[812345,26,99.1]],version=sql_tools.display_bindings(tree)))
    selector=dict(kind='players',ref='t0')
    item,=views(compiled(query),selector)
    row=item['records']['t0:0']
    assert row['metrics']['m0']['n']==26 and row['role']=='pitcher' and 'Starter' in row['filters']
    for change in [('AND g.team=p.pitching_team',''),('p.pitcher=g.player_id','p.batter=g.player_id'),
                   ('g.pitcher_order=1','g.is_starter=false'),('JOIN','LEFT JOIN'),
                   ('AVG(p.release_speed)','SUM(g.earned_runs)')]:
        assert not views(compiled(query.replace(*change)),selector)


def test_invalid_measure_keeps_separate_verified_nameplate_after_repair():
    import json
    t=native('SELECT pitcher,COUNT(*) AS n FROM pitches GROUP BY pitcher','pitcher n',[[123456,10]])
    t['labels']={'123456':'Test Player'}
    run=request(t)
    run.task.visuals=[dict(kind='players',quote='card',count=1)]
    spec=dict(kind='players',ref='t0',metrics=[dict(column='missing',label='fiction')],after=1)
    def compile_siblings(*specs):
        suffix='\n'.join(map(json.dumps,specs))
        packet=presentation.compile_views(run,suffix,'')
        presentation.retain_identities(run,packet,suffix)
        return packet
    run.presentation=compile_siblings(spec)
    item,=run.presentation['items']
    assert item['after']==1 and item['records']=={'player:123456':{'name':'Test Player','player':123456}}
    assert visual_delivery.report(run)['missing']=={'players':1}
    assert len(compile_siblings(spec,dict(kind='players',ref='t0'))['items'])==1
    assert not compile_siblings(spec|dict(rows=[8]),spec|dict(role='batter'),spec|dict(records={}))['items']
    t['local_only']=True
    assert not compile_siblings(spec)['items']
