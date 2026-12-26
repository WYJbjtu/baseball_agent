"""Synthetic turns at the evidence, compilation, worker and delivery boundaries."""
import asyncio
import json

import pytest

from ballagent import agent, api, artifacts, lab, presentation, product, spatial, telemetry, visual_delivery
from ballagent.stores import ConversationStore
from test_presentation import BOARD, PARK, native, request, views
from test_research_desk import desk
from test_spatial import work


@pytest.mark.parametrize('choice,expected', [('none', 'partial'), ('invalid', 'partial'),
                                              ('subset', 'partial'), ('both', 'supported')])
def test_explicit_cards_survive_delegation_but_prose_is_not_completion(desk, choice, expected):
    run = product.Limits().run()
    q = 'Show two player cards comparing 2021 regular season pitch speed.'
    calls = []

    async def roles(role, prompt, data, schema, r):
        calls.append(role)
        if role == 'semantic_interpreter':
            return schema(intent=q, outcome='Two measured cards', depth='Season comparison',
                          visuals=[dict(quote='two player cards', kind='players', count=2),
                                   dict(quote='not a user quote', kind='trend')])
        if role == 'orchestrator':
            return schema() if data['phase']=='initialize' else schema(action='finalize',reason='sufficient_evidence')
        assert data['requested_visuals_minimum'] == {'players':2}
        if role == 'planner':
            assert 'Native presentation' in prompt
            return schema(analysis='Compare the two means')
        if role == 'analytics':
            assert 'zone:"fixed"' in prompt and 'execute_python' in prompt and 'COUNT(field)' in prompt
            return schema(tool='execute_sql', years=[2021], complete_on_success=True,
                          sql="SELECT pitcher, AVG(release_speed) AS speed, COUNT(release_speed) AS n FROM pitches WHERE game_type='R' GROUP BY pitcher")
        if role == 'judge':
            assert data['analysis_tables'][0]['total_rows'] == 2
            return schema(findings={'o0':['t0']})
        assert role == 'composer'
        card = dict(kind='players', ref='t0')
        assert card in data['presentation_options_not_evidence']['compatible_selectors']
        if choice == 'invalid':
            card['metrics'] = ['unrecognized_private_alias']
        if choice == 'subset':
            card['rows'] = [0]
        return schema(answer='Useful measurements [1].' + ('' if choice == 'none' else '\n:::visuals\n'+json.dumps(card)))

    answer = asyncio.run(agent.ask(q, root=desk, run=run, call=roles))
    assert calls == ['semantic_interpreter','orchestrator','planner','analytics','judge','orchestrator','composer']
    assert answer.startswith('Useful measurements [1].') and ':::visuals' not in answer
    assert run.task.status == 'supported'  # evidence remains usable
    inspector = api.activity(run)['visuals']
    assert inspector['judge'] == inspector['admitted'] == inspector['composer'] == ['t0']
    assert 't0 players' in inspector['available'] and inspector['requested'] == {'players':2}
    assert visual_delivery.terminal(run)['status'] == telemetry.summary(run)['outcome'] == expected
    assert inspector['missing'] == ({} if choice == 'both' else {'players':1 if choice == 'subset' else 2})
    assert 'unrecognized_private_alias' not in str(inspector) and q not in str(inspector)
    if choice == 'invalid':
        assert inspector['rejected'] == ['players t0: metric column not found']
    if choice == 'none':
        assert not inspector['selected'] and not inspector['rejected']
    store = ConversationStore(); store.commit('here',q,run)
    assert store.get('here')['conversation_context']['status'] == expected
    assert store.artifact('here',run.id,'t0') and not store.artifact('other',run.id,'t0')


def test_user_scoped_numeric_id_can_label_a_card_without_establishing_a_name(tmp_path):
    w=work(tmp_path,[dict(release_speed=91.5)])
    w.run.entity_candidates={}
    w.question='Pitch speed card for pitcher 123456'
    action=lab.Action(tool='execute_sql',years=[2021],sql='SELECT AVG(release_speed) AS v, COUNT(release_speed) AS n FROM pitches WHERE pitcher=123456')
    table=w.run.tables[lab.dispatch(action,w,{})['ref']]
    assert 'subjects' not in table['version']
    item,=views(request(table),dict(kind='players',ref='t0'))
    card=item['records']['t0:0']
    assert card['player']==123456 and card['name']=='MLBAM 123456' and card['metrics']['m0']['n']==1


