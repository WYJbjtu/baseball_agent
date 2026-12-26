"""Synthetic pitches exercise the same checked SQL and tN path as a live turn."""
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent import artifacts, lab, product, spatial, sql_tools
from ballagent.execution import Execution


def work(tmp_path, points, *, omit=()):
    years = sorted({point.get('year', 2021) for point in points})
    for year in years:
        rows = []
        for point in points:
            values = dict(point)
            if values.pop('year', 2021) != year:
                continue
            row = dict(game_date=date(year, 6, 1), player_name='First, Test', pitcher=123456, batter=765432,
                       pitch_type='FF', game_type='R', stand='L', p_throws='R', balls=0, strikes=2,
                       plate_x=0., plate_z=2.5, sz_bot=1.5, sz_top=3.5) | values
            rows.append({k: v for k, v in row.items() if k not in omit})
        pq.write_table(pa.Table.from_pylist(rows), tmp_path / f'mlb_statcast_{year}.parquet')
    run = product.Limits().run()
    run.entity_candidates = {'pitchers': [dict(mlbam=123456, name='Test First'), dict(mlbam=234567, name='Test Second')]}
    run.source_catalog = {'archive': {'listed_partition_years': years}}
    return Execution(run, tmp_path, 'Location comparison', {}, False)


def measure(w, sql='SELECT COUNT(*) FROM pitches', zone='fixed'):
    years = w.run.source_catalog['archive']['listed_partition_years']
    action = lab.Action(tool='execute_sql', years=years, sql=sql, zone=zone)
    view = lab.dispatch(action, w, w.run.entity_candidates)
    return w.run.tables[view['ref']]


def test_fixed_half_open_edges_missing_measurements_and_orientation(tmp_path):
    points = [{'plate_x': x, 'plate_z': z} for x, z in [
        (-17/24, 17/6), (-17/72, 17/6), (17/72, 17/6),   # left, middle and right cell edges
        (0., 13/6), (-17/24, 1.5), (.55, 1.5), (.65, 1.51),
        (17/24, 2.5), (0., 3.5),                        # outside zone but on the density plot
        (0., 2.), (0., -1.), (2., 2.), (None, 2.), (0., float('nan')), (float('inf'), 3.)]]
    w = work(tmp_path, points)
    tab = measure(w)
    g, = spatial.groups(tab)
    assert (g['n'], g['located'], g['inside'], g['window']) == (15, 12, 8, 10)
    assert g['cells'] == [1, 1, 1, 0, 1, 0, 1, 1, 2]
    assert g['density'][12*6+3] == 1 and g['density'][12*6+8] == 2
    assert sum(g['density']) == 10 and len(g['density']) == 108
    assert not {'plate_x', 'plate_z', 'sz_bot', 'sz_top'}.intersection(tab['columns'])
    assert 'COUNT(*) FILTER' in tab['executed'] and not tab['local_only']
    assert not tab['version'].get('plain_aggregate')
    assert artifacts.preview('t0', tab)['spatial']['zone'] == 'fixed'
    assert 'plate_z' in artifacts.display('t0', tab, 4000)
    assert artifacts.methods(w.run.tables, ['t0'])[0]['spatial']['zone'] == 'fixed'
    s, = spatial.summaries(tab)
    assert s == dict(row=0, label=g['label'], zone='fixed', plane='front', observed=15, located=12, excluded=3,
                     inside=8, outside=4, inside_pct_of_located=800/12, outside_pct_of_located=400/12,
                     cells_top_first=[[1,1,1],[0,1,0],[1,1,2]], modal_zone_cells=['bottom right'],
                     modal_cell_count=2, modal_cell_pct_of_located=200/12,
                     plotted_density_count=10, outside_density_window=2)
    assert spatial.summaries(tab | {'local_only': True}) == []
    assert spatial.summaries(tab | {'version': {}}) == []


def test_personalization_valid_denominators_and_request_reuse(tmp_path):
    w = work(tmp_path, [dict(sz_bot=2., sz_top=4., plate_z=3.8), dict(sz_bot=0.5, sz_top=2.5),
                        dict(sz_top=None), dict(sz_bot=3.5), dict(sz_bot=4.), dict(sz_bot=-float('inf'))])
    fixed = measure(w)
    personal = measure(w, zone='personal')
    assert fixed is measure(w) and personal is measure(w, zone='personal')
    assert len(w.run.tables) == 2
    f, = spatial.groups(fixed)
    p, = spatial.groups(personal)
    assert (f['n'], f['located'], f['inside']) == (6, 6, 5)
    assert (p['n'], p['located'], p['inside']) == (6, 2, 1)
    assert p['cells'] == [0, 1, 0, 0, 0, 0, 0, 0, 0]
    empty, = spatial.groups(measure(w, "SELECT COUNT(*) AS n FROM pitches WHERE pitch_type='CU'"))
    assert empty['n'] == empty['located'] == empty['inside'] == 0
    s, = spatial.summaries(w.run.tables['t2'])
    assert not s['modal_zone_cells'] and s['inside_pct_of_located'] is s['outside_pct_of_located'] is None


