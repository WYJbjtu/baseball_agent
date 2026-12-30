"""Requested comparisons are checked against actual publication bindings, not prose or counts."""
import json

import pytest

from ballagent import presentation, spatial, visual_delivery as delivery
from test_presentation import BOARD, PARK, native, request


def publish(run, *specs):
    run.event('objective_terminal', status='supported', reason='requirements_supported')
    run.presentation = presentation.compile_views(run, '\n'.join(map(json.dumps, specs)), run.task.question)
    return delivery.report(run)


def cards():
    t = native('SELECT pitcher, EXTRACT(YEAR FROM game_date) AS season, pitch_type, game_type, '
               'AVG(release_speed) AS speed FROM pitches GROUP BY 1,2,3,4',
               'pitcher season pitch_type game_type speed',
               [[123456,2020,'FF','R',92.], [234567,2021,'FF','R',94.], [123456,2021,'FF','R',91.],
                [234567,2020,'FF','R',96.], [234567,2021,'SL','R',89.], [234567,2021,'FF','D',93.]],
               [2020,2021])
    t['labels'] = {'234567':'Sample, José'}
    run = request(t)
    q = 'Compare Test Player in 2020 and Jose Sample in 2021 with regular-season four-seam player cards.'
    common = dict(role='pitcher', game_type='R', pitch_type='FF')
    delivery.record(run, q, [delivery.VisualNeed(kind='players', quote='player cards', members=[
        dict(subject='Test Player', year=2020, **common), dict(subject='Jose Sample', year=2021, **common)])])
    return run


@pytest.mark.parametrize('rows,gap', [([1,0],0), ([0,2],1), ([2,3],2), ([0,4],1), ([0,5],1), ([1],1)])
def test_identity_year_pitch_and_competition_are_bound_together(rows, gap):
    run = cards()
    receipt = publish(run, dict(kind='players', ref='t0', rows=rows))
    assert receipt['requested'] == {'players':2}
    assert receipt['delivered'] == {'players':len(rows)}
    assert receipt['missing'] == ({'players':gap} if gap else {})
    assert receipt['matched_items'] == ([] if gap == 2 else [0])
    absent=2-len(rows)
    assert receipt['absent'].get('players',0)==absent
    assert receipt['unconfirmed_scope'].get('players',0)==gap-absent
    assert not receipt['unconfirmed_plot']
    assert delivery.terminal(run)['status'] == ('partial' if gap else 'supported')
    assert 'Test Player' not in str(receipt) + str(run.events)
    assert delivery.outstanding(run) == (run.task.visuals if gap else [])


def test_unfinished_comparison_retries_keep_both_members_without_reusing_a_packet():
    prior = cards()
    publish(prior, dict(kind='players', ref='t0', rows=[1,2]))
    current = cards()
    delivery.record(current, 'Try again.', [], prior=delivery.outstanding(prior))
    current.presentation = prior.presentation
    assert delivery.report(current)['missing'] == {'players':2}  # wrong request
    receipt = publish(current, dict(kind='players',ref='t0',rows=[3]), dict(kind='players',ref='t0',rows=[1,0]))
    assert receipt['matched_items'] == [1] and not receipt['missing']


def test_unanchored_inferences_do_not_add_subjects_or_years():
    run = request()
    delivery.record(run, 'Show cards', [delivery.VisualNeed(kind='players', quote='cards',
                    members=[{'subject':'A Model Guess','year':2003}]),
                    delivery.VisualNeed(kind='trend', quote='chart')])
    assert run.task.visuals == [dict(kind='players', quote='cards', count=1)]


def test_followup_can_change_year_and_only_reuse_an_explicitly_selected_subject():
    run = cards()
    run.context.prior = {'subject_question':'Compare Test Player with 2023123 in 2020.'}
    q = 'Now show a 2021 card for him.'
    need = delivery.VisualNeed(kind='players',quote='card',members=[{'subject':'Test Player','year':2021},
                               {'subject':'2023','year':2023}])
    delivery.record(run, q, [need])
    assert run.task.visuals[0]['members'] == [{'year':2021}]
    delivery.record(run, q, [need], continuing=True)
    assert run.task.visuals[0]['members'] == [{'subject':'Test Player','year':2021}]
    assert publish(run, dict(kind='players',ref='t0',rows=[1]))['missing'] == {'players':1}
    assert not publish(run, dict(kind='players',ref='t0',rows=[2]))['missing']


def test_observation_identity_and_one_distinct_card_per_slot():
    run = request()
    run.published = [dict(scope={'player':name,'year':2024,'metric':'pitch_rows','role':'pitcher'},
                          value=10, player_id=i) for i, name in enumerate(('First Player','Other Player'), 100000)]
    q = 'Show one pitcher card for First Player, plus another 2024 card.'
    delivery.record(run, q, [delivery.VisualNeed(kind='players', quote='another 2024 card', members=[dict(year=2024)]),
                            delivery.VisualNeed(kind='players', quote='one pitcher card', members=[dict(subject='First Player')])])
    first = dict(kind='players', ref='o0')
    assert publish(run, first, first)['missing'] == {'players':1}
    assert not publish(run, first, dict(kind='players', ref='o1'))['missing']