def test_actual_worker_projection_and_no_inferred_debt_for_optional_selection():
    run = request()
    run.event('objective_terminal', status='explained', reason='explanation')
    suffix = '\n'.join(['```json',json.dumps(PARK),json.dumps(BOARD | {'title':'<hidden>'}),
                         '{"kind":"secret","raw":"hidden"}', '{not JSON', ':::'])
    plan = presentation.compile_views(run, suffix, 'Explain')
    # As with an interrupted worker, compilation is not the packet.
    parent = product.Limits().run(); parent.id=run.id; parent.events=list(run.events)
    receipt = api.activity(parent)['visuals']
    assert receipt['compiled'] == ['park'] and not receipt['delivered']
    assert len(receipt['rejected']) == 3 and 'secret' not in str(receipt) and 'hidden' not in str(receipt)
    assert visual_delivery.terminal(parent)['status'] == 'explained'
    parent.presentation = plan
    visual_delivery.record(parent,'Draw a diagram',[visual_delivery.VisualNeed(kind='field',quote='diagram')])
    assert visual_delivery.terminal(parent)['status'] == 'partial'
    assert api.activity(parent)['visuals']['delivered'] == {'park':1}


def test_trend_does_not_substitute_for_cards_or_pay_twice_for_a_repeated_row():
    t=native('SELECT pitcher, EXTRACT(YEAR FROM game_date) AS season, AVG(release_speed) AS speed FROM pitches GROUP BY 1,2',
             'pitcher season speed',[[123456,2020,93.],[123456,2021,95.]], [2020,2021])
    r=request(t)
    r.event('objective_terminal',status='supported',reason='requirements_supported')
    visual_delivery.record(r,'Two cards please',[visual_delivery.VisualNeed(kind='players',quote='Two cards',count=2)])
    trend=dict(kind='trend',ref='t0',metrics=['speed'])
    card=dict(kind='players',ref='t0',rows=[0])
    r.presentation=presentation.compile_views(r,'\n'.join(map(json.dumps,[trend,card,card])), '')
    assert visual_delivery.delivered(r)=={'trend':1,'players':1}
    assert visual_delivery.report(r)['missing']=={'players':1}
    assert visual_delivery.terminal(r)['reason']=='presentation_incomplete'
    r.event('objective_terminal',status='unanswered',reason='no_feasible_path')
    assert visual_delivery.terminal(r)['status']=='unanswered'


def test_png_delivery_is_distinct_from_native_selection_and_provisional_material():
    r = request()
    r.memory = {'native_tables': {'t0':{},'t1':{}},'analytical_focus':{'tables':[
        {'ref':'t0','figure':{'sha256':'same'}},{'ref':'t1','figure':{'sha256':'same'}},
        {'ref':'t2','figure':{'sha256':'not retained'}}]}}
    r.event('analysis_result',ref='t3',figure=True,local_only=True)
    assert visual_delivery.delivered(r) == {'python':1}
    assert visual_delivery.missing({'chart':1,'heat':1},visual_delivery.delivered(r)) == {'heat':1}
    assert visual_delivery.report(r)['acquired'] == ['t3 PNG (local only)']
    r.assessment.unreviewed = ('t2',)
    assert not views(r,dict(kind='locations',ref='t2'))
    assert 'provisional' in visual_delivery.report(r)['rejected'][0]


def test_field_routes_occupancy_coverage_and_alternatives_are_independent():
    # Live grounder, one out: SS to 2B (force), pivot to first. If first
    # gets the batter first, covering second instead needs a tag on R1.
    board = dict(kind='board',view='field',focus='infield',occupied=['1B'],after=1,
                 title='Possible turn',marks=[dict(type='marker',at='SS',label='6'),
                 dict(type='marker',at='F4',label='4'),dict(type='marker',at='F3',label='3'),
                 dict(type='arrow',action='move',points=['F4','2B']),dict(type='arrow',action='move',points=['F3','1B']),
                 dict(type='arrow',action='throw',points=['SS','2B']),dict(type='arrow',action='throw',points=['2B','1B']),
                 dict(type='route',points=['1B','2B']),dict(type='route',points=['H','1B']),
                 dict(type='marker',at=[0,120],label='R1')])
    alternative = dict(board,focus='action',after=3,title='First first: tag required',
        marks=[dict(type='arrow',action='throw',points=['SS','1B']),
               dict(type='arrow',action='throw',points=['1B','2B']),dict(type='runner',at='1B',label='R1')])
    r = request()
    turn, tag = views(r, board,dict(board,occupied=[]),alternative)
    assert (turn['after'],tag['after']) == (1,3)
    spec = turn['spec'];marks=spec['marks']
    assert spec['focus']=='infield' and tag['spec']['focus']=='action'
    assert marks[3]['points'][0] != marks[3]['points'][1] == marks[5]['points'][1] == marks[6]['points'][0]
    assert marks[4]['points'][1] == marks[6]['points'][1] == marks[8]['points'][1]
    assert [m['label'] for m in marks if m['type']=='runner'] == ['R1','BR']
    assert sum(m.get('label')=='R1' for m in marks) == 1
    assert marks[7]['action']=='run' and marks[7]['dashed']
    assert 'empty base' in visual_delivery.report(r)['rejected'][0]
    assert not views(r, dict(board,occupied=['1B','1B']),dict(board,focus='guess'),
                     dict(board,marks=[marks[7]]),dict(board,marks=[dict(type='route',points=['H','3B'])]),
                     dict(board,marks=[dict(type='route',points=['1B','2B'])]*2),dict(board,view='zone'),
                     dict(board,marks=[dict(type='route',points=['1B','H'])]),
                     dict(board,marks=[dict(type='marker',at='2B',label='R2')]))


