"""Reviewed Retrosheet mart contract. Source columns and rate expressions drive both ETL and documentation."""

PLAYER_KEY = 'season,game_type,team,retro_id'
ORDER = {
    'player_season_profiles': PLAYER_KEY,
    'player_batting_seasons': PLAYER_KEY,
    'player_pitching_seasons': PLAYER_KEY,
    'player_fielding_seasons': PLAYER_KEY + ',position',
    'club_seasons': 'season,game_type,team',
    'game_summaries': 'gid',
    'game_starting_lineups': 'gid,retro_team,retro_id',
}
_PURPOSE = {
    'player_season_profiles': 'Participation, roles, DH and ranked positions',
    'player_batting_seasons': 'Recorded batting credits and rates including zero-PA participants',
    'player_pitching_seasons': 'Outing credits, decisions and rates',
    'player_fielding_seasons': 'Position workloads, starts, shares and traditional credits',
    'club_seasons': 'Team results, batting, pitching and fielding from teamstats',
    'game_summaries': 'Recorded results, site and starters even without game_pk',
    'game_starting_lineups': 'Original batting slots and team-listed starting roles, including pitchers outside order',
}
GRAINS = {name: f'{purpose} per {ORDER[name]}.' for name, purpose in _PURPOSE.items()}
_PLAYER_JOIN = ('Match player tables on season, game_type, team, retro_id. Collapse positions first. '
                'For player totals pool components across teams, recompute rates and count distinct gid in logs '
                'for unique games (a player can play on both sides).')
JOINS = {
    'player_season_profiles': _PLAYER_JOIN + ' Participation establishes neither roster status nor eligibility.',
    'player_batting_seasons': _PLAYER_JOIN + ' Retrosheet batting credits can differ from observed PA endings.',
    'player_pitching_seasons': _PLAYER_JOIN + ' Individual earned runs can differ in sum from team earned runs.',
    'player_fielding_seasons': _PLAYER_JOIN + ' Exposure and scoring credits do not measure defensive quality.',
    'club_seasons': 'Join on season, game_type, team after grouping players. Never add team totals repeated by a join.',
    'game_summaries': 'Join logs by gid after reducing to games. Join games by mapped game_pk only. No inferred finality.',
    'game_starting_lineups': ('Join logs by gid, retro_team, retro_id. Match game_summaries by gid. '
                              'Filter lineup_slot IS NOT NULL for original batters. A starting defender can be a batting substitute.'),
}


DIMENSION_RULE = 'Dimension. Group or match, never sum.'


def _key(text, unit='code', dtype='VARCHAR'):
    return dtype, text, unit, DIMENSION_RULE


def _count(text, unit='events'):
    return 'BIGINT', text, unit, 'Sum disjoint rows. Missing source counts propagate to NULL.'


def _rate(text, unit='ratio'):
    return 'DOUBLE', text, unit, 'Recompute from pooled operands. NULL for zero denominator or missing input.'


def _flag(text):
    return 'BOOLEAN', text, 'flag', 'Count true rows within the stated grain.'


_YEAR = dict(season=_key('Year of Retrosheet game date.', 'year', 'BIGINT'),
             game_type=_key('Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds.'))
_GAME = dict(**_YEAR, gid=_key('Retrosheet game identifier.', 'ID'),
             game_date=_key('Retrosheet game date, possibly before resumed play.', 'date', 'DATE'),
             game_pk=_key('Verified MLB game link from logs. NULL if unmatched.', 'ID', 'BIGINT'))
_TEAM = dict(team=_key('Normalized Savant-compatible club code in logs.'),
             retro_team=_key('Native Retrosheet club in this game or season.'))
_PLAYER = dict(retro_id=_key('Native Retrosheet participant from logs.', 'ID'),
               player_id=_key('MLBAM crosswalk from logs. NULL if ambiguous or missing.', 'ID', 'BIGINT'))
_PERSON = {**_YEAR, **_TEAM, **_PLAYER}
_GAMES = _count('G, participant lines in logs including pitchers outside the batting order.', 'team-games')
_LINEUP = _count('Games assigned a batting slot (logs.lineup_slot), even without a PA.', 'games')

