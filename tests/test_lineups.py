"""Synthetic bindings. Historical output requires native game and lineup keys."""
import asyncio
import json
from hashlib import sha256

import pytest

from ballagent import agent, identity, lineups, presentation, product, sql_tools, teams, visual_delivery
from ballagent import foundation_names, lineup_names
from test_presentation import request, views
from test_research_desk import desk


def player_names():
    names, index, _ = identity.directory()
    return [v[0] for k,v in names.items() if k.startswith('player:') and index.get(identity.normal(v[0]).rstrip('.'))==k][:9]


def measured(sql, columns, rows, year=2024):
    tree = sql_tools.compile_query(sql,'parquet',{'logs','player_seasons','team_seasons'})[2]
    assert not sql_tools.private_result(tree,{})
    version = sql_tools.display_bindings(tree)
    version['retrosheet'] = 'FROM logs' in sql
    return request(dict(source='parquet',years=[year],columns=columns.split(),rows=rows,version=version))


def recorded():
    return measured("""SELECT team,game_date,game_number,lineup_slot,player_id,is_dh,COUNT(*) AS n,SUM(hits) AS h
                    FROM logs WHERE lineup_order=1 AND game_type='R' GROUP BY 1,2,3,4,5,6""",
                    'team game_date game_number lineup_slot player_id is_dh n h',
                    [['OAK','2024-06-12',1,i,900000+i,i==1,1,i%3] for i in range(9,0,-1)])


def test_all_teams_stable_ids_dated_names_and_badges():
    ids = set()
    for code, name in teams.CLUBS.items():
        item, = views(request(),dict(kind='team',team=code,display='badge'))
        rec = item['records']['team:'+code]
        assert rec['name']==name and rec['year'] is None and rec['abbreviation']==code
        ids.add(rec['teamId'])
    assert len(ids)==30
    run = request()
    q='Show a 2021 Cleveland Indians badge and a 2022 Cleveland Guardians card.'
    visual_delivery.record(run,q,[visual_delivery.VisualNeed(kind='team',quote='badge',members=[
        dict(subject='Cleveland Indians',year=2021),dict(subject='Cleveland Guardians',year=2022)])])
    a,b=[dict(kind='team',team='CLE',year=y) for y in (2021,2022)]
    run.presentation = presentation.compile_views(run,'\n'.join(map(json.dumps,[a,b])),q)
    assert not visual_delivery.outstanding(run)
    assert lineups.club('ATH',2024)['abbreviation']=='OAK' and lineups.club('ATH',2025)['abbreviation']=='ATH'
    assert lineups.club('MIA',2008)['name']=='Florida Marlins'
    assert lineups.club('WSH',2004)['name']=='Montreal Expos'
    assert lineups.club('TB',2007)['name']=='Tampa Bay Devil Rays'
    assert not views(run, a|{'team':'ABC'},a|{'year':1800},a|{'team':'MON'},a|{'note':'https://bad/'})
    run.presentation = presentation.compile_views(run,'\n'.join(map(json.dumps,[a,a])),q)
    assert visual_delivery.report(run)['missing']=={'team':1}


def test_statistical_team_card_and_siblings():
    run=measured("""SELECT team, SUM(hits) AS h, SUM(at_bats) AS ab FROM team_seasons
                    WHERE game_type='R' AND role='batter' GROUP BY team""",'team h ab',[['CWS',32,99],['BOS',20,96]])
    good=dict(kind='team',team='CHW',year=2024,ref='t0',row=0,metrics=['h','ab'])
    item,=views(run,good|dict(team='BOS'),good|dict(year=2020),good|dict(metrics=[32]),good|dict(row=5),good)
    assert item['records']['team:CWS']['measurement']['metrics']['m0']['value']==32
    assert any(v['kind']=='team' and v['team']=='CWS' for v in presentation.selectors(run))
    run.assessment.refs=[]
    assert not views(run,good)