def test_tied_zone_modes_use_all_located_not_inside_or_plotted_denominators(tmp_path):
    w = work(tmp_path, [dict(plate_x=-.5, plate_z=3.2), {}, dict(plate_x=1.), dict(plate_x=-1.8)])
    s, = spatial.summaries(measure(w))
    assert s['modal_zone_cells'] == ['top left', 'middle center']
    assert s['modal_cell_count'] == 1 and s['modal_cell_pct_of_located'] == 25
    assert s['outside'] == 2 and s['outside_density_window'] == 1 and s['outside_pct_of_located'] == 50


def test_batter_splits_compare_shares_not_volume_or_pitcher_hand(tmp_path):
    w = work(tmp_path, [dict(stand='R', p_throws='L'), {}, {}, dict(plate_x=2), dict(plate_x=1)])
    table = measure(w, 'SELECT stand FROM pitches')
    page, = artifacts.review_views({'t0':table}, 10000)
    a,b = page['location_summary']
    assert a['highest_cells']==['middle center (中排中列)']
    assert len(a['lowest_cells'])==8 and a['catcher_view_counts']['bottom right (下排右列)']==0
    assert a['inside'] == 2 and b['inside'] == 1
    assert 'vs Left-handed batters' in a['label'] and 'vs Right-handed batters' in b['label']
    assert page['inside_share_comparison'] == dict(higher=b['label'], lower=a['label'], gap_pp=50.)
    table = measure(w, "SELECT stand FROM pitches WHERE p_throws='L'")
    assert 'Left-handed pitchers · vs Right-handed batters' in spatial.groups(table)[0]['label']


def test_actual_splits_and_no_local_projection(tmp_path):
    w = work(tmp_path, [{}, dict(pitch_type='SL'), dict(stand='R', year=2022, pitcher=234567),
                        dict(game_type='S'), dict(balls=1), dict(strikes=1)])
    sql = ("SELECT EXTRACT(YEAR FROM game_date) AS season, pitcher, pitch_type, stand, COUNT(*) AS n FROM pitches "
           "WHERE pitcher IN (123456,234567) AND game_type='R' AND balls=0 AND strikes=2 GROUP BY 1,2,3,4")
    table = measure(w, sql)
    display = spatial.groups(table)
    assert [g['n'] for g in display] == [1, 1, 1]
    assert all('Regular season' in g['label'] and 'Balls 0' in g['label'] for g in display)
    assert 'Test First' in display[0]['label'] and 'SL' in display[1]['label']
    assert '2022' in display[2]['label'] and 'Test Second' in display[2]['label'] and 'vs R' in display[2]['label']
    assert table['version']['filters'] == dict(game_type='R', balls=0, strikes=2)
    assert spatial.groups(table | {'local_only': True}) == []
    assert spatial.groups(table | {'version': {}}) == []
    assert spatial.groups(table | {'source': 'python'}) == []
    assert spatial.groups(table | {'inputs': ['t0']}) == []
    damaged = [list(row) for row in table['rows']]
    damaged[0][table['columns'].index('cell1')] = 1000
    assert spatial.groups(table | {'rows': damaged}) == []
    # Subsequent SQL over aggregate tN rows remains available but neither SQL nor
    # Python can transfer spatial authority merely by copying column names.
    with pytest.raises(sql_tools.ToolError, match='scalar'):
        lab.tool(lab.Action(tool='execute_sql', source='artifacts', sql='SELECT * FROM t0'), w, {})
    copy = lab.tool(lab.Action(tool='execute_sql', source='artifacts', sql='SELECT n, located, inside, cell1 FROM t0'), w, {})
    assert copy['rows'] == [r[4:8] for r in table['rows']] and spatial.groups(w.run.tables[copy['ref']]) == []


@pytest.mark.parametrize('sql', [
    'SELECT plate_x FROM pitches', 'SELECT plate_x AS pitcher FROM pitches', 'SELECT 42 AS n FROM pitches',
    'SELECT COUNT(*) FROM pitches WHERE plate_z>0', 'SELECT COUNT(*) FROM pitches WHERE pitcher=999999',
    'SELECT pitcher FROM pitches WHERE pitcher IN (SELECT batter FROM pitches)',
    'SELECT pitch_type FROM pitches GROUP BY plate_z', 'SELECT pitcher FROM pitches GROUP BY pitch_type',
    'SELECT COUNT(*) FROM pitches LIMIT 1', 'SELECT COUNT(*) FROM pitches p JOIN pitches q ON p.batter=q.pitcher',
    'WITH s AS (SELECT * FROM pitches) SELECT COUNT(*) FROM s',
    'SELECT COUNT(*) FROM pitches WHERE pitch_type=\'FF\' OR game_type=\'R\'',
])
def test_spatial_queries_require_checked_projection_and_bound_id(tmp_path, sql):
    w = work(tmp_path, [{}])
    with pytest.raises(sql_tools.ToolError):
        measure(w, sql)
    assert not w.run.tables and not any(e['event'] == 'sql_execution' for e in w.run.events)


