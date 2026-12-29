"""Reviewed Savant and derived contracts. No source-discovered names become SQL grants."""

from .savant_catalog import SAVANT_FIELDS, SAVANT_GRAIN, SAVANT_NOTES
# Cache writes use floats for nullable integers. Only lossless integral casts are accepted.
TEXT = '''pitch_type player_name events description des game_type stand p_throws home_team
away_team type bb_type inning_topbot sv_id pitch_name if_fielding_alignment of_fielding_alignment'''.split()
INTEGERS = '''batter pitcher zone hit_location balls strikes game_year on_3b on_2b on_1b
outs_when_up inning game_pk fielder_2 fielder_3 fielder_4 fielder_5 fielder_6 fielder_7 fielder_8
fielder_9 launch_speed_angle at_bat_number pitch_number home_score away_score bat_score fld_score
post_away_score post_home_score post_bat_score post_fld_score home_score_diff bat_score_diff
age_pit_legacy age_bat_legacy age_pit age_bat n_thruorder_pitcher n_priorpa_thisgame_player_at_bat
pitcher_days_since_prev_game batter_days_since_prev_game pitcher_days_until_next_game
batter_days_until_next_game'''.split()
REALS = '''release_speed release_pos_x release_pos_z spin_dir spin_rate_deprecated break_angle_deprecated
break_length_deprecated pfx_x pfx_z plate_x plate_z hc_x hc_y tfs_deprecated tfs_zulu_deprecated
umpire vx0 vy0 vz0 ax ay az sz_top sz_bot hit_distance_sc launch_speed launch_angle effective_speed
release_spin_rate release_extension release_pos_y estimated_ba_using_speedangle
estimated_woba_using_speedangle woba_value woba_denom babip_value iso_value spin_axis
delta_home_win_exp delta_run_exp bat_speed swing_length miss_distance estimated_slg_using_speedangle
delta_pitcher_run_exp hyper_speed home_win_exp bat_win_exp api_break_z_with_gravity api_break_x_arm
api_break_x_batter_in arm_angle attack_angle attack_direction swing_path_tilt
intercept_ball_minus_batter_pos_x_inches intercept_ball_minus_batter_pos_y_inches'''.split()
NATIVE = ['game_date', *TEXT, *INTEGERS, *REALS]
PRIVATE = {'sv_id', 'des', 'umpire', 'spin_dir', *(k for k in NATIVE if k.endswith('_deprecated'))}
# Stable columns in the analytical edition, distinct from all new/unreviewed fields in raw.
PITCH_FLAGS = 'pitching_team batting_team automatic sequence_ok previous_pitch_type previous_description previous_pitcher'.split()
PITCHES = [k for k in NATIVE if k not in PRIVATE] + PITCH_FLAGS

# Code/label pairs checked across the sealed pitch partitions. Class labels
# do not imply either a particular grip or availability in any one year.
PITCH_LABELS = ('FF 4-Seam Fastball, SI Sinker, FC Cutter, FA Other, SL Slider, SV Slurve, '
                'ST Sweeper, CU Curveball, KC Knuckle Curve, CS Slow Curve, CH Changeup, '
                'FS Split-Finger, FO Forkball, KN Knuckleball, EP Eephus, SC Screwball, '
                'IN Intentional Ball, AB Automatic Ball, PO Pitch Out, UN Unknown. '
                'For non-bunt swings use description IN (swinging_strike, swinging_strike_blocked, '
                'foul, foul_tip, hit_into_play). Misses are the first two. type S includes called strikes. '
                'If including bunts, define bunt outcomes separately.')