def test_explicit_hypothetical_via_semantics_and_composer(desk):
    run=product.Limits().run()
    order=player_names()
    q='Build a hypothetical lineup featuring '+order[1]+' and '+order[3]+'.'
    calls=[]
    async def role(name, prompt, data, schema, r):
        calls.append(name)
        if name=='semantic_interpreter':
            assert 'batting order' in prompt
            return schema(intent='Fantasy team',outcome='An order',depth='Brief',
                          visuals=[dict(kind='lineup',quote='hypothetical lineup',
                                        members=[dict(subject=order[i],mode='hypothetical') for i in (1,3)])])
        if name=='orchestrator':
            assert 'lineup_capabilities_not_evidence' in data
            return schema(action='explain')
        assert name=='composer' and '"kind":"lineup"' in prompt and data['requested_visuals_minimum']=={'lineup':1}
        return schema(answer='A fantasy batting order.\n:::visuals\n'+json.dumps(dict(kind='lineup',mode='hypothetical',order=order)))
    assert asyncio.run(agent.ask(q,root=desk,run=run,call=role)).startswith('A fantasy')
    assert calls==['semantic_interpreter','orchestrator','composer']
    assert visual_delivery.report(run)['delivered']=={'lineup':1} and not visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0]['mode']='proposed'
    assert not visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0]['mode']='recorded'
    assert visual_delivery.outstanding(run)


def test_order_scope_duplicate_and_structural_checks():
    run=request()
    order=player_names()
    v=dict(kind='lineup',mode='proposed',order=order,vs='L')
    assert not views(run,v|dict(order=order[:8]),v|dict(order=order+[order[0]]),v|dict(mode='official'),
                     v|dict(mode='recorded'),v|dict(team='CLE'),v|dict(year=2025))
    def replace(entry):
        return dict(v,order=[entry,*order[1:]])
    picked=[dict(player=n,slot=i+1) for i,n in enumerate(order)]
    picked[0]['position']='DH'
    for pos in ('DH','P'):
        assert not views(run,v|dict(order=[picked[0],picked[1]|dict(position=pos),*picked[2:]]))
    assert not views(run,replace(order[1]),replace('Fake Subject'),replace(picked[0]|dict(slot=2)),
                     replace(picked[0]|dict(role='<tag>')),replace(picked[0]|dict(bats='R')))
    run.assessment.private_lines={0:'facts only'}
    item,=views(run,replace(dict(player=order[0],role='Line drive approach')))
    assert all('role' not in row for row in item['records'].values())
    run.presentation=presentation.compile_views(run,'\n'.join(map(json.dumps,[v,v,v|dict(order=list(reversed(order)))])),'')
    assert visual_delivery.delivered(run)=={'lineup':2}


def test_recorded_requires_original_slots_team_and_game():
    run=recorded()
    v=dict(kind='lineup',mode='recorded',ref='t0')
    assert v in presentation.selectors(run)
    item,=views(run,v|dict(metrics=['h']))
    spec=item['spec']
    assert spec['team']['name']=='Oakland Athletics' and spec['game']['game_number']==1
    assert list(spec['refs'])==[f'player:{900000+i}' for i in range(1,10)]
    assert item['records']['player:900001']['position']=='DH'
    assert item['records']['player:900002']['measurement']['metrics']['m0']['value']==2
    assert not views(run,v|dict(order=player_names()),v|dict(vs='L'))
    tab=run.memory['native_tables']['t0']
    for k,value in [(0,'SEA'),(1,'2024-06-11'),(2,2),(3,8),(4,900001)]:
        row=tab['rows'][0]
        before=row[k]
        row[k]=value
        assert not views(run,v)
        row[k]=before
    tab['version']['statistical']['scope']['lineup_order']=2
    assert not views(run,v)


def test_measured_proposals_hold_the_membership_and_measurement():
    run=measured("""SELECT team,player_id,SUM(completed_pa) AS n,SUM(hits) AS h FROM player_seasons
                    WHERE role='batter' AND game_type='R' GROUP BY 1,2""",'team player_id n h',
                    [['SEA',900001+i,100+i,i+1] for i in range(10)])
    order=[8,7,6,5,4,3,2,1,0]
    v=dict(kind='lineup',mode='proposed',ref='t0',team='SEA',year=2024,rows=order,metrics=['h'])
    item,=views(run,v)
    assert item['spec']['refs'][0]=='player:900009'
    assert item['records']['player:900009']['measurement']['metrics']['m0']['value']==9
    assert not views(run, v|dict(metrics=['speed']),v|dict(year=2025),v|dict(team='BOS'),v|dict(order=player_names()))
    run.memory['native_tables']['t0']['local_only']=True
    assert not views(run,v)


