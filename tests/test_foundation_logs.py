"""Synthetic Daily Logs, private-register and pitch inputs. No publisher files or network."""
import csv
from datetime import date
from hashlib import sha256
import io
import json
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ballagent.foundation_logs import LOG_SCHEMA, build_logs, main
from ballagent.retrosheet import CREDIT


def _inputs():
    # Two same-day games, identical scores, park host batting first. Pitch files
    # are deliberately reversed by both game ID and inning half.
    games, batting, pitching, pitches, pairs = [], [], [], [], []
    for number, pk in [(1, 900), (2, 700)]:
        game = dict(gid=f'OAK20181001{number}', date='20181001', number=number, site='ABC01', gametype='playoff')
        games.append(dict(game, hometeam='OAK', visteam='ARI', htbf='true', hruns=1, vruns=0, season=2018))
        for team, opp, side, start in [('OAK', 'ARI', 'h', 100 + number), ('ARI', 'OAK', 'v', 200 + number)]:
            context = dict(game, team=team, opp=opp, vishome=side, stattype='value')
            batter = dict(context, b_lp='', b_seq='', b_pa=0, b_ab=0, b_h=0, b_r=0, b_hr=0, b_rbi=0, b_k=0,
                          dh='', ph='', pr='')
            for slot in range(1, 10):
                batting.append(dict(batter, id=f'bat{side}a{slot:03}', b_lp=slot, b_seq=1, b_pa=4, b_ab=3,
                                    b_r=int(slot == 1 and team == 'OAK'), dh='1' if slot == 1 else ''))
            batting.append(dict(batter, id=f'sub{side}a001', b_lp=3, b_seq=2, ph='1', b_pa=1, b_ab=1))
            for order in (1, 2):
                player = f'arm{side}a{start if order == 1 else 301:03}'
                batting.append(dict(batter, id=player))
                pitching.append(dict(context, id=player, p_seq=order, p_gs='1' if order == 1 else '',
                                     p_ipouts=18 if order == 1 else 0, p_k=6, p_er=0, p_bfp=21))
                if order == 1:
                    pairs.append((player, start))
            top = team == 'ARI'
            pitches.append(dict(game_pk=pk, game_date=date(2018, 10, 1), game_type='R', home_team='AZ',
                                away_team='ATH', pitching_team='AZ' if top else 'ATH', batting_team='ATH' if top else 'AZ',
                                pitcher=start, inning=1, inning_topbot='Top' if top else 'Bot',
                                at_bat_number=1 if top else 5, pitch_number=1))
    games.append(dict(games[0], gametype='allstar'))
    batting.append(dict(batting[0], stattype='lower'))
    return {'gameinfo': games, 'batting': batting, 'pitching': pitching}, pitches, pairs