NOTES = {
    'game_year': 'Year label supplied by source. Compare to game_date year.',
    'game_pk': 'MLB game ID, shared by both sides. PA key adds at_bat_number; pitch key adds pitch_number too.',
    'at_bat_number': 'PA number within game, not a charged at bat. May skip numbers.',
    'pitch_number': 'One-based source row within PA, including automatic decisions.',
    'sequence_ok': 'Unique consecutive source numbers 1..N in this PA. Not proof of all actual pitches or a completed trip.',
    'automatic': 'Description is automatic_ball or automatic_strike. A decision row need not represent a throw.',
    'previous_pitch_type': 'Prior recorded pitch_type within sequence_ok PA. May be missing even with a predecessor.',
    'previous_description': 'Prior decision within sequence_ok PA, including automatic awards.',
    'previous_pitcher': 'MLBAM ID on prior row of sequence_ok PA. Check for substitutions.',
    'type': 'Pitch result shorthand: B ball, S strike, X in play. See description for detail.',
    'pitch_name': 'Source classification label for pitch_type, not intent.',
    'hit_location': 'First fielder position code, not a landing coordinate.',
    'bb_type': 'Native ground_ball, line_drive, fly_ball or popup; not a launch-angle approximation.',
    'outs_when_up': 'Outs before this observation, not credited pitching outs.',
    'launch_speed_angle': 'Native EV/angle class: 1 weak, 2 topped, 3 under, 4 flare/burner, 5 solid, 6 barrel.',
    'spin_axis': 'Degrees in X-Z plane; 180 backspin, 0 topspin. Use circular comparisons.',
    'release_extension': 'Release extension in feet.',
    'effective_speed': 'Extension-adjusted perceived velocity (mph), not raw release speed.',
    'estimated_slg_using_speedangle': 'Estimated slugging on contact; check measured coverage. Not a probability.',
    'woba_value': 'Source outcome weight. Use matching woba_denom, not count of non-null rows.',
    'woba_denom': 'Source denominator contribution. Check eligibility, zeros and nulls by event.',
    'babip_value': 'Source BABIP result component; not a complete scoring denominator.',
    'iso_value': 'Source isolated-power component. For ISO check extra bases per AB.',
    'delta_home_win_exp': 'Change in home win expectancy across PA, not per-pitch leverage.',
    'delta_run_exp': 'Change in run expectancy across this pitch (runs).',
    'delta_pitcher_run_exp': 'Source pitcher run-expectancy change. Check sign/coverage rather than inferring it.',
    'bat_speed': 'Bat sweet-spot speed (mph). Mean over measured observations is not the official top-90% average.',
    'swing_length': 'Distance traveled by bat head (feet).',
    'miss_distance': 'Source swing miss distance. Unit/eligibility not established by CSV guide; inspect before use.',
    'hyper_speed': 'Adjusted EV, mph with a floor of 88, not raw EV.',
    'home_score_diff': 'Pre-observation home minus away runs.',
    'bat_score_diff': 'Pre-observation batting minus fielding runs.',
    'home_win_exp': 'Source home win expectancy, not leverage index.',
    'bat_win_exp': 'Source batting-side win expectancy, not leverage index.',
    'n_thruorder_pitcher': 'Source times through the order for pitcher; not necessarily meetings with one batter.',
    'n_priorpa_thisgame_player_at_bat': 'Source prior PAs in game for this batter.',
    'api_break_z_with_gravity': 'Vertical break including gravity, distinct from pfx_z. Verify source scale.',
    'arm_angle': 'Throwing shoulder-to-ball angle relative to horizontal (degrees).',
    'attack_angle': 'Vertical direction of bat sweet spot at impact (degrees).',
    'attack_direction': 'Horizontal direction of sweet spot vs center at impact (degrees), not ball spray.',
    'swing_path_tilt': 'Bat path plane tilt (degrees) over last 40 ms before contact.',
    'pitch_rows': 'All observed source decisions, including automatic rows and missing tracking.',
    'automatic_rows': 'Count of automatic_ball/automatic_strike rows; not necessarily the only non-throws.',
    'completed': 'Exactly one recognized completed event at an unambiguous end. Check sequence_ok separately.',
    'event_rows': 'Number of non-null event labels in this PA group.',
    'observed_order': 'First observed pitching entry rank on team; not certified order or starter.',
    'role': 'pitcher or batter. Separate populations even for the same player.',
    'team': 'Club in game/season and role, Savant coding. Historical codes may be relabeled.',
    'opponent': 'Opposing club; same code system as team.',
    'player_id': 'MLBAM ID for the specified role; nullable crosswalk in logs.',
    'season': 'Year of game dates. Group by game_type, role and team separately.',
    'pa_groups': 'Observed PA keys, including incomplete groups.',
    'missing_pa_numbers': 'Unused numbers from 1 to last observed PA number. Not necessarily missing PAs.',
    'completed_pa': 'Observed completed endings, attributed to last participants, not official scoring credit.',
    'at_bats': 'Observed completed AB component excluding walks, HBP, sacrifices and interference.',
    'hits': 'Singles through home runs on observed completed endings.',
    'strikeouts': 'Observed K including strikeout double plays (logs use credited totals).',
    'walks': 'Observed walk + intent_walk endings.',
    'games_played': 'Distinct observed game appearances within this grouping.',
    'participants': 'Distinct observed role IDs in this grouping, not a roster.',
    'entry_inning': 'Inning of first observed role interaction; not the substitution time.',
    'exit_inning': 'Inning of last observed role interaction; not the substitution time.',
}
for axis in 'xyz':
    NOTES['release_pos_'+axis] = f'Release {axis} in feet, catcher reference frame.'
    NOTES['v'+axis+'0'] = f'Velocity {axis}, ft/s at y=50 ft.'
    NOTES['a'+axis] = f'Acceleration {axis}, ft/s² at y=50 ft.'
