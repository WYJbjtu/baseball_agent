"""Invented doubleheader, a late scoring revision and a withdrawn game."""
from zipfile import ZipFile

import duckdb
import pytest

from ballagent import foundation, mart_build, mart_schema
from test_fielding import records
from test_foundation import STAMP, observation, store_day
from test_foundation_logs import _stage


def sources(root, *, corrected=False, bad_order=False):
    data, pitches, pairs = records()
    for game in data['gameinfo']:
        game.update(usedh='true', suspend='', box='y', pbp='y')
    for row in data['batting']:
        slot = row['b_lp']
        row.update(b_d=0, b_t=0, b_w=int(row['b_pa'] == 4), b_iw=0, b_hbp=0, b_sf=0, b_sh=0,
                   b_sb=0, b_cs=0, b_xi=0)
        if slot == 4:
            row.update(b_h=1, b_d=int(not corrected), b_iw=1, b_sb='' if row['number'] == 2 else 0)
    for row in data['pitching']:
        win = row['team'] == 'OAK'
        opening = row['p_seq'] == 1
        row.update(p_h=int(opening), p_hr=0, p_w=9 if opening else 0, p_r=int(opening and not win),
                   wp=1 if opening and win else '', lp=1 if opening and not win else '', save='')
    for row in data['teamstats']:
        win = row['team'] == 'OAK'
        row.update({f'start_l{i}': f"bat{row['vishome']}a{i:03}" for i in range(1,10)})
        row.update(start_f10=row['start_l1'] if row['number'] == 1 else '', win=int(win), loss=int(not win), tie=0,
                   b_pa=37, b_ab=28, b_h=1, b_r=int(win), b_d=int(not corrected), b_t=0, b_hr=0,
                   b_k=0, b_w=9, b_iw=1, b_rbi=0, b_hbp=0, b_sf=0, b_sh=0, b_sb=0, b_cs=0,
                   p_ipouts=18, p_k=12, p_bfp=42, p_er=0, p_h=1, p_w=9, p_hr=0, p_r=int(not win),
                   d_po=18, d_a=0, d_e=0, d_dp=0, d_tp=0)
        if bad_order:
            row['start_l2'] = row['start_l3']
    if corrected:
        data = {name: [r for r in rows if r['number'] == 1] for name, rows in data.items()}
    data['allplayers'] = [dict(id='batha004', first='Example', last='Player', bat='B', throw='R')]
    _stage(root, data, pitches, pairs)
    register = root/'register.zip'
    if corrected:
        return root/'raw', root, register
    with ZipFile(register, 'w') as z:
        for shard in '0123456789abcdef':
            body = ''.join(f'{r},{p},Example,Player,\n' for r,p in pairs) if shard == '0' else ''
            z.writestr(f'fixture/data/people-{shard}.csv', 'key_retro,key_mlbam,name_first,name_last,name_suffix\n'+body)
    store_day(root, [observation(**dict(p, game_date=str(p['game_date']))) for p in pitches])
    return root/'raw', root, register


@pytest.fixture
def mart(tmp_path):
    root = tmp_path/'edition'
    mart_build.build(root, None, sources(tmp_path), [2018])
    return root


def test_recorded_credits_and_distinct_roles(mart):
    with duckdb.connect(config={'threads': 1}) as db:
        for name in mart_schema.FIELDS:
            db.read_parquet(str(mart/f'{name}_2018.parquet')).create_view(name)
        def one(sql):
            row, = db.execute(sql).fetchall()
            return row
        assert one('''SELECT games, fielding_games, fielding_outs, primary_position, secondary_positions
                      FROM player_season_profiles WHERE player_id=451''') == (2,2,36,'2B','SS')
        assert one('''SELECT games, starts, reported_starts, fielding_outs, starts_share, outs_share
                      FROM player_fielding_seasons WHERE player_id=451 AND position='SS' ''') == (2,0,2,6,0,1/6)
        assert one('''SELECT pa, walks, intentional_walks, singles, doubles, total_bases, avg, obp, slg, ops, steals
                      FROM player_batting_seasons WHERE player_id=451''') == (8,2,2,0,2,4,1/3,.5,2/3,.5+2/3,None)
        assert one('''SELECT starts, relief, outs, wins, saves, era, whip FROM player_pitching_seasons
                      WHERE retro_id='armha301' ''') == (0,2,0,0,0,None,None)
        assert one('''SELECT games, wins, runs, runs_allowed, innings, whip FROM club_seasons
                      WHERE team='ATH' ''') == (2,2,2,0,12,20/12)
        assert one('''SELECT count(*), count(lineup_slot), count(position), count_if(is_dh),
                      count_if(reported_dh AND is_dh IS NULL) FROM game_starting_lineups''') == (40,36,36,2,2)
        assert one('''SELECT home_runs, away_runs, home_starter_id FROM game_summaries
                      WHERE game_number=1''') == (0,1,201)


def test_revision_idempotence_and_equivalence(mart, tmp_path):
    old = foundation.verify(mart)
    new, full = tmp_path/'incremental', tmp_path/'full'
    inputs = sources(tmp_path, corrected=True)
    seal = mart_build.build(new, mart, inputs, [2018])
    assert new.joinpath('mlb_statcast_2018.parquet').samefile(mart/'mlb_statcast_2018.parquet')
    assert seal == mart_build.build(new, mart, inputs, [2018])
    mart_build.build(full, None, inputs, [2018], full=True)
    # The edition stamp includes build time. Annual manifests bind all physical files.
    assert (new/'2018.json').read_bytes() == (full/'2018.json').read_bytes()
    same = tmp_path/'same'
    mart_build.build(same, new, inputs, [2018])
    assert all(p.samefile(same/p.name) for p in new.glob('*.parquet'))
    assert old == foundation.verify(mart) and old != seal
    with duckdb.connect() as db:
        assert db.execute('SELECT games, singles, doubles, steals FROM read_parquet(?) WHERE player_id=451',
                          [str(new/'player_batting_seasons_2018.parquet')]).fetchall() == [(1,1,0,0)]


def test_inconsistent_team_order_refused(tmp_path):
    root = tmp_path/'edition'
    with pytest.raises(ValueError, match='batting order'):
        mart_build.build(root, None, sources(tmp_path, bad_order=True), [2018])
    assert not root.exists()


def test_historical_pitch_replacement_rechecks_game_links(mart, tmp_path):
    _, pitches, _ = records()
    # A corrected full date no longer contains the second game's pitch observations.
    # Retrosheet still credits both games. Keep its native key and remove the MLB link.
    rows = [observation(**dict(p, game_date=str(p['game_date']))) for p in pitches if p['game_pk'] == 900]
    store_day(tmp_path, rows, STAMP.replace(day=7))
    inputs = tmp_path/'raw', tmp_path, tmp_path/'register.zip'
    new, full = tmp_path/'revision', tmp_path/'rebuilt'
    mart_build.build(new, mart, inputs, [2018])
    mart_build.build(full, None, inputs, [2018], full=True)
    assert (new/'2018.json').read_bytes() == (full/'2018.json').read_bytes()
    with duckdb.connect() as db:
        for edition, second_id in ((mart,700), (new,None)):
            assert db.execute('SELECT game_number,game_pk FROM read_parquet(?) ORDER BY game_number',
                              [str(edition/'game_summaries_2018.parquet')]).fetchall() == [(1,900), (2,second_id)]
            assert db.execute('SELECT count(*),count(game_pk) FROM read_parquet(?)',
                              [str(edition/'game_starting_lineups_2018.parquet')]).fetchone() == (40,40 if second_id else 20)
    foundation.verify(mart)
