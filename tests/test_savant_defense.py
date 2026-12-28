"""Generated examples of reviewed CSV mappings. No upstream rows or model calls."""
from datetime import date
from hashlib import sha256
import json

import pyarrow.parquet as pq
import pytest

from ballagent import savant_defense as savant
from ballagent.savant_catalog import SAVANT_FIELDS


def example(tmp_path, year=2024, authorized=True):
    data = f'athlete,plays,range,yr,private\n451,41,-2,{year},ignored\n455,0,,{year},\n'.encode()
    (tmp_path / 'range.csv').write_bytes(data)
    return dict(version=1, rights_reference='test only', local_import_authorized=True,
                review_reference='synthetic QA', research_and_existing_authorized=authorized, exports=[
        dict(file='range.csv', season=year, game_type='R', board='oaa', position='CF', qualifier='all',
             source='https://baseballsavant.mlb.com/leaderboard/outs_above_average',
             acquired=f'{year}-10-07T01:00:00Z', through_date=f'{year}-10-01',
             sha256=sha256(data).hexdigest(), opportunity_unit='fielding_attempts',
             columns=dict(player_id='athlete', season='yr', opportunities='plays', oaa='range'))])


def stage(tmp_path, manifest):
    path, out = tmp_path / 'mapping.json', tmp_path / 'bundle'
    path.write_text(json.dumps(manifest))
    savant.stage(path, out)
    return out


def test_round_trip_official_scopes_and_workloads(tmp_path, capsys):
    manifest = example(tmp_path)
    entry = manifest['exports'][0]
    for pos, content in [('CF', b'1.2,4,1.5'), ('ALL', b'5,7,3')]:
        data = b'\xef\xbb\xbfathlete,innings,total,arm\r\n451,' + content + b'\r\n,1,2,3\r\n'
        path = tmp_path / (pos + '.csv')
        path.write_bytes(data)
        manifest['exports'].append(dict(entry, file=path.name, board='frv', position=pos, summary_rows=[2],
            source='https://baseballsavant.mlb.com/leaderboard/fielding-run-value',
            sha256=sha256(data).hexdigest(), opportunity_unit='baseball_innings',
            columns=dict(player_id='athlete', opportunities='innings', frv='total', arm_runs='arm')))
    path, out = tmp_path / 'mapping.json', tmp_path / 'bundle'
    path.write_text(json.dumps(manifest))
    savant.main(['import', '--manifest', str(path), '--out', str(out)])
    receipt = json.loads(capsys.readouterr().out)
    assert receipt['input_sha256'] == sha256(path.read_bytes()).hexdigest()
    assert receipt['missing_values'] == 1 and receipt['rows'] == 6
    savant.main(['verify', str(out)])
    assert json.loads(capsys.readouterr().out) == receipt
    table = savant.serving_table(out, 2024)
    assert table.schema == savant.SAVANT_SCHEMA and table.column_names == SAVANT_FIELDS
    assert table.schema.metadata[b'savant_input'].decode() == receipt['input_sha256']
    assert table.schema.metadata[b'savant_processors'] == b'existing+research'
    assert b'savant_processors' not in pq.read_schema(out / 'savant_defense_2024.parquet').metadata
    rows = table.to_pylist()
    assert {r['through_date'] for r in rows} == {date(2024, 10, 1)}
    keys = {(r['player_id'], r['position'], r['metric']): (r['value'], r['unit'], r['opportunities'],
            r['opportunity_unit']) for r in rows}
    assert keys == {
        (451, 'CF', 'oaa'): (-2, 'outs', 41, 'fielding_attempts'),
        (455, 'CF', 'oaa'): (None, 'outs', 0, 'fielding_attempts'),
        (451, 'CF', 'frv'): (4, 'runs', 5, 'defensive_outs'),
        (451, 'CF', 'arm_runs'): (1.5, 'runs', 5, 'defensive_outs'),
        (451, 'ALL', 'frv'): (7, 'runs', 15, 'defensive_outs'),
        (451, 'ALL', 'arm_runs'): (3, 'runs', 15, 'defensive_outs'),
    }
    assert (out / 'objects' / (entry['sha256'] + '.csv')).read_bytes() == (tmp_path / entry['file']).read_bytes()
    with pytest.raises(ValueError):
        savant.serving_table(out, 2023)
    with pytest.raises(FileExistsError):
        savant.stage(path, out)