def test_relay_leg_endpoints_covering_fielders_and_runner_leads():
    relay = dict(BOARD, occupied=['1B'], focus='full', marks=[
        dict(type='throw', points=['LF',[-80,116]]),
        dict(type='move', points=['SS',[-80,116]]),
        dict(type='throw', points=[[-80,116],'H'], dashed=True),
        dict(type='route', points=['1B','2B','3B','H']),
        dict(type='runner', at=[56,72], label='R1')])
    item, = views(request(),relay)
    a,b,c,d,*badges = item['spec']['marks']
    assert a['points'][1] == b['points'][1] == c['points'][0]
    assert c['points'][1] == d['points'][-1] == [0,0]
    assert not c['dashed'] and c['ink']=='brick' and b['action']=='move' and b['ink']=='blue'
    assert [(m['type'],m['label']) for m in badges] == [('runner','R1'),('marker','LF'),('marker','SS')]
    assert not views(request(),dict(relay,occupied=[]),
                     dict(relay,marks=[dict(type='throw',action='move',points=['LF','H'])]),
                     dict(relay,marks=[dict(type='runner',label='R2',at=[0,125])]))


def test_named_pivot_follows_coverage_but_badges_and_bases_do_not_move():
    moves = [dict(type='move',points=['F4','2B']), dict(type='throw',points=['F6','F4']),
             dict(type='move',points=['F3','1B']), dict(type='throw',points=['F4','F3']),
             dict(type='marker',at='SS',label='6'),dict(type='route',points=['1B','2B'])]
    item, = views(request(),dict(BOARD,marks=moves,occupied=['1B']))
    a,b,c,d,short,route,*badges = item['spec']['marks']
    assert a['points'][-1] == b['points'][-1] == d['points'][0] == route['points'][-1]
    assert c['points'][-1] == d['points'][-1] == route['points'][0]
    assert b['points'][0] == short['at']
    assert {m['label']:m['at'] for m in badges if m['type']=='marker'} == {'F4':a['points'][0],'F3':c['points'][0]}


def test_verified_rank_is_only_a_badge_and_post_suffix_text_is_not_exposed():
    tab=native('SELECT pitcher, AVG(release_speed) AS speed, COUNT(release_speed) AS n, '
               'RANK() OVER (ORDER BY AVG(release_speed) DESC) AS position FROM pitches GROUP BY pitcher',
               'pitcher speed n position',[[123456,95.,10,1]])
    r=request(tab)
    card=dict(kind='players',ref='t0',metrics=['position','speed'])
    plan=presentation.compile_views(r,json.dumps(card)+'\n:::\nprivate trailing text','')
    record=plan['items'][0]['records']['t0:0']
    assert record['rank']==1 and len(record['metrics'])==1 and record['metrics']['m0']['n']==10
    assert 'withheld' in visual_delivery.report(r)['rejected'][0] and 'private' not in str(r.events)
    assert not views(r,dict(card,metrics=['position']),dict(card,metrics=[dict(column='position',unit='mph'),'speed']))


def grid(n):
    return dict(source='postgres',years=[2025],inputs=[],code='grouped',
                version={'spatial':dict(schema='plate-grid-1',zone='personal',groups=['inning'],filters={})},
                columns=['inning',*spatial.COLUMNS],
                rows=[[i,*spatial.counts(45,40,[0]*15+[i]+[0]*92)] for i in range(1,n+1)])