def test_missing_fields_no_silent_reference_substitution(tmp_path):
    w = work(tmp_path, [{}], omit=('sz_top',))
    with pytest.raises(sql_tools.ToolError, match='sz_top'):
        measure(w, zone='personal')
    assert spatial.groups(measure(w))[0]['zone'] == 'fixed'
    w = work(tmp_path, [{}], omit=('plate_z',))
    with pytest.raises(sql_tools.ToolError, match='plate_z'):
        measure(w)


def test_spatial_cannot_reclassify_a_private_input(tmp_path):
    w = work(tmp_path, [{}])
    raw = lab.tool(lab.Action(tool='execute_sql', source='parquet', years=[2021], sql='SELECT plate_x, plate_z FROM pitches'), w, {})
    assert 'rows' not in raw and spatial.groups(w.run.tables['t0']) == []
    action = lab.Action(tool='execute_sql', source='artifacts', zone='fixed', sql='SELECT COUNT(*) FROM t0')
    with pytest.raises(sql_tools.ToolError, match='direct pitches'):
        lab.dispatch(action, w, {})
    assert list(w.run.tables) == ['t0']


def test_postgres_projection_is_bounded_and_parses_in_target_dialect():
    import sqlglot
    sql = "SELECT EXTRACT(YEAR FROM game_date) AS season, stand FROM pitches WHERE strikes=2"
    original = sql_tools.compile_query(sql, 'postgres', {'pitches'})[2]
    normalized, meta = spatial.prepare(original, 'personal', 'postgres')
    aggregate = sql_tools.compile_query(normalized, 'postgres', {'pitches'})[2]
    assert not sql_tools.private_result(aggregate, {})
    query, required = spatial.statement(aggregate, meta, 'postgres', sql_tools.COLUMNS)
    assert required == {'plate_x', 'plate_z', 'sz_top', 'sz_bot'}
    parsed = sqlglot.parse_one(query, dialect='postgres')
    assert parsed.named_selects == ['season', 'stand', 'n', 'located', 'density']
    assert len(parsed.find(sqlglot.exp.Array).expressions) == 108


@pytest.mark.parametrize('zone',['fixed','personal'])
@pytest.mark.parametrize('projection',['COUNT(*)','EXTRACT(YEAR FROM game_date) AS season, stand'])
def test_pg_histogram_preaggregation_preserves_empty_null_and_off_plot_bins(tmp_path,zone,projection):
    # The generated PG aggregate uses portable expressions. Run both SQL shapes
    # over identical synthetic rows without a database, driver or credentials.
    import duckdb
    sql=f"SELECT {projection} FROM pitches WHERE game_type='R'"
    points=[{},dict(plate_x=2.),dict(stand='R',plate_z=None),dict(sz_bot=4.),
            dict(plate_z=1.7),dict(year=2026,plate_x=-.1,sz_top=3.)]
    w=work(tmp_path,points)
    reference=measure(w,sql,zone)
    assert [g['plane'] for g in spatial.groups(reference)] == (['mixed'] if projection=='COUNT(*)' else ['front','front','middle'])
    tree=sql_tools.compile_query(sql,'postgres',{'pitches'})[2]
    normalized,meta=spatial.prepare(tree,zone,'postgres')
    aggregate=sql_tools.compile_query(normalized,'postgres',{'pitches'})[2]
    query,_=spatial.statement(aggregate,meta,'postgres',sql_tools.COLUMNS)
    assert query.count('AS tile') == 1 and 'GROUP BY' in query and 'MAX(freq)' in query
    with duckdb.connect(':memory:') as db:
        db.register('pitches',pa.concat_tables([pq.read_table(p) for p in tmp_path.glob('*.parquet')]))
        assert sql_tools.result_table(db.execute(query),spatial_meta=meta)['rows']==reference['rows']
        empty=sql_tools.result_table(db.execute(query.replace("'R'","'X'")),spatial_meta=meta)
        assert empty['rows']==([spatial.counts(0,0,[0]*108)] if projection=='COUNT(*)' else [])


def test_only_guaranteed_scope_literals_on_direct_native_select(tmp_path):
    w = work(tmp_path, [{}])
    def filters(sql):
        return measure(w, sql, zone=None)['version'].get('filters', {})
    assert filters("SELECT COUNT(*) FROM pitches p WHERE p.stand='L' AND p.p_throws='R' AND p.pitcher=123456") == {'stand': 'L', 'p_throws': 'R'}
    assert not filters("SELECT COUNT(*) FROM pitches WHERE stand='L' OR strikes=2")
    assert not filters("WITH p AS (SELECT * FROM pitches WHERE stand='L') SELECT COUNT(*) FROM p")
    assert not filters("SELECT COUNT(*) FROM pitches p JOIN pitches q ON p.pitcher=q.pitcher WHERE p.stand='L'")
    assert not filters("SELECT COUNT(*) FROM pitches WHERE lower(stand)='l' AND pitch_type IN ('FF','SL')")