for axis, direction in [('x','horizontal'), ('z','vertical')]:
    NOTES['pfx_'+axis] = f'Pitch movement, {direction} feet in catcher frame. Not plate location or total drop.'
    NOTES['plate_'+axis] = f'Crossing {direction} in catcher-view feet. Front through 2025; middle from 2026.'
for axis in 'xy':
    NOTES['hc_'+axis] = 'Hit chart '+axis+' coordinate; not surveyed feet, tracking path or a direct spray angle.'
    NOTES[f'intercept_ball_minus_batter_pos_{axis}_inches'] = 'Intercept minus batter center of mass, '+axis+' inches.'
for side in ('arm','batter_in'):
    NOTES['api_break_x_'+side] = ('Horizontal break toward '+('arm side' if side=='arm' else 'batter')+
        '. Guide says inches but cache magnitudes match pfx_x feet. Prefer pfx_x for scaled comparisons.')
for k in ('sz_top','sz_bot'):
    NOTES[k] = 'Strike zone '+('top' if k=='sz_top' else 'bottom')+' (ft), operator through 2025; ABS-defined from 2026.'
FIELDERS = {f'fielder_{pos}': label for pos, label in enumerate(('C','1B','2B','3B','SS','LF','CF','RF'), 2)}
for field, label in FIELDERS.items():
    NOTES[field] = f'Pre-pitch {"catcher" if label=="C" else label} MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference.'
for k in ('if','of'):
    NOTES[k+'_fielding_alignment'] = ('Infield' if k=='if' else 'Outfield')+' alignment category; not coordinates.'
for k in INTEGERS:
    if k.startswith('age_'): NOTES[k] = ('Batter' if 'bat' in k else 'Pitcher')+' age on '+('June 30' if 'legacy' in k else 'December 31')+'.'
    if '_days_' in k: NOTES[k] = k.replace('_',' ')+'. Future intervals are not known pregame.'
    if k.startswith('on_'): NOTES[k] = 'Runner MLBAM ID before decision at '+k[-2:]+'. Null usually empty; check state coverage.'
    if k.endswith('_score'): NOTES[k] = ('Post' if k.startswith('post_') else 'Pre')+'-decision runs for '+k.split('_')[-2]+' side; not necessarily final.'