def test_private_editorial_index_seal_permission_and_ambiguity(monkeypatch,tmp_path):
    from ballagent import archive
    directory='f'*64
    catalog=json.dumps({'directory':directory}).encode()
    (tmp_path/'catalog.json').write_bytes(catalog)
    (tmp_path/'READY').write_text(sha256(catalog).hexdigest())
    monkeypatch.setattr(archive,'archive_root',lambda:tmp_path)
    monkeypatch.setattr(product,'directory',lambda:tmp_path)
    monkeypatch.setenv('BASEBALL_FOUNDATION_NAMES','1')
    run=product.Limits().run()
    p=tmp_path/lineup_names.FILE
    p.write_text(json.dumps(dict(directory=directory,players={'test player':[123456,'Test Player'],'ambiguous name':None},
                                 credit=foundation_names.CREDIT)))
    p.chmod(0o600)
    index=lineup_names.lookup(run)
    assert lineups._resolve('Test Player',{},index,run)==[123456,'Test Player']
    with pytest.raises(ValueError):
        lineups._resolve('Ambiguous Name',{},index,run)
    run.context.local_material_excluded=True
    assert not lineup_names.lookup(run)
    run.context.local_material_excluded=False
    (tmp_path/'READY').write_text('a'*64)
    assert not lineup_names.lookup(run)


def test_continued_editorial_choice_is_thread_local_and_not_a_factual_memory(desk):
    from ballagent.stores import ConversationStore
    threads = ConversationStore()
    order = player_names()
    for turn, q in enumerate(('Build a fantasy lineup.', 'Swap the first two and show the lineup.', 'Explain a foul tip.')):
        run = product.Limits().run()
        async def role(name,prompt,data,schema,r):
            if name=='semantic_interpreter':
                assert ('prior_editorial_order' in data.get('conversation',{}))==bool(turn)
                return schema(intent='Explain or edit',outcome='Answer',depth='Brief',
                              use_prior_subject=turn==1,changed_subject=turn==2,
                              visuals=[dict(kind='lineup',quote='lineup')] if turn!=2 else [])
            if name=='orchestrator':
                return schema(action='explain')
            assert name=='composer' and not data['basis_lines']
            options=data['presentation_options_not_evidence']
            assert bool(options.get('prior_proposal'))==(turn==1)
            if turn==2:
                return schema(answer='New topic.')
            picks = order if turn==0 else ['slot:'+str(i) for i in [2,1,3,4,5,6,7,8,9]]
            return schema(answer='An editorial choice.\n:::visuals\n'+json.dumps(dict(kind='lineup',mode='hypothetical',order=picks)))
        asyncio.run(agent.ask(q,root=desk,run=run,call=role,previous=threads.get('a')))
        threads.commit('a',q,run)
        ctx=threads.get('a')['conversation_context']
        assert threads.get('b') is None and ('editorial_order' in ctx)==(turn!=2)
        if turn==0:
            before=ctx['editorial_order']['picks']
            assert order[0] not in str(ctx) and 'An editorial choice' not in str(ctx)
        if turn==1:
            assert ctx['editorial_order']['picks']==[before[1],before[0],*before[2:]]


def test_prior_labels_stay_private_and_require_rebinding(monkeypatch):
    run=request()
    run.context.focus_question='My proposal'
    run.context.prior_lineup={'picks':[(999001+i,None) for i in range(9)],'vs':None}
    labels={f'person {i}':[999001+i,'Test Person '+str(i)] for i in range(9)}
    monkeypatch.setattr(lineup_names,'lookup',lambda r:labels)
    catalog = presentation.suggestions(run)[1]
    assert len(catalog['prior_proposal']['slots'])==9
    assert 'Test Person' not in str(catalog) and '999001' not in str(catalog)
    spec=dict(kind='lineup',mode='proposed',order=['slot:'+str(i) for i in range(1,10)])
    item,=views(run,spec)
    assert item['records']['player:999001']['name']=='Test Person 0'
    run.presentation=presentation.compile_views(run,'\n'.join(map(json.dumps,[spec,spec])),'')
    assert not lineups.proposal_context(run)
    run.context.local_material_excluded=True
    assert not lineups.prior_choices(run) and not views(run,spec)
    run.context.local_material_excluded=False
    labels.pop('person 0')
    assert not lineups.prior_choices(run) and not views(run,spec)