@pytest.mark.parametrize('board,path,metric,unit', [
    ('framing', 'catcher-framing', 'framing_runs', 'runs'),
    ('blocking', 'catcher-blocking', 'blocks_above_average', 'blocks'),
    ('throwing_2b', 'catcher-throwing', 'cs_above_average', 'caught_stealings'),
    ('throwing_3b', 'catcher-throwing', 'throwing_runs', 'runs'),
    ('arm', 'baserunning?type=Fld', 'arm_runs', 'runs'),
])
def test_source_units_and_unknown_exposure(tmp_path, board, path, metric, unit):
    manifest = example(tmp_path)
    manifest['exports'][0].update(board=board, position='C' if board != 'arm' else 'ALL',
        source='https://baseballsavant.mlb.com/leaderboard/' + path, opportunity_unit=None,
        columns={'player_id': 'athlete', metric: 'range'})
    table = savant.serving_table(stage(tmp_path, manifest), 2024)
    assert table['unit'].to_pylist() == [unit, unit]
    assert table['opportunities'].null_count == table['opportunity_unit'].null_count == 2


def test_local_grant_cannot_be_promoted(tmp_path):
    manifest = example(tmp_path, authorized=False)
    out = stage(tmp_path, manifest)
    savant.main(['verify', str(out)])
    with pytest.raises(ValueError, match='processing'):
        savant.serving_table(out, 2024)
    manifest['research_and_existing_authorized'] = True
    (out / 'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='seal'):
        savant.serving_table(out, 2024)


@pytest.mark.parametrize('bad', ['duplicate', 'unreviewed', 'wrong_schema', 'missing_id', 'missing_scope',
                                 'source', 'wrong_unit', 'wrong_position', 'hash', 'wrong_competition',
                                 'missing_rights', 'offset', 'ignored_player', 'paths', 'year', 'shape'])
def test_import_fails_closed(tmp_path, bad):
    manifest = example(tmp_path)
    entry = manifest['exports'][0]
    if bad == 'duplicate':
        manifest['exports'].append(entry)
    elif bad == 'unreviewed':
        manifest['review_reference'] = ' '
    elif bad == 'wrong_schema':
        entry['columns']['oaa'] = 'absent'
    elif bad == 'missing_id':
        del entry['columns']['player_id']
    elif bad == 'missing_scope':
        del entry['through_date']
    elif bad == 'source':
        entry['source'] += '?unexpected'
    elif bad == 'wrong_unit':
        entry['opportunity_unit'] = 'takes'
    elif bad == 'wrong_position':
        entry['position'] = 'C'
    elif bad == 'hash':
        entry['sha256'] = 'f' * 64
    elif bad == 'wrong_competition':
        entry['game_type'] = 'ALL'
    elif bad == 'missing_rights':
        manifest['local_import_authorized'] = False
    elif bad == 'offset':
        entry['acquired'] = '2024-10-06T00:00'
    elif bad == 'ignored_player':
        entry['summary_rows'] = [1]
    elif bad == 'paths':
        entry['file'] = '../other.csv'
    elif bad == 'year':
        entry['season'] = 2016
    elif bad == 'shape':
        entry['columns']['frv'] = 'private'
    with pytest.raises(ValueError):
        stage(tmp_path, manifest)
    assert not (tmp_path / 'bundle' / 'READY').exists()


@pytest.mark.parametrize('bad', [b'451,5,2,2024,', b'454,1,NaN,2024,', b'454,1,20,2023,', b'454,0,0',
                                 b'454,-1,0,2024,', b'454.4,1,2,2024,'])
def test_bad_rows(tmp_path, bad):
    manifest = example(tmp_path)
    data = (tmp_path / 'range.csv').read_bytes() + bad + b'\n'
    (tmp_path / 'range.csv').write_bytes(data)
    manifest['exports'][0]['sha256'] = sha256(data).hexdigest()
    with pytest.raises(ValueError):
        stage(tmp_path, manifest)


@pytest.mark.parametrize('file', ['object', 'parquet', 'unexpected'])
def test_tampering(tmp_path, file):
    out = stage(tmp_path, example(tmp_path))
    if file == 'object':
        next((out / 'objects').glob('*.csv')).write_bytes(b'changed')
    elif file == 'unexpected':
        (out / 'savant_defense_2021.parquet').write_bytes(b'changed')
    else:
        path = out / 'savant_defense_2024.parquet'
        pq.write_table(pq.read_table(path).slice(0, 1), path)
    with pytest.raises(ValueError):
        savant.serving_table(out, 2024)
