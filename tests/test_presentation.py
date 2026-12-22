"""Composer can select views but cannot publish new evidence or drawing code."""
import asyncio
import json

import pytest

from ballagent import presentation as p, product_composer, spatial, sql_tools
from ballagent.answer import Assessed
from ballagent.runtime import Run


def request(table=None):
    run = Run()
    run.assessment = Assessed([], [], [], [])
    if table is not None:
        run.assessment = Assessed(['admitted'], [], ['t0'], [], basis_lines=(0,), table_lines=(('t0', 1),))
        run.memory = {'native_tables': {'t0': table}, 'analytical_focus': {'tables':[dict(ref='t0',citation=1)]}}
    return run


def views(run, *specs, question='Explain the play'):
    value = p.compile_views(run, '\n'.join(json.dumps(s) for s in specs), question)
    assert value['request'] == run.id and value['v'] == 1
    return value['items']


def native(sql, columns, rows, years=(2021,)):
    tree = sql_tools.compile_query(sql, 'parquet', {'pitches'})[2]
    return dict(source='parquet', years=list(years), version=sql_tools.display_bindings(tree),
                columns=columns.split(), rows=rows, entities={'subject':[dict(mlbam=123456,name='Test Player')]})


BOARD = dict(kind='board', title='Coverage', view='field', park='BOS@2025', after=1,
             marks=[dict(type='marker', at='SS', label='6'),
                    dict(type='arrow', points=['LF','SS','H'], ink='brick'),
                    dict(type='route', points=['1B','2B','3B','H'], ink='gold'),
                    dict(type='area', points=[[0,100],[20,200],[-20,200]])])
PARK = dict(kind='park', park='BOS@2025')


def test_independent_selection_and_date_binding():
    run = request()
    park, board = views(run, PARK, BOARD, question='2025 hypothetical')
    assert park['spec'] == dict(v=1, kind='park', team=111, venue=3, season=2025)
    assert board['spec']['mode'] == 'illustrative' and board['after'] == 1
    assert board['spec']['marks'][1]['points'] == [[-157,229],[-55,143],[0,0]]
    route = board['spec']['marks'][2]
    assert route['type'] == 'arrow' and route['dashed'] and route['points'][1] == [0,127.28]
    generic, = views(run, PARK, BOARD, question='What about 2009?')
    assert 'team' not in generic['spec'] and 'venue' not in generic['spec']
    assert not views(run, PARK, question='2009 vs. 2025')
    zone = dict(kind='board', view='zone', title='Possible targets', marks=[dict(type='point', at=[.2,.8],label='1')])
    assert len(views(run, zone, zone | {'park':'BOS@2025'}, zone | {'marks':[dict(type='marker',at='H')]})) == 1


@pytest.mark.parametrize('bad', [dict(title='<svg>'), dict(mode='measured'), dict(src='https://other.invalid/'),
    dict(text='[1]'), dict(title='www.bad.test'), dict(marks=[dict(type='heat',cells=[1]*9)]),
    dict(marks=[dict(type='point',at=[float('nan'),1])]), dict(marks=[dict(type='point',at=[999,1])]),
    dict(marks=[dict(type='arrow',points=['SS','SS'])]), dict(marks=[dict(type='route',points=['1B','3B'])]),
    dict(marks=[dict(type='marker',at='P',label='A')]*33), dict(after=True)])
def test_individual_rejection_leaves_next_valid_selection(bad):
    item, = views(request(), BOARD | bad, PARK)
    assert item['spec']['kind'] == 'park'


