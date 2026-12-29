"""The native evidence owns values. An editorial title can only describe a display."""
from copy import deepcopy

import pytest

from ballagent import artifacts, presentation, sql_tools
from test_presentation import native, request, views


def dictionary(sql, relation):
    tree = sql_tools.compile_query(sql, 'parquet', {relation})[2]
    return artifacts.bindings(sql_tools.display_bindings(tree)).get('source_fields', {})


def test_single_source_dictionary_preserves_operator_and_field_even_with_misleading_aliases():
    hints = dictionary('SELECT MAX(avg) AS ops, AVG(ops) AS avg, '
                       'SUM(pa) + 1 AS credited FROM player_batting_seasons', 'player_batting_seasons')
    assert hints['ops'] == dict(source='player_batting_seasons.avg',
                                label='Maximum of batting average', unit='hits per AB')
    assert hints['avg']['label'] == 'Mean of on-base plus slugging'
    assert 'credited' not in hints
    for source, name in [('game_summaries', 'home club runs'), ('player_batting_seasons', 'home runs')]:
        assert dictionary(f'SELECT SUM(home_runs) AS x FROM {source}', source)['x']['label'] == 'Sum of ' + name
    assert not dictionary('WITH x AS (SELECT 1 AS avg FROM player_batting_seasons) '
                          'SELECT MAX(avg) AS ops FROM x', 'player_batting_seasons')


def counts():
    return native('''SELECT pitcher, COUNT(*) AS games, COUNT(game_pk) AS ab,
        COUNT(DISTINCT game_pk) AS player_count, COUNT_IF(balls >= 2) AS pa
        FROM pitches GROUP BY pitcher''', 'pitcher games ab player_count pa',
        [[123456, 32, 32, 4, 7], [654321, 40, 40, 5, 10]])


def test_count_labels_and_units_follow_operands_not_aliases_or_display_hints():
    tab = counts()
    run = request(tab)
    card, = views(run, dict(kind='players', ref='t0', metrics=[
        dict(column='games', unit='games'), 'ab', 'player_count', dict(column='pa', unit='PA')]))
    metrics = list(card['records']['t0:0']['metrics'].values())
    assert [m['label'] for m in metrics] == [
        'row count', 'Rows with MLB game ID', 'Distinct MLB game ID values', 'Qualifying rows']
    assert [m['value'] for m in metrics] == [32, 32, 4, 7]
    assert not any(m['unit'] for m in metrics)
    chart, = views(run, dict(kind='chart', display='bars', ref='t0', metrics=['pa']))
    metric, = chart['spec']['metrics']
    assert metric['column'] == 'pa' and metric['label'] == 'Qualifying rows'
    assert metric['definition'] == 'COUNT_IF(balls >= 2)'


@pytest.mark.parametrize('bad', ['AVG', 'Plate appearances', 'Games', 'COUNT(*)', 'x_y', '90 mph',
                                 'x' * 33, '<tag>', ['value'], {'column': 'not a title'}, 'a\nb'])
def test_optional_editorial_text_cannot_change_a_native_measure(bad):
    tab = counts()
    initial = deepcopy(tab)
    run = request(tab)
    selector = dict(kind='players', ref='t0', metrics=['games', 'pa'])
    card, = views(run, dict(selector, custom_labels={'games': 'Distinct outings', 'pa': bad}))
    assert card == views(run, selector)[0]
    assert tab == initial


def test_custom_name_is_scoped_to_one_view_and_suppressed_for_private_material():
    tab = counts()
    initial = deepcopy(tab)
    run = request(tab)
    selector = dict(kind='chart', ref='t0', display='bars', metrics=['pa'])
    titled = dict(selector, custom_labels={'pa': 'Deep counts'})
    custom, ordinary = views(run, titled, selector)
    assert custom['spec']['metrics'][0]['label'] == 'Custom · Deep counts'
    assert ordinary['spec']['metrics'][0]['label'] == 'Qualifying rows'
    assert custom['records'] == ordinary['records']
    assert not presentation.same_component(titled, selector)
    run.assessment.private_lines = {1: 'Protected wording'}
    assert views(run, titled) == [ordinary]
    assert tab == initial
    tab['local_only'] = True
    assert not views(run, titled)