def test_historical_label_projection_supports_badges_without_extra_acquisition(desk):
    q='Give me 2002 badges for Montreal and Anaheim.'
    run=product.Limits().run()
    observed=[]
    async def role(name,prompt,data,schema,r):
        observed.append(name)
        if name=='semantic_interpreter':
            return schema(intent='Historical team graphics',outcome='Two badges',depth='Brief',
                          visuals=[dict(kind='team',quote='badges',members=[
                              dict(subject='Montreal',year=2002),dict(subject='Anaheim',year=2002)])])
        if name=='orchestrator':
            labels=data['built_in_team_display_labels']
            assert {v['label'] for v in labels}=={'Montreal Expos','Anaheim Angels'}
            return schema(action='explain')
        assert name=='composer'
        options=data['presentation_options_not_evidence']['club_editions']
        assert len(options)==2 and {v['abbreviation'] for v in options}=={'MON','ANA'}
        selections=[dict(kind='team',team=x['team']+'@2002',display='badge') for x in options]
        return schema(answer='Two historical badges.\n:::visuals\n'+'\n'.join(map(json.dumps,selections)))
    asyncio.run(agent.ask(q,root=desk,run=run,call=role))
    assert observed==['semantic_interpreter','orchestrator','composer']
    assert not visual_delivery.outstanding(run)
    assert not teams.badge_options('2002 New York, Los Angeles or Chicago',run.task.visuals)
    assert not teams.badge_options('2026 Montreal',run.task.visuals)
    assert 'New York' not in teams.display_labels('NYY',2024)
    assert 'Devil Rays' in teams.display_labels('TB',2000)
    assert 'Devil Rays' not in teams.display_labels('TB',2015)


def season_credits():
    r=measured("""SELECT team,retro_id,player_id,SUM(pa) AS trips,SUM(hits) AS h
                  FROM logs WHERE game_type='R' GROUP BY 1,2,3 ORDER BY SUM(pa) DESC""",
               'team retro_id player_id trips h',
               [['MIN','person'+str(i),999100+i,40-i,i] for i in range(11)])
    q='Give Minnesota a 2024 regular season batting order card with trips and hits per batter.'
    visual_delivery.record(r,q,[visual_delivery.VisualNeed(kind='lineup',quote='batting order card',
        measures_per_entry=2,members=[dict(subject='Minnesota',year=2024,mode='proposed',game_type='R')])])
    return r


def test_credited_batter_totals_supply_editable_order_not_recorded_slots():
    run=season_credits()
    tab=run.memory['native_tables']['t0']
    tab['labels']={'999103':'Example Hitter Jr.'}
    option,=[s for s in presentation.suggestions(run)[1]['compatible_selectors'] if s['kind']=='lineup']
    assert option==dict(kind='lineup',mode='proposed',team='MIN',year=2024,ref='t0',
                        rows=list(range(9)),metrics=['trips','h'])
    option['rows']=[3,4,1,2,0,5,6,9,8]
    assert not views(run,option|dict(mode='recorded'))
    run.presentation=presentation.compile_views(run,json.dumps(option),'')
    first=run.presentation['items'][0]['records']['player:999103']
    assert first['slot']==1 and first['name']=='Example Hitter Jr.'
    assert first['measurement']['metrics']['m0']['value']==37
    assert not visual_delivery.outstanding(run)
    for metrics in ([],['trips']):
        run.presentation=presentation.compile_views(run,json.dumps(option|dict(metrics=metrics)),'')
        assert visual_delivery.outstanding(run)
    versions=[option|dict(metrics=[]),option]
    run.presentation=presentation.compile_views(run,'\n'.join(map(json.dumps,versions)),'')
    receipt=visual_delivery.report(run)
    assert receipt['matched_items']==[1] and receipt['delivered']=={'lineup':1}
    tab['rows'][3][4]=None
    run.presentation=presentation.compile_views(run,json.dumps(option),'')
    assert visual_delivery.outstanding(run)
    tab['rows'][3][3]=0
    assert not views(run,option)


def test_pitching_credit_alias_cannot_establish_batting_participation():
    run=measured("""SELECT team,player_id,SUM(outs) AS pa FROM logs GROUP BY team,player_id""",
                 'team player_id pa',[['DET',999100+i,10] for i in range(9)])
    assert not views(run,dict(kind='lineup',mode='proposed',ref='t0',rows=list(range(9)),metrics=['pa']))
    assert not any(s['kind']=='lineup' for s in presentation.selectors(run))


