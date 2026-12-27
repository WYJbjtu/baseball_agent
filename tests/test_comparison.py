"""Synthetic SQL fixtures through review, article and chart."""
import json

import pytest

from ballagent import artifacts, comparison, model, product, product_composer, prompts, serving
from ballagent.runtime import Stop
from test_foundation import staged
from test_presentation import native, request, views
from test_statistical_visuals import shares
from tools import ablation_composition as study


def annual():
    tab = native(
        """SELECT game_year, pitch_type, AVG(release_speed) AS v, COUNT(release_speed) AS n
           FROM pitches WHERE game_type='R' GROUP BY 1,2""", 'game_year pitch_type v n',
        [[2021, 'SI', 93., 9], [2021, 'FF', 92., 17],
         [2022, 'FF', 93., 10], [2022, 'SI', 92., 18],
         [2023, 'FF', None, 0], [2023, 'SI', 94., 6],
         [2024, 'FF', 93., 21], [2024, 'SI', 93., 9]], (2021, 2022, 2023, 2024))
    return dict(tab, inputs=[], code='native')


def test_comparisons_use_identical_native_operands_samples_and_keys_as_chart():
    tab = annual()
    series = comparison.checked('t0', tab)
    by_pitch, by_year = series
    assert by_pitch['varying'] == 'pitch_type' and by_pitch['grain'] == 'pitches'
    assert by_pitch['difference_unit'] == 'mph' and 'non-null' in by_pitch['weighting']
    a, b, missing, tie = by_pitch['groups']
    assert a['fixed'] == {'game_year': 2021} and a['second_minus_first'] == 1
    assert a['higher'] == 'second' and b['higher'] == 'first' and b['second_minus_first'] == -1
    assert a['absolute_gap'] == b['absolute_gap'] == 1
    assert a['widest_rank'] == b['widest_rank'] == 1
    assert tie['narrowest_rank'] == 1 and tie['widest_rank'] == 3 and tie['higher'] == 'tie'
    assert missing['missing_rows'] == [4] and 'higher' not in missing and 'widest_rank' not in missing
    assert by_year['varying'] == 'game_year'
    ff = next(g for g in by_year['groups'] if g['fixed'] == {'pitch_type': 'FF'})
    assert ff['adjacent_ranks'] == [dict(higher_rows=[2, 6], lower_rows=[1], higher_minus_lower=1)]
    assert [v['descending_rank'] for v in ff['operands']] == [3, 1, None, 1]
    curve, = views(request(tab), dict(kind='chart', ref='t0', display='lines', metrics=by_pitch['chart_metrics']))
    for group in by_pitch['groups']:
        for cell in group['operands']:
            point = curve['records'][f"t0:{cell['row']}"]
            assert point['year'] == group['fixed']['game_year']
            assert point['group'] == 'pitch type=' + cell['key']
            assert point['values'] == [dict(value=cell['value'], n=cell['n'])]


def test_conditional_shares_and_mathematical_ties_are_not_display_rounding():
    tab = shares("COUNT_IF(stand='L')", "COUNT_IF(stand='R')", 'COUNT(*)')
    tab['rows'] = [[2018, 1, 2, 10, .1, .2], [2019, 3, 4, 10, .3, .4]]
    item, left, right = comparison.checked('t0', tab)
    assert [g['narrowest_rank'] for g in item['groups']] == [1, 1]
    assert [g['second_minus_first'] for g in item['groups']] == [10, 10]
    assert item['difference_unit'] == 'percentage points' and item['value_unit'] == 'fraction'
    assert item['groups'][0]['operands'][0]['counts'] == dict(numerator=1, denominator=10, columns=['ca', 'n'])
    assert left['groups'][0]['fixed'] == {'stand': 'L'} and right['groups'][0]['fixed'] == {'stand': 'R'}
    tab['rows'][0][1] = 5
    assert all('x' not in s['chart_metrics'] for s in comparison.checked('t0', tab))


def test_ratio_without_operands_is_never_a_count():
    tab = native("""SELECT game_year, COUNT(launch_speed)/NULLIF(COUNT(*),0) AS r
                    FROM pitches GROUP BY game_year""",
                 'game_year r', [[2021, .5], [2022, .75]], (2021, 2022))
    assert not comparison.checked('t0', tab)


def test_only_registered_comparable_complete_groups():
    t = annual()
    for change in (dict(local_only=True), dict(inputs=['t9']), dict(source='python'),
                   dict(version=dict(t['version'], binding_warning='conflicting arms')),
                   dict(rows=t['rows'] * 2), dict(rows=t['rows'] * 6)):
        assert comparison.checked('t0', t | change) == []
    run = product.Limits().run()
    run.tables = {'t0': t}
    for end, room in ((1, 9999), (20, 100)):
        view = artifacts.preview('t0', t, limit=end)
        projected, tokens = comparison.enrich(run, 'judge', [view], room)
        assert projected == [view] and not tokens
    t['rows'][0][-1] = 0
    assert not comparison.checked('t0', t)


def test_judge_and_writer_admission_and_actual_composer_compilation(staged, monkeypatch):
    monkeypatch.setenv('BASEBALL_ARCHIVE', str(staged))
    monkeypatch.setenv('BASEBALL_KNOWLEDGE_ENABLED', '0')
    for key in serving.OFF:
        monkeypatch.setenv(key, '0')
    case = dict(question='Compare the observed classifications.',
                queries=[dict(years=[2021], sql="SELECT pitch_type, COUNT(*) AS n FROM pitches "
                              "WHERE pitch_type IN ('CH','SI') GROUP BY pitch_type ORDER BY pitch_type")])
    tables, case['packet_hash'] = study.materialize(case)
    r = product.Limits().run()
    r.tables = tables
    data = dict(analysis_tables=artifacts.review_views(tables, 10000))
    projected = prompts.Prompts(r, None, {}).project('judge', data, product_composer.Article)
    expected = projected['analysis_tables'][0]['checked_comparisons']
    pair = expected[0]['groups'][0]
    assert '{{pair:' in pair['insert']
    assert 'checked_comparisons' not in data['analysis_tables'][0]

    async def reply(role, prompt, payload, schema, run):
        if schema is product_composer.Proofread:
            return schema()
        assert schema is product_composer.Article
        assert payload['analysis_tables'][0]['checked_comparisons'] == expected
        return schema(answer='Count ' + pair['insert'] + '\n:::visuals\n' + json.dumps(
            dict(kind='chart', ref='t0', metrics=['n'], display='bars')))

    monkeypatch.setattr(model, 'complete', reply)
    run = product.Limits().run()
    out = study.execute(case, 'current', run)
    assert out['answer'].startswith('Count ' + pair['renders'] + ' [1]') and '{{pair:' not in out['answer']
    assert out['presentation']['items'][0]['spec']['metrics'][0]['column'] == 'n'
    for marker, allowed in [(pair['insert'], set()), ('{{pair:t1:0}}', {'1'}), ('{{pair:t0:0', {'1'})]:
        with pytest.raises(Stop):
            comparison.expand(marker, run, allowed)
    with comparison.ordinary_projection():
        assert not comparison.checked('t0', tables['t0'])
    assert comparison.checked('t0', tables['t0']) == expected