# Native suffixes use the same meaning in teamstats and the individual credit files.
BATTING = {
    'pa': ('b_pa', 'PA, plate appearances'), 'ab': ('b_ab', 'AB, charged at-bats'),
    'hits': ('b_h', 'H, hits'), 'doubles': ('b_d', '2B, doubles'), 'triples': ('b_t', '3B, triples'),
    'home_runs': ('b_hr', 'HR, home runs'), 'runs': ('b_r', 'R, runs scored'),
    'rbi': ('b_rbi', 'RBI, runs batted in'), 'walks': ('b_w', 'BB, walks including intentional walks'),
    'intentional_walks': ('b_iw', 'IBB, intentional walks included in BB'), 'hbp': ('b_hbp', 'HBP, hit by pitch'),
    'strikeouts': ('b_k', 'SO, batting strikeouts'), 'sf': ('b_sf', 'SF, sacrifice flies'),
    'sh': ('b_sh', 'SH, sacrifice hits'), 'steals': ('b_sb', 'SB, stolen bases'),
    'caught_stealing': ('b_cs', 'CS, caught stealing'),
}
PITCHING = {
    'outs': ('p_ipouts', 'Credited pitching outs'), 'batters_faced': ('p_bfp', 'BF, batters faced'),
    'hits_allowed': ('p_h', 'Hits allowed'), 'home_runs_allowed': ('p_hr', 'Home runs allowed'),
    'walks_allowed': ('p_w', 'Walks allowed including intentional walks'), 'strikeouts': ('p_k', 'SO, pitching strikeouts'),
    'runs_allowed': ('p_r', 'Runs allowed'), 'earned_runs': ('p_er', 'ER, earned runs charged'),
}
DEFENSE = {
    'putouts': ('d_po', 'PO, putouts'), 'assists': ('d_a', 'A, assists'), 'errors': ('d_e', 'E, fielding errors'),
    'double_plays': ('d_dp', 'DP, double plays'), 'triple_plays': ('d_tp', 'TP, triple plays'),
}
CATCHING = {
    'passed_balls': ('d_pb', 'Passed balls'), 'wild_pitches': ('d_wp', 'Wild pitches while catching'),
    'stolen_bases_allowed': ('d_sb', 'Stolen bases allowed'), 'caught_stealing': ('d_cs', 'Caught stealings on defense'),
}
TEAM_PITCHING = {'pitching_strikeouts' if k == 'strikeouts' else k: v for k, v in PITCHING.items()}
TEAM_CREDITS = {**BATTING, **TEAM_PITCHING, **DEFENSE,
                'wins': ('win', 'Team wins'), 'losses': ('loss', 'Team losses'), 'ties': ('tie', 'Team ties')}


def _credits(source, columns, extra=''):
    return {k: _count(f'{description} from {source}.{native}.{extra}', 'outs' if k == 'outs' else 'events')
            for k, (native, description) in columns.items()}


BAT_FORMULAS = {
    'singles': ('hits - doubles - triples - home_runs', _count, '1B, singles', 'hits'),
    'total_bases': ('hits + doubles + 2 * triples + 3 * home_runs', _count, 'TB, total bases', 'bases'),
    'avg': ('hits / nullif(ab, 0)', _rate, 'AVG, batting average', 'hits per AB'),
    'obp': ('(hits + walks + hbp) / nullif(ab + walks + hbp + sf, 0)', _rate, 'OBP, on-base percentage', 'fraction'),
    'slg': ('total_bases / nullif(ab, 0)', _rate, 'SLG, slugging percentage', 'bases per AB'),
    'ops': ('obp + slg', _rate, 'OPS, on-base plus slugging', 'index'),
}


def pitch_formulas(team=False):
    k = 'pitching_strikeouts' if team else 'strikeouts'
    return {
        'innings': ('outs / 3', _rate, 'IP, mathematical innings pitched (not .1/.2 notation)', 'innings'),
        'era': ('27 * earned_runs / nullif(outs, 0)', _rate, 'ERA, earned run average', 'ER per 9 innings'),
        'whip': ('3 * (walks_allowed + hits_allowed) / nullif(outs, 0)', _rate, 'WHIP, walks and hits per inning pitched', 'runners per inning'),
        'k_per_9': (f'27 * {k} / nullif(outs, 0)', _rate, 'K/9, strikeouts per nine innings', 'K per 9 innings'),
        'bb_per_9': ('27 * walks_allowed / nullif(outs, 0)', _rate, 'BB/9, walks per nine innings', 'BB per 9 innings'),
        'hr_per_9': ('27 * home_runs_allowed / nullif(outs, 0)', _rate, 'HR/9, home runs allowed per nine innings', 'HR per 9 innings'),
    }


def _derived(formulas):
    return {k: kind(f'{description} = {expression}.', unit)
            for k, (expression, kind, description, unit) in formulas.items()}