def test_control_boundaries_duplicates_and_copy_controls():
    body = 'An ordinary answer.\n\nAnother paragraph.'
    for fence in (':::visuals','```visuals','  ::: visuals'):
        text = body + '\n' + fence + '\n' + json.dumps(BOARD)
        assert p.split(text) == (body, '\n' + json.dumps(BOARD))
        for i in range(len(body),len(text)):
            assert p.stream_text(text[:i]).strip() == body
    assert p.split('ordinary :::visuals prose') == ('ordinary :::visuals prose','')
    run = request()
    data = '{"kind":"park","park":"BAD","park":"BOS@2025"}\n{no\n' + json.dumps(BOARD, indent=2)
    assert len(p.compile_views(run, data, '')['items']) == 1
    run.assessment.private_lines = {0:'one two three four five six seven eight nine ten'}
    assert not views(run, BOARD | {'title':'one two three four five'}, BOARD | {'title':'six seven eight nine ten'})
    assert len(views(run, *([PARK]*10))) == p.MAX_VIEWS


@pytest.mark.parametrize('suffix,expected', [('',0), ('{broken',0), (json.dumps(BOARD),1)])
def test_composer_prose_survives_missing_or_invalid_visual(suffix, expected, monkeypatch):
    async def call(role, prompt, data, schema, run):
        assert role == 'composer' and ':::visuals' in prompt and 'players.json' not in prompt
        return schema(answer='A short answer.' + ('\n:::visuals\n'+suffix if suffix else ''))
    run = request()
    run.explanation = True
    assert asyncio.run(product_composer.compose('Teach me',run,call)) == 'A short answer.'
    assert len(run.presentation['items']) == expected and not run.memory
    monkeypatch.setattr(p, 'compile_views', lambda *a,**k: (_ for _ in ()).throw(RuntimeError('internal')))
    assert asyncio.run(product_composer.compose('Teach me',run,call)) == 'A short answer.'
    assert not run.presentation['items'] and 'internal' not in str(run.events)


def test_editorial_catalog_yields_before_mandatory_context():
    from ballagent import product, prompts
    run = product.Limits().run()
    data = dict(question='Important question', analysis_tables=[dict(ref='t0', rows=[[23]])],
                presentation_options_not_evidence={'parks':'x' * 500000})
    result = prompts.Prompts(run, None, None).project('composer', data, product_composer.Article)
    assert result['analysis_tables'] == data['analysis_tables']
    assert 'presentation_options_not_evidence' not in result and not run.finalizing_for_capacity


def test_derived_n_and_units_always_come_from_same_values():
    sql = '''SELECT pitcher, AVG(release_speed) AS speed, COUNT(release_speed) AS ns,
        AVG(release_spin_rate) AS spin, COUNT(release_spin_rate) AS nr, COUNT(*) AS pitches,
        77 AS literal FROM pitches GROUP BY pitcher'''
    tab = native(sql, 'pitcher speed ns spin nr pitches literal', [[123456, 91.25, 23, 2100.5, 22, 24, 77]])
    run = request(tab)
    card = dict(kind='players', ref='t0')
    def metrics(spec):
        item, = views(run, spec)
        row = item['records']['t0:0']
        assert row['player'] == 123456 and row['source'] == '[1] t0 · parquet'
        return row['metrics']
    m = metrics(card)
    assert (m['m0']['value'],m['m0']['unit'],m['m0']['n']) == (91.25,'mph',23)
    assert (m['m1']['unit'],m['m1']['n']) == ('rpm',22)
    assert metrics(card | {'metrics':[dict(column='spin',n='pitches')]})['m0']['n'] == 22
    assert not views(run, card | {'metrics':[dict(column='speed',unit='rpm')]}, card | {'metrics':['literal']},
                     card | {'metrics':['pitcher']}, card | {'rank':'ns'}, card | {'records':{}}, card | {'rows':[9]})
    tab['version']['samples']['spin'] = []
    assert metrics(card | {'metrics':[dict(column='spin',n='pitches')]})['m0']['n'] is None