def _stage(root, records, pitches, pairs):
    archive = root / '2018csvs.zip'
    with ZipFile(archive, 'w') as z:
        for name, rows in records.items():
            text = io.StringIO()
            writer = csv.DictWriter(text, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            z.writestr(f'2018{name}.csv', text.getvalue())
    pitch_path, register = root / 'mlb_statcast_2018.parquet', root / 'register.parquet'
    pq.write_table(pa.Table.from_pylist(pitches), pitch_path)
    pq.write_table(pa.table({'key_retro': [r for r, _ in pairs], 'key_mlbam': [m for _, m in pairs]}), register)
    return pitch_path, archive, register, root / 'logs_2018.parquet'


def test_build_logs_dual_starters_doubleheader_and_metadata(tmp_path, capsys):
    pitches, archive, register, out = _stage(tmp_path, *_inputs())
    main(['--year', '2018', '--pitches', str(tmp_path), '--archives', str(tmp_path),
          '--register', str(register), '--out', str(tmp_path)])
    stats = json.loads(capsys.readouterr().out)
    assert stats['games'] == stats['linked_doubleheader_games'] == 2
    table = pq.read_table(out)
    assert table.schema == LOG_SCHEMA and len(table.column_names) == 32
    assert table.schema.field('game_date').type == pa.date32()
    assert table.schema.field('game_pk').type == table.schema.field('player_id').type == pa.int64()
    meta = table.schema.metadata
    assert meta[b'credit'].decode() == CREDIT
    assert meta[b'source'] == b'https://www.retrosheet.org/downloads/2018/2018csvs.zip'
    for key, path in [('zip_sha256', archive), ('register_sha256', register), ('pitch_file_sha256', pitches)]:
        assert stats[key] == meta[key.encode()].decode() == sha256(path.read_bytes()).hexdigest()
    rows = table.to_pylist()
    assert len(rows) == len({(r['gid'], r['retro_id'], r['team']) for r in rows}) == 48
    assert {(r['game_number'], r['game_pk'], r['game_type']) for r in rows} == {(1, 900, 'R'), (2, 700, 'R')}
    arm = next(r for r in rows if r['player_id'] == 101)
    assert (arm['team'], arm['retro_team'], arm['opponent'], arm['is_home']) == ('ATH', 'OAK', 'AZ', False)
    assert (arm['runs'], arm['against'], arm['park_code'], arm['lineup_slot']) == (1, 0, 'ABC01', None)
    assert (arm['is_starter'], arm['pitcher_order'], arm['outs'], arm['strikeouts']) == (True, 1, 18, 6)
    relief = next(r for r in rows if r['pitcher_order'] == 2)
    assert relief['outs'] == 0 and not relief['is_starter'] and relief['player_id'] is None
    sub = next(r for r in rows if r['is_pinch_hitter'])
    assert (sub['lineup_slot'], sub['lineup_order'], sub['pa'], sub['outs']) == (3, 2, 1, None)


@pytest.mark.parametrize('problem', ['other_pitcher', 'tie', 'missing_half', 'late', 'competition', 'date',
                                     'side', 'duplicate_pk_candidate', 'ambiguous_retro', 'ambiguous_mlbam'])
def test_build_logs_no_partial_or_ambiguous_evidence(tmp_path, problem):
    records, pitches, pairs = _inputs()
    if problem == 'other_pitcher':
        pitches[0]['pitcher'] = 102  # one side matches each game; neither pair matches
    elif problem == 'tie':
        pitches.append(dict(pitches[0], pitcher=777))
    elif problem == 'missing_half':
        pitches.pop(0)
    elif problem == 'late':
        pitches[0]['inning'] = 2
    elif problem in ('competition', 'date'):
        for row in pitches[:2]:
            row.update({'game_type': 'F'} if problem == 'competition' else {'game_date': date(2018, 10, 2)})
    elif problem == 'side':
        pitches.append(dict(pitches[0], inning=3, pitching_team='AZ'))
    elif problem == 'duplicate_pk_candidate':
        pitches.extend(dict(p, game_pk=999) for p in pitches[:2])
    elif problem == 'ambiguous_retro':
        pairs.append((pairs[0][0], 555))
    else:
        pairs.append(('other999', 101))
    paths = _stage(tmp_path, records, pitches, pairs)
    stats = build_logs(2018, *paths)
    assert stats['linked_games'] == stats['unmatched_games'] == 1
    assert stats['missing_starter_ids'] == int(problem.startswith('ambiguous'))
    rows = pq.read_table(paths[-1]).to_pylist()
    assert len(rows) == 48 and {(r['game_number'], r['game_pk']) for r in rows} == {(1, None), (2, 700)}


def test_build_logs_cannot_assign_one_pk_to_two_gids(tmp_path):
    records, pitches, pairs = _inputs()
    for r in records['pitching'] + records['batting']:
        if r['id'].endswith('02') and r['id'].startswith('arm'):
            r['id'] = r['id'][:-1] + '1'
    stats = build_logs(2018, *_stage(tmp_path, records, pitches, pairs))
    assert stats['linked_games'] == 0


@pytest.mark.parametrize('section,field,value', [('pitching', 'p_gs', ''), ('pitching', 'p_seq', 4),
                                                 ('batting', 'opp', 'DET'), ('batting', 'b_seq', 2),
                                                 ('batting', 'b_pa', -1), ('gameinfo', 'hruns', 5)])
def test_build_logs_rejects_corrupt_logs_before_writing(tmp_path, section, field, value):
    records, pitches, pairs = _inputs()
    records[section][0][field] = value
    paths = _stage(tmp_path, records, pitches, pairs)
    with pytest.raises(ValueError):
        build_logs(2018, *paths)
    assert not paths[-1].exists()