_RANK = 'Descending fielding_outs, then starts, games and finally ascending position number (1–9).'
FIELDS = {
    'player_batting_seasons': {
        **_PERSON, 'games': _GAMES, 'lineup_games': _LINEUP,
        **_credits('batting', BATTING), **_derived(BAT_FORMULAS),
    },
    'player_pitching_seasons': {
        **_PERSON, 'games': _count('G, credited pitching lines, including zero-out appearances.', 'games'),
        'starts': _count('GS, pitching starts (logs.pitcher_order = 1).', 'games'),
        'relief': _count('Relief appearances (logs.pitcher_order > 1).', 'games'),
        'wins': _count('W, pitching.wp credits.', 'wins'),
        'losses': _count('L, pitching.lp credits.', 'losses'),
        'saves': _count('SV, pitching.save credits.', 'saves'),
        **_credits('pitching', PITCHING), **_derived(pitch_formulas()),
    },
    'club_seasons': {
        **_YEAR, **_TEAM, 'games': _count('G, unique teamstats sides. Two sides per game.', 'team-games'),
        **_credits('teamstats', TEAM_CREDITS), **_derived(BAT_FORMULAS), **_derived(pitch_formulas(True)),
    },
    'player_fielding_seasons': {
        **_PERSON, 'position': _key('Recorded defensive position, P through RF. DH excluded.'),
        'games': _count('Fielding appearances at position including zero outs. Use profiles across positions.', 'position-games'),
        'starts': _count('Team-listed starts at position (fielding.started).', 'starts'),
        'reported_starts': _count('Separate d_gs starts from fielding.reported_start, possibly conflicting.', 'starts'),
        'fielding_outs': _count('Credited outs at position from fielding.fielding_outs.', 'outs'),
        'innings': _rate('Mathematical defensive innings = fielding_outs / 3.', 'innings'),
        'outs_share': _rate('Position outs / player fielding outs on this team in this season and competition.', 'fraction'),
        'starts_share': _rate('Position starts / player defensive starts on this team in this season and competition.', 'fraction'),
        **_credits('fielding', DEFENSE, ' Individual credits, DP/TP count player participations.'),
        **_credits('fielding', CATCHING, ' Catchers only, NULL elsewhere.'),
    },
    'player_season_profiles': {
        **_PERSON, 'games': _GAMES, 'lineup_games': _LINEUP,
        'lineup_starts': _count('Original batting slots (logs.lineup_order = 1).', 'games'),
        'pa': _count('Plate appearances from logs.pa.', 'PA'),
        'pitching_games': _count('Outings (logs.pitcher_order present).', 'games'),
        'pitching_starts': _count('Starts on mound (logs.is_starter).', 'games'),
        'pitching_outs': _count('Total logs.outs over pitching games. Zero for no outings.', 'outs'),
        'fielding_games': _count('Distinct fielding.gid across positions.', 'games'),
        'fielding_starts': _count('Games with a team-listed defensive start (fielding.started).', 'games'),
        'fielding_outs': _count('Total fielding.fielding_outs across positions. Zero for no defense.', 'outs'),
        'primary_position': _key('First defensive position by usage, NULL without defense. ' + _RANK),
        'secondary_positions': _key('All other positions by usage, comma separated. NULL if none. ' + _RANK),
        'dh_games': _count('Recorded DH games (logs.is_dh), including substitutions.', 'games'),
        'dh_starts': _count('Team-listed DH starts (teamstats.start_f10). Excludes unresolved DH flags.', 'games'),
    },
    'game_summaries': {
        **_GAME, 'game_number': _key('Retrosheet game number, 0 if unnumbered.', 'ordinal', 'BIGINT'),
        'park_code': _key('Recorded site in logs, independent of designated home.'),
        **{f'{side}_{key}': value for side in ('home', 'away') for key, value in (
            ('team', _key(f'Designated {side} club per logs, normalized code.')),
            ('runs', _count(f'Recorded {side} score from logs.runs once per game.', 'runs')),
            ('starter_retro_id', _key(f'Native {side} starting pitcher ID from logs.is_starter.', 'ID')),
            ('starter_id', _key(f'MLBAM {side} starter from logs.player_id. NULL if unlinked.', 'ID', 'BIGINT')),
        )},
        'used_dh': _flag('Game-level gameinfo.usedh, NULL if unknown. Does not prove either team used a DH.'),
        'suspend_date': _key('Date in gameinfo.suspend. NULL if not recorded. No inferred status.', 'date', 'DATE'),
        'box_available': _flag('Gameinfo.box indicates a recorded box score. NULL if unknown.'),
        'pbp_available': _flag('Gameinfo.pbp indicates play-by-play availability at source. NULL if unknown.'),
    },
    'game_starting_lineups': {
        **_GAME, **_TEAM, **_PLAYER,
        'lineup_slot': _key('Original slot from teamstats.start_l1–9 checked against logs. NULL for non-original batters.', 'slot', 'BIGINT'),
        'lineup_order': _key('Logs sequence in batting slot. 1 original, >1 substitute, NULL outside order.', 'ordinal', 'BIGINT'),
        'position': _key('Team starting assignment from fielding.started (start_f1–9). NULL if none listed.'),
        'is_dh': _flag('Team-listed DH (start_f10). NULL for an original with a DH flag but no team DH listed.'),
        'reported_dh': _flag('DH participation from logs.is_dh, independent of starting role.'),
        'is_pitcher': _flag('Starting pitcher per logs.is_starter. Can also bat or be DH.'),
    },
}