def test_shared_scale_and_exact_group_order_across_bounded_pages():
    r = request(grid(8));spec = dict(kind='locations',ref='t0',display='density',after=2)
    a,b = views(r,spec)
    assert [len(v['records']) for v in (a,b)] == [4,4]
    assert all(v['spec']['sharedMax'] == .2 and v['after']==2 and v['spec']['pages']==2 for v in (a,b))
    assert list(a['records'])+list(b['records']) == [f't0:{i}' for i in range(8)]
    assert all(g['plane']=='front' for g in b['records'].values())
    x,y=views(r,dict(spec,rows=[3,1]),dict(spec,rows=[2,0],after=4))
    assert list(x['records'])==['t0:3','t0:1'] and y['after']==4
    r.presentation=presentation.compile_views(r,json.dumps(spec),'')
    assert visual_delivery.delivered(r)=={'density':8}
    assert len(views(request(grid(36)),spec))==6
    assert not views(request(grid(37)),spec)
    park,=views(request(grid(36)),PARK,spec)
    assert park['spec']['kind']=='park'  # never silently truncate a comparison
    page,=artifacts.review_views({'t0':grid(8)},24000)
    assert len(page['location_summary'])==8 and page['complete'] and 'rows' not in page
    page,=artifacts.review_views({'t0':grid(36)},3200)
    assert 0 < page['next_offset']==len(page['location_summary'])<36 and not page['complete']


def test_larger_card_comparisons_retain_all_bindings_in_compact_groups():
    t=native('SELECT pitcher, AVG(release_speed) AS speed FROM pitches GROUP BY pitcher',
             'pitcher speed',[[123456+i,84+i] for i in range(12)])
    batches=views(request(t),dict(kind='players',ref='t0',after=1))
    assert len(batches)==2 and all(v['spec']['compact'] and v['after']==1 for v in batches)
    assert [rec['player'] for v in batches for rec in v['records'].values()]==list(range(123456,123468))


def test_alignment_depth_and_role_labels_define_true_starts_before_moves():
    board=dict(BOARD,phase='alignment',outs=1,marks=[
        dict(type='throw',points=['F5','F4']),
        dict(type='move',points=['F4','2B']),
        dict(type='throw',points=['F4','F3']),
        dict(type='marker',at=[-40,64],label='5'),
        dict(type='marker',at='F4',label='4',depth=.6),
        dict(type='marker',at='F3',label='3',depth=.72)])
    item,=views(request(),board)
    spec=item['spec']
    assert spec['phase']=='alignment' and spec['outs']==1
    first,move,last,third,second,corner=spec['marks']
    assert first['points'][0]==third['at']==[-40,64]
    assert first['points'][1]==move['points'][0]==second['at']==[32.4,84.6]
    assert move['points'][1]==last['points'][0]==[0,127.28]
    assert last['points'][1]==corner['at']==[59.76,64.08]
    assert not presentation.same_component(board,dict(board,phase='play'))
    assert not presentation.same_component(board,dict(board,outs=2))


def test_starting_alignment_excludes_foul_ground_but_catcher_and_live_play_remain_possible():
    mark=dict(type='marker',label='LF',at=[-205,170])
    board=dict(BOARD,marks=[mark])
    r=request()
    assert not views(r,board,dict(board,phase='alignment'),dict(board,marks=[mark|dict(label='5')]),
                     dict(board,phase='play',outs=3),dict(board,marks=[mark|dict(depth=.7)]))
    assert len(views(r,dict(board,phase='play'),dict(board,marks=[dict(type='marker',label='C',at=[0,-8])]),
                     dict(board,marks=[dict(type='move',points=['F5',[-66,36]])])))==3
    assert not views(r,dict(board,view='zone',phase='play',marks=[dict(type='point',at=[.2,.2])]),
                     dict(board,marks=[dict(type='marker',at=[-30,99],label='6'),
                                       dict(type='marker',at=[-55,140],label='SS')]))


@pytest.mark.parametrize('alias,name', [('F1','P'),('F2','C'),('F6','SS'),('F7','LF'),('F8','CF'),('F9','RF')])
def test_numbered_position_shares_start_with_named_position(alias,name):
    marker=dict(type='marker',at=alias,label=alias)
    if name not in ('P','C'):
        marker['depth']=.9
    item,=views(request(),dict(BOARD,marks=[marker,dict(type='throw',points=[name,'1B'])]))
    start,throw=item['spec']['marks']
    assert start['at']==throw['points'][0]


@pytest.mark.parametrize('phrase,suffix,required',[
    ('a brief comparison','',False),
    ('compare them side by side','',False),
    ('comparison graphic','',True),
    ('a comparison','. Plot the series.',True),
    ('图表 comparison','',True),
])
def test_comparison_is_not_itself_an_explicit_plot(phrase,suffix,required):
    run = request()
    need = visual_delivery.VisualNeed(quote=phrase,kind='chart')
    visual_delivery.record(run,phrase+suffix,[need])
    assert bool(visual_delivery.requested(run)) == required