def test_editable_pool_without_visual_debt_accepts_only_bare_bound_columns():
    run=season_credits()
    run.task.visuals=[]
    tab=run.memory['native_tables']['t0']
    tab['rows'][0][0]='SEA'
    sel,=[s for s in presentation.selectors(run) if s['kind']=='lineup']
    assert 'team' not in sel and sel['mode']=='proposed' and not run.task.visuals
    sel['rows']=[2,0,3,1,5,7,4,6,8]
    item,=views(run,sel|dict(metrics=[{'column':'trips'},'h']))
    assert item==views(run,sel)[0]
    assert item['records']['player:999102']['slot']==1
    for bad in [dict(column='trips',value=500),dict(column='trips',unit='mph'),
                dict(column='h',n='trips'),dict(column='team'),dict(column='unknown')]:
        assert not views(run,sel|dict(metrics=[bad]))
    tab['local_only']=True
    assert not presentation.selectors(run)


def test_edited_order_can_use_checked_projection_with_retained_parent_only():
    import sqlglot
    from ballagent import sql_lineage
    r=season_credits()
    parent=r.memory['native_tables']['t0']
    parent.update(inputs=[],digest='d'*64)
    child=dict(source='artifacts',years=parent['years'],columns=parent['columns'],
               inputs=['t1'],rows=parent['rows'][:9])
    child['version']=sql_lineage.measured_projection(sqlglot.parse_one('SELECT * FROM t1 LIMIT 9'),{'t1':parent},child)
    r.memory['native_tables']={'t0':child,'t1':parent}
    spec=dict(kind='lineup',mode='proposed',ref='t0',team='MIN',year=2024,
              rows=list(range(9)),metrics=['h','trips'])
    item,=views(r,spec)
    m=item['records']['player:999100']['measurement']
    assert 't1' in m['source'] and 'LIMIT 9' in m['clauses']
    parent['digest']='e'*64
    assert not views(r,spec)
    del r.memory['native_tables']['t1']
    assert not views(r,spec)


def test_matchup_cannot_relabel_a_measured_split_and_every_batter_must_match():
    from test_presentation import native
    tab=native("""SELECT batter,p_throws,COUNT(launch_speed) AS n,AVG(launch_speed) AS ev
                  FROM pitches WHERE game_type='R' GROUP BY batter,p_throws""",
               'batter p_throws n ev',[[990001+i,'R',10,75+i] for i in range(9)])
    run=request(tab)
    run.task.visuals=[dict(kind='lineup',quote='order',count=1,measures_per_entry=1,
                           members=[dict(mode='proposed',p_throws='L')])]
    spec=dict(kind='lineup',mode='proposed',ref='t0',rows=list(range(9)),metrics=['ev'])
    assert not views(run,spec|dict(vs='L'))
    run.presentation=presentation.compile_views(run,json.dumps(spec|dict(vs='R')),'')
    item,=run.presentation['items']
    ref=item['spec']['refs'][0]
    scope=presentation.bound_scope(run,item['spec'],ref,item['records'][ref])
    assert scope['p_throws']=='R' and scope['vs']=='R' and visual_delivery.outstanding(run)
    # Replaying an older inconsistent packet must not let a scenario
    # replace the data even when the packet predates the compiler check.
    item['spec']['vs']='L'
    assert visual_delivery.outstanding(run)
    tab['rows'][0][1]='L'
    run.presentation=presentation.compile_views(run,json.dumps(spec),'')
    assert visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0]['subject']='990001'
    assert not visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0].pop('subject')
    for row in tab['rows']:
        row[1]='L'
    run.presentation=presentation.compile_views(run,json.dumps(spec|dict(vs='L')),'')
    assert not visual_delivery.outstanding(run)