GAME = 'game_pk game_date game_type'
SIDE = 'team opponent role player_id'
TOTALS = 'pitch_rows automatic_rows completed_pa hits strikeouts walks at_bats'
START = 'balls strikes on_1b on_2b on_3b outs_when_up bat_score fld_score pitcher batter'.split()
END = 'pitcher batter stand p_throws pitch_type events description post_bat_score post_fld_score woba_value woba_denom babip_value iso_value'.split()
DERIVED = {
    'plate_appearances': (GAME+' at_bat_number batting_team pitching_team inning inning_topbot sequence_ok pitch_rows automatic_rows pitcher_count batter_count event_rows completed hits strikeouts walks at_bats').split()+['first_'+k for k in START]+END,
    'appearances': (GAME+' '+SIDE+' entry_inning exit_inning first_pa last_pa first_number last_number observed_order '+TOTALS).split(),
    'games': (GAME+' home_team away_team pitch_rows automatic_rows pa_groups missing_pa_numbers completed_pa last_home_score last_away_score').split(),
    'player_seasons': ('season game_type team role player_id games_played '+TOTALS).split(),
    'team_seasons': ('season game_type team role participants games_played '+TOTALS).split(),
}
for k in START: NOTES['first_'+k] = 'First observed '+k+' in an unambiguous PA (check sequence_ok).'
for k in ('pitcher','batter'): NOTES[k+'_count'] = 'Distinct '+k+' IDs seen in PA; check for substitutions.'
for k in ('home','away'): NOTES['last_'+k+'_score'] = 'Last observed post-decision '+k+' runs, not certified final.'
for k in ('first','last'):
    NOTES[k+'_pa'] = k+' observed PA number in role.'
    NOTES[k+'_number'] = 'Pitch number within '+k+' observed PA in role.'
GRAINS = {
    'plate_appearances': 'game_pk + at_bat_number; ending pitcher/batter, events, first_* state, pitch_rows, hits, strikeouts, walks, at_bats. Check completed and sequence_ok separately.',
    'appearances': 'game_pk + team + role (pitcher/batter) + player_id. pitch_rows counts all decisions incl automatic_rows (not just completed_pa). entry_inning, exit_inning, observed_order (pitching proxy). Endings attributed to last IDs.',
    'games': 'game_pk; last observed scores, NOT verified results.',
    'player_seasons': 'season + game_type + team + role + player_id; sum across teams for player totals.',
    'team_seasons': 'season + game_type + team + role; never add pitcher and batter populations.',
    'logs': 'Retrosheet Daily Logs participant per gid/team/retro_id. lineup_slot 1–9, lineup_order=1 original. pa/ab/hits/home_runs/batting_strikeouts are batting. pitcher_order: 1 starter, 2+ relief, NULL non-pitcher. strikeouts/outs/batters_faced/earned_runs are pitching. runs/against repeat per team. Nullable link to appearances: game_pk + player_id + team AND appropriate role. Aggregate at the shared grain.',
}
LOG_FIELDS = '''gid game_date game_type game_pk game_number park_code team opponent retro_team retro_opponent is_home
runs against retro_id player_id lineup_slot lineup_order is_pinch_hitter is_pinch_runner is_dh pa ab hits home_runs rbi
batting_strikeouts pitcher_order is_starter outs strikeouts earned_runs batters_faced'''.split()
LOG_NOTES = {
    'team':'Savant team code. Use NYY, LAD, AZ and ATH. Check retro_team for Retrosheet codes.',
    'opponent':'Savant opponent code. Use retro_opponent for Retrosheet codes.',
    'gid':'Native Retrosheet game key, not MLB game_pk.', 'game_pk':'Nullable corroborated MLB game bridge. Use gid for all log games.',
    'game_number':'Retrosheet game number, including doubleheader distinction.', 'park_code':'Retrosheet site code, not assumed home park.',
    'retro_team':'Original Retrosheet club code.', 'retro_opponent':'Original Retrosheet opponent code.',
    'is_home':'Designated home side, accounting for park host batting first. Use park_code for actual venues and distinct park counts.',
    'runs':'Team final runs repeated per participant. Reduce to gid and team.', 'against':'Opponent final runs repeated per participant.',
    'retro_id':'Native Retrosheet participant ID. player_id is nullable bridged MLBAM.',
    'player_id':'Nullable MLBAM link. For player groups project player_id and retro_id separately. A combined text key loses verified directory labels.',
    'lineup_slot':'Batting slot 1–9 if assigned.', 'lineup_order':'Sequence within slot; 1 = original lineup.',
    'is_pinch_hitter':'Recorded pinch hitter.', 'is_pinch_runner':'Recorded pinch runner.', 'is_dh':'Recorded DH.',
    'pa':'Batting plate appearances.', 'ab':'Batting at bats.', 'hits':'Batting hits, not hits allowed.',
    'home_runs':'Batting home runs.', 'rbi':'Batting runs batted in.', 'batting_strikeouts':'Batting strikeouts.',
    'pitcher_order':'Recorded pitching order; NULL for non-pitchers.',
    'is_starter':'Starting pitcher. Require pitcher_order IS NOT NULL before classifying relief.',
    'outs':'Credited pitching outs; divide by 3 for innings, not decimal notation.',
    'strikeouts':'Credited pitching strikeouts.', 'earned_runs':'Pitcher earned runs.', 'batters_faced':'Credited batters faced.',
}