def test_spatial_split_filters_and_frame_must_agree_in_each_selected_group():
    tab = dict(source='postgres',years=[2025],inputs=[],code='grouped',
               version={'spatial':dict(schema='plate-grid-1',zone='personal',groups=['stand','pitch_type'],
                                       filters={'game_type':['R']})}, columns=['stand','pitch_type',*spatial.COLUMNS],
               rows=[[s,p,*spatial.counts(10,9,[1]*9+[0]*99)] for s,p in [('L','FF'),('R','FF'),('R','SL')]])
    run = request(tab)
    delivery.record(run, 'Personal density panels by batting side, regular season 2025, FF', [
        delivery.VisualNeed(kind='density',quote='density panels',members=[dict(zone='personal',year=2025,
                            pitch_type='FF', stand=side, game_type='R') for side in ('L','R')])])
    spec = dict(kind='locations',ref='t0',display='density')
    assert not publish(run, dict(spec, rows=[1,0]))['missing']
    assert publish(run, dict(spec, rows=[0,2]))['missing'] == {'density':1}
    tab['version']['spatial']['zone'] = 'fixed'
    assert publish(run, spec)['missing'] == {'density':2}
    tab['version']['spatial']['zone'] = 'personal'
    tab['years'].append(2024)
    assert publish(run, spec)['missing'] == {'density':2}  # explicitly requested year not a pooled group


def test_all_trend_points_must_be_on_the_same_native_chart():
    sql = 'SELECT pitcher, EXTRACT(YEAR FROM game_date) AS season, AVG(release_speed) AS speed FROM pitches GROUP BY 1,2'
    tab = native(sql, 'pitcher season speed', [[123456,y,91.] for y in range(2022,2025)], range(2022,2025))
    run = request(tab)
    delivery.record(run, 'Trend for 123456, 2022 and 2024.', [delivery.VisualNeed(kind='trend', quote='Trend',
                    members=[{'subject':'123456','year':y} for y in (2022,2024)])])
    spec = dict(kind='trend',ref='t0',metrics=['speed'])
    assert publish(run, dict(spec, rows=[0,1]), dict(spec, rows=[1,2]))['missing'] == {'trend':1}
    assert not publish(run, spec)['missing']


def test_a_generic_request_cannot_also_consume_the_only_requested_specific_diagram():
    run = request()
    delivery.record(run, 'Draw one extra diagram and a field board.', [
        delivery.VisualNeed(kind='board', quote='extra diagram'),
        delivery.VisualNeed(kind='field', quote='field board')])
    assert publish(run, BOARD)['missing'] == {'board':1}
    zone = dict(kind='board', view='zone', title='Illustrative', marks=[dict(type='point', at=[.1,.1])])
    assert not publish(run, BOARD, zone)['missing']


def test_venue_and_distinct_graphics_not_interchangeable():
    run = request()
    delivery.record(run, '2025 Fenway Park profile and field diagram', [
        delivery.VisualNeed(kind=kind, quote=quote, members=[{'subject':'Fenway Park','year':2025}])
        for kind,quote in [('park','profile'),('field','diagram')]])
    assert not publish(run, PARK, BOARD)['missing']
    assert publish(run, dict(PARK,park='NYY@2025'),BOARD)['missing'] == {'park':1}
    assert publish(run, PARK,dict(BOARD,park=None))['missing'] == {'field':1}



@pytest.mark.parametrize('kind',['bars','relationship','trend'])
@pytest.mark.parametrize('phrase',['Include one clear chart.', '请附上一张图表。'])
def test_generic_chart_is_satisfied_by_a_delivered_python_figure(kind,phrase):
    from test_native_deepseek import image_run
    run,_=image_run()
    q='Compare regular season results in 2025. '+phrase
    need=delivery.VisualNeed(kind=kind,quote=phrase,
                             members=[dict(game_type='R',year=2025)])
    delivery.record(run,q,[need])
    assert run.task.visuals==[dict(kind='chart',count=1,quote=need.quote)]
    assert delivery.delivered(run)=={'python':1}
    assert not delivery.outstanding(run)
    run.memory=None
    assert delivery.outstanding(run)==run.task.visuals


@pytest.mark.parametrize('kind,phrase',[
    ('bars','bar chart'),('trend','line chart'),('relationship','scatter chart'),
    ('trend','chart of both series'),('bars','chart for each club'),('bars','chart with one value per team'),
])
def test_short_quote_does_not_weaken_an_explicit_graphic(kind,phrase):
    from test_native_deepseek import image_run
    run,_=image_run()
    q='Compare results in 2025 and include a '+phrase+'.'
    need=delivery.VisualNeed(kind=kind,quote='chart',members=[dict(year=2025)])
    delivery.record(run,q,[need])
    assert delivery.outstanding(run)==[dict(kind=kind,quote='chart',count=1,members=[dict(year=2025)])]