def test_hand_filtered_metrics_and_hypothetical_opponent_are_distinct():
    from test_presentation import native
    tab=native("""SELECT batter, COUNT(*) FILTER (WHERE p_throws='L') AS left_n,
                  COUNT(*) FILTER (WHERE p_throws='R') AS right_n, COUNT(*) AS n
                  FROM pitches GROUP BY 1""",'batter left_n right_n n',
               [[990001+i,20,35,55] for i in range(9)])
    run=request(tab)
    spec=dict(kind='lineup',mode='hypothetical',ref='t0',rows=list(range(9)),vs='L')
    assert not views(run,spec|dict(metrics=['right_n']),spec|dict(metrics=['left_n','right_n']))
    run.presentation=presentation.compile_views(run,json.dumps(spec|dict(metrics=['n'])),'')
    run.task.visuals=[dict(kind='lineup',quote='order',count=1,measures_per_entry=1,members=[dict(vs='L')])]
    assert not visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0]['p_throws']='L'
    assert visual_delivery.outstanding(run)
    run.presentation=presentation.compile_views(run,json.dumps(spec|dict(metrics=['left_n'])),'')
    assert not visual_delivery.outstanding(run)
    run.presentation=presentation.compile_views(run,json.dumps(spec|dict(metrics=['left_n','n'])),'')
    assert visual_delivery.outstanding(run)


def test_two_hypothetical_sides_are_scenarios_without_measured_hands():
    run=request()
    q='Two proposed orders against left and right handed pitchers.'
    visual_delivery.record(run,q,[visual_delivery.VisualNeed(kind='lineup',quote='orders',count=2,
                           members=[dict(mode='proposed',vs=s) for s in ('L','R')])])
    spec=dict(kind='lineup',mode='proposed',order=player_names())
    run.presentation=presentation.compile_views(run,'\n'.join(json.dumps(spec|dict(vs=s)) for s in ('L','R')),'')
    assert not visual_delivery.outstanding(run)
    run.task.visuals[0]['members'][0]['p_throws']='L'
    assert visual_delivery.outstanding(run)


def test_single_retrosheet_participant_cannot_be_a_team_measure():
    run=measured("SELECT team,retro_id,SUM(hits) AS h FROM logs GROUP BY 1,2",
                 'team retro_id h',[['BOS','person01',14]])
    assert not views(run,dict(kind='team',year=2024,team='BOS',ref='t0',row=0,metrics=['h']))


def test_literal_unresolved_entry_requires_user_name_ambiguity_marker_and_unmeasured_explanation(monkeypatch):
    r=request()
    r.explanation=True
    r.task.question='Fantasy lineup with Example Batter and eight other players.'
    labels={'example batter':None,'other hitter':None,'example batter jr':[900003,'Example Batter Jr.']}
    monkeypatch.setattr(lineup_names,'lookup',lambda r:labels)
    order=['Example Batter',*player_names()[:8]]
    spec=dict(kind='lineup',mode='proposed',order=order)
    r.presentation=presentation.compile_views(r,json.dumps(spec),r.task.question)
    item,=r.presentation['items']
    ref=item['spec']['refs'][0]
    assert ref.startswith('supplied:')
    assert item['records'][ref]==dict(slot=1,nameOnly=True,name='Example Batter',player=None)
    assert lineups.proposal_context(r) is None
    r.task.visuals=[dict(kind='lineup',quote='lineup',count=1,members=[dict(subject='Example Batter')])]
    assert not visual_delivery.outstanding(r)
    r.task.visuals[0]['measures_per_entry']=1
    assert visual_delivery.outstanding(r)
    for name in ('Example Batter','Example Batter Jr.','Other Hitter'):
        assert not views(r,spec|dict(order=[name,*order[1:-1],order[0]]))
    r.task.question='Example Batter, Jr.'
    assert not views(r,spec)
    r.task.question='Example Batter'
    r.explanation=False
    assert not views(r,spec)
    r.explanation=True
    labels.clear()
    assert not views(r,spec)


def test_required_players_appear_in_both_alternative_orders():
    r=request()
    names=player_names()
    other=next(v[0] for k,v in identity.directory()[0].items() if k.startswith('player:') and v[0] not in names)
    r.task.visuals=[dict(kind='lineup',quote='cards',count=2,members=[dict(subject=n) for n in names])]
    v=dict(kind='lineup',mode='proposed',order=names)
    inv=list(reversed(names))
    for second,gap in ((inv,False),([other,*inv[1:]],True)):
        r.presentation=presentation.compile_views(r,'\n'.join(map(json.dumps,[v,v|dict(order=second)])),'')
        assert bool(visual_delivery.outstanding(r))==gap