POSITIONS = ('P', *FIELDERS.values())
FIELDING_TOTALS = {
    'fielding_outs': 'Outs on defense at this position. Divide by 3 for innings. Zero can be a real appearance.',
    'putouts': 'Individual putouts credited at position.',
    'assists': 'Individual fielding assists.',
    'errors': 'Charged errors. No adjustment for range or difficulty.',
    'double_plays': 'Player participations, not distinct team double plays.',
    'triple_plays': 'Player participations, not distinct team triple plays.',
    'passed_balls': 'Passed balls allowed.',
    'wild_pitches': 'Wild pitches while catching, not errors charged to the catcher.',
    'stolen_bases_allowed': 'Stolen bases allowed.',
    'caught_stealing': 'Caught stealing recorded with this catcher.',
}
FIELDING_NOTES = {
    **{k:LOG_NOTES[k] for k in ('gid','retro_team','retro_id','team','player_id','game_pk')},
    'game_date':'Retrosheet game date, not necessarily the date of resumed play.',
    'game_type':'R regular including tiebreakers, F/D/L/W postseason rounds.',
    'position': 'Defensive assignment, one row per position played. No DH. Use logs for batting.',
    'position_number':'Standard 1 to 9: '+', '.join(POSITIONS)+'.',
    'position_order':'Retrosheet d_seq for this player. Neither a start flag nor a timeline of stints.',
    'started':'Starting assignment in teamstats start_f1–9. Count with COUNT_IF(started).',
    'reported_start':'Individual d_gs credit. Can conflict with team starters. Use started for the lineup.',
    **{k:v+(' Catcher only. NULL elsewhere.' if i>=6 else '') for i,(k,v) in enumerate(FIELDING_TOTALS.items())},
}
GRAINS.update(
    fielding='Retrosheet defense per gid + retro_team + retro_id + position. COUNT(DISTINCT gid) games, COUNT_IF(started) team-listed starts, SUM(fielding_outs)/3 innings. Aggregate positions BEFORE joining logs by native participant or role-filtered appearances by team + non-null game_pk + player_id.',
    savant_defense=SAVANT_GRAIN)
RELATION_NOTES = {'logs':LOG_NOTES,'fielding':FIELDING_NOTES,'savant_defense':SAVANT_NOTES}
RELATIONS = {**DERIVED, 'logs':LOG_FIELDS, 'fielding':list(FIELDING_NOTES), 'savant_defense':SAVANT_FIELDS}

# Reviewed materializations extend the same closed, permission-scoped catalog.
from . import mart_schema

RELATIONS.update({name:list(fields) for name,fields in mart_schema.FIELDS.items()})
GRAINS.update(mart_schema.GRAINS)
RELATION_NOTES.update({name:{k:f'{text} Unit: {unit}. {aggregation}'
                             for k,(_,text,unit,aggregation) in fields.items()}
                       for name,fields in mart_schema.FIELDS.items()})