def test_only_native_observations_and_this_terminals_admitted_citations():
    tab = native('SELECT pitcher, AVG(release_speed) AS speed FROM pitches GROUP BY pitcher',
                 'pitcher speed', [[123456, 92.]])
    run = request(tab)
    card = dict(kind='players',ref='t0')
    run.published = [dict(scope={'metric':'pitch_speed'},value=3,player_id=123456)]
    item, = views(run, card | {'ref':'o0'}, card | {'ref':'o1'}, card | {'ref':'o0','rows':[0]})
    assert item['records']['o0']['observation'] == run.published[0]
    assert not views(request(), card, card | {'ref':'o0'})
    tab['local_only'] = True
    assert not views(run, card)
    tab['local_only'] = False
    run.memory['analytical_focus']['tables'][0]['citation'] = 2
    assert not views(run, card)
    run.memory['analytical_focus']['tables'][0]['citation'] = 1
    run.assessment.refs = []
    run.assessment.unreviewed = ('t0',)
    assert not views(run, card)
    run.task.terminal = 'native_measurement'
    assert views(run, card)


def test_rank_lineage_and_dimension_alias_conflicts():
    sql = '''WITH a AS (SELECT pitcher, AVG(release_speed) AS speed, COUNT(*) AS n FROM pitches
        WHERE release_speed IS NOT NULL GROUP BY pitcher)
        SELECT *, DENSE_RANK() OVER (ORDER BY speed DESC) AS pos FROM a'''
    tab = native(sql, 'pitcher speed n pos', [[123456, 98.7, 9, 2]])
    item, = views(request(tab),dict(kind='players',ref='t0',metrics=['speed']))
    row = item['records']['t0:0']
    assert row['rank'] == 2 and row['metrics']['m0']['n'] == 9
    sql = '''WITH a AS (SELECT batter, AVG(release_speed) AS speed FROM pitches GROUP BY batter)
        SELECT batter AS pitcher, speed FROM a'''
    assert not views(request(native(sql,'pitcher speed',[[123456,99.]])),dict(kind='players',ref='t0'))


def test_usage_not_measured_counts_and_one_scope_per_trend():
    sql = '''SELECT pitcher, pitch_type, COUNT(*) AS total, COUNT(release_speed) AS n
             FROM pitches GROUP BY pitcher, pitch_type'''
    tab = native(sql, 'pitcher pitch_type total n', [[123456,'FF',15,14],[123456,'SL',5,4]])
    mix = dict(kind='mix',ref='t0',count='total')
    item, = views(request(tab), mix, mix | {'count':'n'}, mix | {'count':'pitcher'}, mix | {'rows':[0]})
    assert item['records']['t0']['breakdown'][0] == dict(pitch='FF',rows=15,usage_pct=75.)
    sql = '''SELECT pitcher, EXTRACT(YEAR FROM game_date) AS season, stand, AVG(release_speed) AS speed
             FROM pitches GROUP BY 1,2,3'''
    tab = native(sql, 'pitcher season stand speed', [[123456,2022,'L',96.],[123456,2021,'L',95.]], [2021,2022])
    trend = dict(kind='trend',ref='t0',metrics=['speed'])
    item, = views(request(tab), trend)
    assert item['spec']['refs'] == ['t0:1','t0:0']
    tab['rows'][0][2]='R'
    assert not views(request(tab), trend)


def test_spatial_rows_only_from_matching_native_frames():
    spec = dict(kind='locations',ref='t0',display='density')
    tab = dict(source='parquet',years=[2021],version={'spatial':dict(schema='plate-grid-1',zone='personal',groups=[],filters={})},
               columns=spatial.COLUMNS, rows=[spatial.counts(20,18,[1]+[0]*107)])
    run = request(tab)
    item, = views(run, spec, spec | {'marks':[]}, spec | {'rows':[0,0]})
    assert item['records']['t0:0']['window'] == 1
    run.memory['native_tables']['t1'] = tab | {'version':{'spatial':tab['version']['spatial'] | {'zone':'fixed'}}}
    run.assessment.refs.append('t1')
    run.assessment.basis_lines = (0,1)
    run.assessment.table_lines += (('t1',2),)
    run.memory['analytical_focus']['tables'].append(dict(ref='t1',citation=2))
    assert not views(run,dict(kind='locations',refs=['t0','t1']))
    tab['rows'][0][1] = 0
    assert not views(run,spec)