def test_no_arbitrary_prefix_or_axis_pair_and_explicit_choice_keeps_independent_measure():
    run = request(counts())
    assert not views(run, dict(kind='players', ref='t0'))
    assert not any(v.get('display') == 'scatter' for v in presentation.selectors(run))
    card, = views(run, dict(kind='players', ref='t0', metrics=['missing', 'pa'],
                           custom_labels={'pa': 'Deep counts'}))
    value, = card['records']['t0:0']['metrics'].values()
    assert (value['label'], value['value']) == ('Custom · Deep counts', 7)
    scatter, = views(run, dict(kind='chart', display='scatter', ref='t0', metrics=['pa', 'ab']))
    assert [m['column'] for m in scatter['spec']['metrics']] == ['pa', 'ab']
    assert not views(run, dict(kind='players', ref='t0', metrics=['pa', 'pitcher']))


def test_rank_criterion_at_end_of_wide_result_can_supply_an_unambiguous_default():
    tab = native('''WITH stats AS (
        SELECT pitcher, COUNT(*) AS seen, COUNT(game_pk) AS tagged, COUNT(DISTINCT game_pk) AS ids,
        AVG(release_speed) AS last_metric FROM pitches GROUP BY 1)
        SELECT *, RANK() OVER (ORDER BY last_metric DESC) AS rank FROM stats''',
        'pitcher seen tagged ids last_metric rank', [[123456, 32, 32, 4, 88.1, 1]])
    card, = views(request(tab), dict(kind='players', ref='t0'))
    row = card['records']['t0:0']
    value, = row['metrics'].values()
    assert (value['label'], value['value'], row['rank']) == ('mean pitch speed', 88.1, 1)


def test_only_a_current_supported_finding_can_guide_metric_selection():
    from ballagent import product
    from ballagent.domain import Contribution, ResearchReview

    run = request(counts())
    run.product_meter = product.Limits().run().product_meter
    run.tables = run.memory['native_tables']
    run.assessment.ref_citations = {'t0': 1}
    run.task.assessments.append({'id': 1, 'conflicts': []})
    workspace = run.workspace
    workspace.submit(run, 'analytics', [Contribution(
        text='Compare deep counts with total decisions.', evidence=['t0'], details={'metrics': 'pa, games'})])
    selector = dict(kind='players', ref='t0')
    assert not views(run, selector)

    def review(revision, status):
        workspace.projected(run, 'judge', dict(research_contributions=[dict(id='f0', revision=revision)]))
        workspace.assess(run, [ResearchReview(id='f0', revision=revision, status=status,
                                              basis='Checked count definitions')])

    review(1, 'supported')
    offers = presentation.selectors(run)
    assert dict(selector, metrics=['pa', 'games']) in offers
    assert dict(kind='chart', display='scatter', ref='t0', metrics=['pa', 'games']) in offers
    for choice, expected in [(selector, ['pa', 'games']), (dict(selector, metrics=['ab']), ['ab'])]:
        card, = views(run, choice)
        assert [m['column'] for m in card['records']['t0:0']['metrics'].values()] == expected

    workspace.submit(run, 'analytics', [Contribution(
        op='correct', target='f0', base=1, text='Use the distinct ID count.',
        evidence=['t0'], details={'metrics': 'player_count'}, basis='Avoid duplicate IDs')])
    assert not views(run, selector)
    review(2, 'unsupported')
    assert not views(run, selector)
    review(2, 'supported')
    card, = views(run, selector)
    assert card['records']['t0:0']['metrics']['m0']['column'] == 'player_count'
    run.tables['t0']['local_only'] = True
    assert not views(run, selector)