def test_eleven_native_game_keys_preserve_the_starters():
    run=measured("""SELECT game_date, game_number, game_type, gid, team, opponent,
                           lineup_slot, player_id, retro_id, is_dh, is_pinch_hitter, COUNT(*) AS n
                    FROM logs WHERE lineup_order=1 GROUP BY 1,2,3,4,5,6,7,8,9,10,11""",
                    'game_date game_number game_type gid team opponent lineup_slot player_id retro_id is_dh is_pinch_hitter n',
                    [['2024-05-03',0,'R','ExampleGame','SEA','LAA',i,990000+i,'P'+str(i),i==4,False,1]
                     for i in range(9,0,-1)])
    option,=[s for s in presentation.selectors(run) if s['kind']=='lineup']
    assert option['mode']=='recorded'
    item,=views(run,option)
    assert item['spec']['refs'][3]=='player:990004' and item['records']['player:990004']['position']=='DH'


def test_dated_club_aliases_filter_conflicting_periods_and_ambiguous_markets():
    q='2008年在克利夫蘭和邁阿密的球隊徽章'
    assert [c['label'] for c in teams.badge_options(q)]==['Cleveland Indians','Florida Marlins']
    assert [c['team'] for c in teams.badge_options('2001年蒙特利尔、芝加哥和紐約洋基')]==['WSH','NYY']
    assert [c['team'] for c in teams.badge_options('2004 Expos, Athletics, Marlins')]==['WSH','ATH','MIA']
    assert not teams.badge_options('2018年蒙特利爾、芝加哥和紐約')
    assert not teams.badge_options('2010年魔鬼鱼')
    r=request()
    r.task.visuals=[dict(kind='team',quote='徽章',count=1,members=[dict(subject='邁阿密',year=2008)])]
    r.presentation=presentation.compile_views(r,json.dumps(dict(kind='team',team='MIA',year=2008)),q)
    assert not visual_delivery.outstanding(r)


def test_full_start_without_game_number_needs_proven_count_and_source_coverage():
    stmt="""SELECT game_date,team,lineup_slot,player_id,COUNT(*) AS n FROM logs
            WHERE lineup_order=1 AND team='MIN' AND lineup_slot BETWEEN 1 AND 9
            GROUP BY 1,2,3,4 ORDER BY lineup_slot"""
    rows=[['2024-07-22','MIN',i,990000+i,1] for i in range(1,10)]
    r=measured(stmt,'game_date team lineup_slot player_id n',rows)
    t=r.memory['native_tables']['t0']
    t['code']=stmt
    t['version'].update(relations=['logs'],partitions={'2024':{'logs':'c'*64}})
    spec=dict(kind='lineup',mode='recorded',ref='t0')
    item,=views(r,spec)
    assert item['spec']['game']['completeStart']
    rows[5][-1]=2
    assert not views(r,spec)
    rows[5][-1]=1
    rows.append(rows[0])
    assert not views(r,spec|dict(rows=list(range(9))))
    rows.pop()
    for sql in (stmt+' LIMIT 9',stmt+' OFFSET 1',stmt.replace('COUNT(*)','COUNT(player_id)'),
                stmt.replace('GROUP BY','AND player_id IS NOT NULL GROUP BY'),
                stmt.replace('ORDER BY','HAVING COUNT(*)=1 ORDER BY')):
        t['code']=sql
        assert not views(r,spec)
    t['code']=stmt
    t['version'].pop('partitions')
    assert not views(r,spec)


def test_native_join_preserves_approved_starter_identity_without_joined_measurements():
    run=recorded()
    tab=run.memory['native_tables']['t0']
    v=tab['version']
    native=v.pop('statistical')
    v['recorded_order']={**native,'metrics':{},'clauses':['Joined game selection'],
                         'scope':{**native['scope'],'game_type':'D'}}
    run.task.visuals=[dict(kind='lineup',quote='order',count=1,
                           members=[dict(mode='recorded',game_type='postseason')])]
    spec=dict(kind='lineup',mode='recorded',ref='t0')
    assert spec in presentation.selectors(run)
    run.presentation=presentation.compile_views(run,json.dumps(spec),'')
    assert not visual_delivery.outstanding(run)
    for code,due in [('D',False),('S',True),('W',True),('R',True)]:
        run.task.visuals[0]['members'][0]['game_type']=code
        assert bool(visual_delivery.outstanding(run))==due
    assert not views(run,spec|dict(metrics=['h']),spec|dict(mode='proposed',rows=list(range(9))),
                     dict(kind='team',team='ATH',year=2024,ref='t0',row=0,metrics=['h']))
    run.task.visuals[0]['members'][0]['game_type']='postseason'
    v['recorded_order']['scope']['game_type']='S'
    run.presentation=presentation.compile_views(run,json.dumps(spec),'')
    assert visual_delivery.outstanding(run)


@pytest.mark.parametrize('scenario,scope,expected', [
    ('June 12, 2024', {'game_type':'postseason'}, None),
    ('June 12, 2024', {'game_type':'W','game_type_quote':'June 12'}, None),
    ('the regular starters', {'game_type':'R'}, None),
    ('a regular-season game', {'game_type':'R'}, 'R'),
    ('the playoffs', {'game_type':'W'}, 'postseason'),
    ('季后赛', {'game_type':'S'}, 'postseason'),
    ('the NLCS', {'game_type':'postseason'}, 'L'),
    ('日本語のワールドシリーズ', {'game_type':'W'}, 'W'),
    ('the World Series after the NLCS', {'game_type':'W','game_type_quote':'World Series'}, 'W'),
    ('the spring training opener', {'game_type':'S'}, 'S'),
    ('la Serie Mundial', {'game_type':'W'}, 'W'),
])
def test_order_scope_requires_competition_anchor(scenario,scope,expected):
    run=recorded()
    q=f'Give an Oakland lineup card for {scenario}.'
    need=visual_delivery.VisualNeed(kind='lineup',quote='lineup card',
        members=[dict(subject='Oakland',mode='recorded',**scope)])
    visual_delivery.record(run,q,[need])
    member=run.task.visuals[0]['members'][0]
    assert 'game_type_quote' not in member and member.get('game_type')==expected
    selector=dict(kind='lineup',ref='t0',mode='recorded')
    run.presentation=presentation.compile_views(run,json.dumps(selector),q)
    assert bool(visual_delivery.outstanding(run))==(expected not in (None,'R'))


@pytest.mark.parametrize('suffix,separate',[
    ('',False),(' Include a badge.',True),(' Also a separate card for the club.',True),
    (' 再加一张球队徽章。',True),
])
def test_order_club_name_does_not_itself_request_a_badge(suffix,separate):
    run=recorded()
    q='Give Oakland a batting-order card for June 12, 2024.'
    member=dict(subject='Oakland',year=2024)
    order=visual_delivery.VisualNeed(kind='lineup',quote=q,members=[member])
    badge=visual_delivery.VisualNeed(kind='team',quote='Oakland',members=[member])
    visual_delivery.record(run,q+suffix,[badge,order])
    assert visual_delivery.requested(run)==({'team':1,'lineup':1} if separate else {'lineup':1})


def test_recorded_preview_uses_only_admitted_slots_and_positive_dh_flag():
    run=recorded()
    tab=run.memory['native_tables']['t0']
    tab['labels']={str(900000+i):f'Player {i}' for i in range(1,10)}
    rows=[dict(ref='t0',citation=1)]
    choices=presentation.selectors(run)
    lineups.annotate_starts(run,choices,rows)
    start,=rows[0]['recorded_starts']
    assert start==dict(team='Oakland Athletics',year=2024,
        game=dict(game_date='2024-06-12',game_number=1,game_type='R'),
        slots_1_to_9=[f'Player {i}' for i in range(1,10)],designated_hitter_slot=1)
    tab['rows'][-1][5]=False
    fresh=[dict(ref='t0',citation=1)]
    lineups.annotate_starts(run,choices,fresh)
    assert 'designated_hitter_slot' not in fresh[0]['recorded_starts'][0]
    for preview in (dict(ref='t0',citation=2),dict(ref='t0',citation=1,access='restricted'),dict(ref='t4',citation=1)):
        lineups.annotate_starts(run,choices,[preview])
        assert 'recorded_starts' not in preview
    preview=dict(ref='t0',citation=1)
    run.assessment.unreviewed=('t0',)
    lineups.annotate_starts(run,choices,[preview])
    assert 'recorded_starts' not in preview
    run.assessment.unreviewed=()
    tab['rows'][0][3]=1
    lineups.annotate_starts(run,choices,[preview])
    assert 'recorded_starts' not in preview
