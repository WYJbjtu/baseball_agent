# Analytical data dictionary

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

Identity linkage uses the [Chadwick Baseball Bureau Persons Register](https://github.com/chadwickbureau/register) under [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/).

Generated from reviewed metadata and validated Parquet schemas. Revision `dictionary-1` covers 16 tables and 465 columns.

The Aggregation column describes how to combine observations when a summary is useful. Under the [research processing policy](DETAILED_DATA_PROCESSING_POLICY.md), authorized observations can also be inspected individually. Check join cardinality before summing repeated credits.

The period and competition codes apply to all fields of the table. R covers regular games, S spring, F wild card, D division series, L league championship and W World Series. Check per-season tracking coverage and measured sample counts before aggregation.

The default NULL meaning is unrecorded or inapplicable. Keep measured zeros. Pool additive components within a common role and competition before computing rates. Column types use DuckDB SQL spelling.

| Relation | Columns | Source |
|---|---:|---|
| [`pitches`](#pitches) | 117 | Statcast decisions |
| [`plate_appearances`](#plate_appearances) | 42 | pitches by observed PA key |
| [`appearances`](#appearances) | 21 | pitches and completed plate_appearances |
| [`games`](#games) | 12 | pitches and plate_appearances |
| [`player_seasons`](#player_seasons) | 13 | appearances by player and role |
| [`team_seasons`](#team_seasons) | 13 | appearances by club and role |
| [`logs`](#logs) | 32 | Retrosheet gameinfo, batting and pitching with Chadwick and pitches linkage |
| [`fielding`](#fielding) | 23 | Retrosheet fielding, teamstats and logs |
| [`player_batting_seasons`](#player_batting_seasons) | 30 | Retrosheet batting and logs |
| [`player_pitching_seasons`](#player_pitching_seasons) | 26 | Retrosheet pitching and logs |
| [`club_seasons`](#club_seasons) | 49 | Retrosheet teamstats and game results |
| [`player_fielding_seasons`](#player_fielding_seasons) | 23 | Retrosheet fielding and teamstats via fielding |
| [`player_season_profiles`](#player_season_profiles) | 20 | Retrosheet logs, fielding and original assignments |
| [`game_summaries`](#game_summaries) | 19 | Retrosheet gameinfo and linked participants |
| [`game_starting_lineups`](#game_starting_lineups) | 15 | Retrosheet teamstats, logs and fielding |
| [`player_identities`](#player_identities) | 10 | player_seasons, logs, Chadwick and Retrosheet allplayers |

## `pitches`

Observed decision per game_pk + at_bat_number + pitch_number (candidate key). Includes automatic awards and untracked pitches. Check sequence_ok.

Many to games on game_pk, many to plate_appearances adding at_bat_number. Aggregate before joining credits. Locations and tracking can be missing.

Source — Statcast decisions. 2015-04-05 through 2026-09-14, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `game_date` | DATE | Game date | Recorded game date; the reader's start and end filters are inclusive and must belong to the selected season. | date | dimension, no sum | default |
| `pitch_type` | VARCHAR | Pitch type | Recorded classification such as FF, SI, SL or CH. Audit codes by season (including NULL and UN). SL/ST or SI/FT need explicit family choices; a documented code need not occur. | code | dimension, no sum | default |
| `player_name` | VARCHAR | Player name | Source display label for the pitcher, usually Family, Given. Resolve against pitcher ID in season scope. | label | dimension, no sum | default |
| `events` | VARCHAR | Events | Terminal label, normally NULL between outcomes. Exclude truncated_pa and administrative game_advisory for observed completed trips. Keep catcher_interf for PA, not AB. A pitch split here describes endings only. | code | dimension, no sum | no recorded ending label |
| `description` | VARCHAR | Description | Pitch outcome, distinct from terminal events. hit_into_play includes HR. foul and foul_tip are contact, swinging_strike_blocked is a miss. Classify bunts and pitchouts explicitly. | code | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | Competition code: R regular season; F, D, L and W are the postseason codes supported by this reader. Do not silently include spring or exhibition games. S denotes spring games. | code | dimension, no sum | default |
| `stand` | VARCHAR | Batting side | Batting side (L or R) used on this pitch, not an immutable switch-hitter or roster attribute. | code | dimension, no sum | default |
| `p_throws` | VARCHAR | Pitching hand | Pitching hand (L or R) on the recorded pitch. | code | dimension, no sum | default |
| `home_team` | VARCHAR | Home team | home club code | code | dimension, no sum | default |
| `away_team` | VARCHAR | Away team | visiting club code | code | dimension, no sum | default |
| `type` | VARCHAR | Type | Pitch result shorthand: B ball, S strike, X in play. See description for detail. | code | dimension, no sum | default |
| `bb_type` | VARCHAR | Batted ball type | Native ground_ball, line_drive, fly_ball or popup; not a launch-angle approximation. | code | dimension, no sum | default |
| `inning_topbot` | VARCHAR | Half inning | half inning: Top = home defense, Bot = away defense | code | dimension, no sum | default |
| `pitch_name` | VARCHAR | Pitch name | Source classification label for pitch_type, not intent. | label | dimension, no sum | default |
| `if_fielding_alignment` | VARCHAR | Infield alignment | Infield alignment category; not coordinates. | code | dimension, no sum | default |
| `of_fielding_alignment` | VARCHAR | Outfield alignment | Outfield alignment category; not coordinates. | code | dimension, no sum | default |
| `batter` | BIGINT | Batter | MLBAM ID of the batter; do not resolve a batter by joining the same row's player_name. | ID | dimension, no sum | default |
| `pitcher` | BIGINT | Pitcher | MLBAM ID of the pitcher. player_name is the pitcher's label, not the batter's name. | ID | dimension, no sum | default |
| `zone` | BIGINT | Zone | Reported location code: 1–9 inner grid, 11–14 outside sectors in the profiled export. Check categories and missing values. Not the umpire call or identical to a custom geometric frame. | code | dimension, no sum | default |
| `hit_location` | BIGINT | Hit location | First fielder position code, not a landing coordinate. | code | dimension, no sum | default |
| `balls` | BIGINT | Balls | Balls in the count before this pitch. | balls | dimension, no sum | default |
| `strikes` | BIGINT | Strikes | Strikes in the count before this pitch. | strikes | dimension, no sum | default |
| `game_year` | BIGINT | Game year | Year label supplied by source. Compare to game_date year. | year | dimension, no sum | default |
| `on_3b` | BIGINT | On 3b | Runner MLBAM ID before decision at 3b. Null usually empty; check state coverage. | ID | dimension, no sum | empty base or missing state |
| `on_2b` | BIGINT | On 2b | Runner MLBAM ID before decision at 2b. Null usually empty; check state coverage. | ID | dimension, no sum | empty base or missing state |
| `on_1b` | BIGINT | On 1b | Runner MLBAM ID before decision at 1b. Null usually empty; check state coverage. | ID | dimension, no sum | empty base or missing state |
| `outs_when_up` | BIGINT | Outs when up | Outs before this observation, not credited pitching outs. | outs | nonadditive | default |
| `inning` | BIGINT | Inning | Inning number, shared by both halves. MIN(inning) over a whole pitcher-game gives first observed inning, not a verified role or number of outs. | ordinal | dimension, no sum | default |
| `game_pk` | BIGINT | MLB game ID | MLB game ID, shared by both sides. PA key adds at_bat_number; pitch key adds pitch_number too. | ID | dimension, no sum | default |
| `fielder_2` | BIGINT | Observed C ID | Pre-pitch catcher MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_3` | BIGINT | Observed 1B ID | Pre-pitch 1B MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_4` | BIGINT | Observed 2B ID | Pre-pitch 2B MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_5` | BIGINT | Observed 3B ID | Pre-pitch 3B MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_6` | BIGINT | Observed SS ID | Pre-pitch SS MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_7` | BIGINT | Observed LF ID | Pre-pitch LF MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_8` | BIGINT | Observed CF ID | Pre-pitch CF MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `fielder_9` | BIGINT | Observed RF ID | Pre-pitch RF MLBAM ID. Count distinct game_pk for observed games here. No starting, innings or skill inference. | ID | dimension, no sum | default |
| `launch_speed_angle` | BIGINT | Launch speed angle | Native EV/angle class: 1 weak, 2 topped, 3 under, 4 flare/burner, 5 solid, 6 barrel. | code | dimension, no sum | default |
| `at_bat_number` | BIGINT | At bat number | PA number within game, not a charged at bat. May skip numbers. | ordinal | dimension, no sum | default |
| `pitch_number` | BIGINT | Pitch number | One-based source row within PA, including automatic decisions. | ordinal | dimension, no sum | default |
| `home_score` | BIGINT | Home score | Pre-decision runs for home side; not necessarily final. | runs | nonadditive | default |
| `away_score` | BIGINT | Away score | Pre-decision runs for away side; not necessarily final. | runs | nonadditive | default |
| `bat_score` | BIGINT | Bat score | Pre-decision runs for bat side; not necessarily final. | runs | nonadditive | default |
| `fld_score` | BIGINT | Fld score | Pre-decision runs for fld side; not necessarily final. | runs | nonadditive | default |
| `post_away_score` | BIGINT | Post away score | Post-decision runs for away side; not necessarily final. | runs | nonadditive | default |
| `post_home_score` | BIGINT | Post home score | Post-decision runs for home side; not necessarily final. | runs | nonadditive | default |
| `post_bat_score` | BIGINT | Post bat score | Post-decision runs for bat side; not necessarily final. | runs | nonadditive | default |
| `post_fld_score` | BIGINT | Post fld score | Post-decision runs for fld side; not necessarily final. | runs | nonadditive | default |
| `home_score_diff` | BIGINT | Home score diff | Pre-observation home minus away runs. | runs | nonadditive | default |
| `bat_score_diff` | BIGINT | Bat score diff | Pre-observation batting minus fielding runs. | runs | nonadditive | default |
| `age_pit_legacy` | BIGINT | Legacy pitcher age | Pitcher age on June 30. | years | dimension, no sum | default |
| `age_bat_legacy` | BIGINT | Legacy batter age | Batter age on June 30. | years | dimension, no sum | default |
| `age_pit` | BIGINT | Pitcher age | Pitcher age on December 31. | years | dimension, no sum | default |
| `age_bat` | BIGINT | Batter age | Batter age on December 31. | years | dimension, no sum | default |
| `n_thruorder_pitcher` | BIGINT | Pitcher lineup pass | Source times through the order for pitcher; not necessarily meetings with one batter. | ordinal | dimension, no sum | default |
| `n_priorpa_thisgame_player_at_bat` | BIGINT | Prior PA in game | Source prior PAs in game for this batter. | PA | nonadditive | default |
| `pitcher_days_since_prev_game` | BIGINT | Pitcher days since prev game | pitcher days since prev game. Future intervals are not known pregame. | days | dimension, no sum | default |
| `batter_days_since_prev_game` | BIGINT | Batter days since prev game | batter days since prev game. Future intervals are not known pregame. | days | dimension, no sum | default |
| `pitcher_days_until_next_game` | BIGINT | Pitcher days until next game | pitcher days until next game. Future intervals are not known pregame. | days | dimension, no sum | default |
| `batter_days_until_next_game` | BIGINT | Batter days until next game | batter days until next game. Future intervals are not known pregame. | days | dimension, no sum | default |
| `release_speed` | DOUBLE | Release speed | Pitch release velocity in miles per hour, not the speed of a batted ball. Early tracking and Statcast measurements need not be interchangeable. | mph | summarize measured sample with n | default |
| `release_pos_x` | DOUBLE | Release pos x | Release x in feet, catcher reference frame. | feet | summarize measured sample with n | default |
| `release_pos_z` | DOUBLE | Release pos z | Release z in feet, catcher reference frame. | feet | summarize measured sample with n | default |
| `pfx_x` | DOUBLE | Horizontal movement | Pitch movement, horizontal feet in catcher frame. Not plate location or total drop. | feet | summarize measured sample with n | default |
| `pfx_z` | DOUBLE | Vertical movement | Pitch movement, vertical feet in catcher frame. Not plate location or total drop. | feet | summarize measured sample with n | default |
| `plate_x` | DOUBLE | Plate x | Crossing horizontal in catcher-view feet. Front through 2025; middle from 2026. | feet | summarize measured sample with n | default |
| `plate_z` | DOUBLE | Plate z | Crossing vertical in catcher-view feet. Front through 2025; middle from 2026. | feet | summarize measured sample with n | default |
| `hc_x` | DOUBLE | Chart x | Hit chart x coordinate; not surveyed feet, tracking path or a direct spray angle. | chart units | summarize measured sample with n | default |
| `hc_y` | DOUBLE | Chart y | Hit chart y coordinate; not surveyed feet, tracking path or a direct spray angle. | chart units | summarize measured sample with n | default |
| `vx0` | DOUBLE | Velocity x | Velocity x, ft/s at y=50 ft. | ft/s | summarize measured sample with n | default |
| `vy0` | DOUBLE | Velocity y | Velocity y, ft/s at y=50 ft. | ft/s | summarize measured sample with n | default |
| `vz0` | DOUBLE | Velocity z | Velocity z, ft/s at y=50 ft. | ft/s | summarize measured sample with n | default |
| `ax` | DOUBLE | Acceleration x | Acceleration x, ft/s² at y=50 ft. | ft/s² | summarize measured sample with n | default |
| `ay` | DOUBLE | Acceleration y | Acceleration y, ft/s² at y=50 ft. | ft/s² | summarize measured sample with n | default |
| `az` | DOUBLE | Acceleration z | Acceleration z, ft/s² at y=50 ft. | ft/s² | summarize measured sample with n | default |
| `sz_top` | DOUBLE | Strike zone top | Strike zone top (ft), operator through 2025; ABS-defined from 2026. | feet | summarize measured sample with n | default |
| `sz_bot` | DOUBLE | Strike zone bottom | Strike zone bottom (ft), operator through 2025; ABS-defined from 2026. | feet | summarize measured sample with n | default |
| `hit_distance_sc` | DOUBLE | Hit distance sc | Projected batted-ball distance in feet when available. | feet | summarize measured sample with n | default |
| `launch_speed` | DOUBLE | Launch speed | Measured ball exit speed in mph, also present on many fouls. For fair-contact EV use description=hit_into_play and count measured speeds. Not bat speed or pitch release speed. | mph | summarize measured sample with n | default |
| `launch_angle` | DOUBLE | Launch angle | Vertical launch angle in degrees, not spray direction. State angle bands and count measured in-play angles; EV and angle coverage can differ. | degrees | summarize measured sample with n | default |
| `effective_speed` | DOUBLE | Effective speed | Extension-adjusted perceived velocity (mph), not raw release speed. | mph | summarize measured sample with n | default |
| `release_spin_rate` | DOUBLE | Release spin rate | Spin of the pitch in revolutions per minute. The reader excludes missing values from the mean. | rpm | summarize measured sample with n | default |
| `release_extension` | DOUBLE | Release extension | Release extension in feet. | feet | summarize measured sample with n | default |
| `release_pos_y` | DOUBLE | Release pos y | Release y in feet, catcher reference frame. | feet | summarize measured sample with n | default |
| `estimated_ba_using_speedangle` | DOUBLE | Estimated batting average on contact | Estimated hit probability. On eligible in-play rows sum for expected hits or average for a contact rate; match observed hits to the same non-null estimates. Not an observed hit. | probability | nonadditive | default |
| `estimated_woba_using_speedangle` | DOUBLE | Estimated weighted on-base value | Estimated weighted on-base value, not a probability. Can be populated on non-contact events too. Specify the contact subset or a full wOBA denominator and scoring convention. | weight | nonadditive | default |
| `woba_value` | DOUBLE | Weighted on-base value | Source outcome weight. Use matching woba_denom, not count of non-null rows. | weight | sum aligned contributions, divide by pooled woba_denom | default |
| `woba_denom` | DOUBLE | Weighted on-base denominator | Source denominator contribution. Check eligibility, zeros and nulls by event. | weight | sum aligned contributions, divide by pooled woba_denom | default |
| `babip_value` | DOUBLE | Batting average on balls in play component | Source BABIP result component; not a complete scoring denominator. | component | nonadditive | default |
| `iso_value` | DOUBLE | Isolated power component | Source isolated-power component. For ISO check extra bases per AB. | component | nonadditive | default |
| `spin_axis` | DOUBLE | Spin axis | Degrees in X-Z plane; 180 backspin, 0 topspin. Use circular comparisons. | degrees | circular statistic | default |
| `delta_home_win_exp` | DOUBLE | Home win expectancy change | Change in home win expectancy across PA, not per-pitch leverage. | probability change | nonadditive | default |
| `delta_run_exp` | DOUBLE | Run expectancy change | Change in run expectancy across this pitch (runs). | runs | sum once per decision | default |
| `bat_speed` | DOUBLE | Bat speed | Bat sweet-spot speed (mph). Mean over measured observations is not the official top-90% average. | mph | summarize measured sample with n | default |
| `swing_length` | DOUBLE | Swing length | Distance traveled by bat head (feet). | feet | summarize measured sample with n | default |
| `miss_distance` | DOUBLE | Miss distance | Source swing miss distance. Unit/eligibility not established by CSV guide; inspect before use. | scale uncertain | summarize measured sample with n | default |
| `estimated_slg_using_speedangle` | DOUBLE | Estimated slugging on contact | Estimated slugging on contact; check measured coverage. Not a probability. | component | nonadditive | default |
| `delta_pitcher_run_exp` | DOUBLE | Pitcher run expectancy change | Source pitcher run-expectancy change. Check sign/coverage rather than inferring it. | runs | nonadditive | default |
| `hyper_speed` | DOUBLE | Hyper speed | Adjusted EV, mph with a floor of 88, not raw EV. | mph | summarize measured sample with n | default |
| `home_win_exp` | DOUBLE | Home win expectancy | Source home win expectancy, not leverage index. | probability | nonadditive | default |
| `bat_win_exp` | DOUBLE | Batting win expectancy | Source batting-side win expectancy, not leverage index. | probability | nonadditive | default |
| `api_break_z_with_gravity` | DOUBLE | Api break z with gravity | Vertical break including gravity, distinct from pfx_z. Verify source scale. | scale uncertain | summarize measured sample with n | default |
| `api_break_x_arm` | DOUBLE | Api break x arm | Horizontal break toward arm side. Guide says inches but cache magnitudes match pfx_x feet. Prefer pfx_x for scaled comparisons. | scale uncertain | summarize measured sample with n | default |
| `api_break_x_batter_in` | DOUBLE | Api break x batter in | Horizontal break toward batter. Guide says inches but cache magnitudes match pfx_x feet. Prefer pfx_x for scaled comparisons. | scale uncertain | summarize measured sample with n | default |
| `arm_angle` | DOUBLE | Arm angle | Throwing shoulder-to-ball angle relative to horizontal (degrees). | degrees | summarize measured sample with n | default |
| `attack_angle` | DOUBLE | Attack angle | Vertical direction of bat sweet spot at impact (degrees). | degrees | summarize measured sample with n | default |
| `attack_direction` | DOUBLE | Attack direction | Horizontal direction of sweet spot vs center at impact (degrees), not ball spray. | degrees | summarize measured sample with n | default |
| `swing_path_tilt` | DOUBLE | Swing path tilt | Bat path plane tilt (degrees) over last 40 ms before contact. | degrees | summarize measured sample with n | default |
| `intercept_ball_minus_batter_pos_x_inches` | DOUBLE | Intercept ball minus batter pos x inches | Intercept minus batter center of mass, x inches. | inches | summarize measured sample with n | default |
| `intercept_ball_minus_batter_pos_y_inches` | DOUBLE | Intercept ball minus batter pos y inches | Intercept minus batter center of mass, y inches. | inches | summarize measured sample with n | default |
| `pitching_team` | VARCHAR | Pitching team | fielding club code. Top means home pitching, Bot means away pitching. | code | dimension, no sum | default |
| `batting_team` | VARCHAR | Batting team | hitting club code. Top means home pitching, Bot means away pitching. | code | dimension, no sum | default |
| `automatic` | BOOLEAN | Automatic | Description is automatic_ball or automatic_strike. A decision row need not represent a throw. | flag | count true in scope | default |
| `sequence_ok` | BOOLEAN | Sequence ok | Unique consecutive source numbers 1..N in this PA. Not proof of all actual pitches or a completed trip. | flag | once per PA | default |
| `previous_pitch_type` | VARCHAR | Previous pitch type | Prior recorded pitch_type within sequence_ok PA. May be missing even with a predecessor. | code | dimension, no sum | no ordered predecessor or missing value |
| `previous_description` | VARCHAR | Previous description | Prior decision within sequence_ok PA, including automatic awards. | code | dimension, no sum | no ordered predecessor or missing value |
| `previous_pitcher` | BIGINT | Previous pitcher | MLBAM ID on prior row of sequence_ok PA. Check for substitutions. | ID | dimension, no sum | no ordered predecessor or missing value |

## `plate_appearances`

game_pk + at_bat_number; ending pitcher/batter, events, first_* state, pitch_rows, hits, strikeouts, walks, at_bats. Check completed and sequence_ok separately.

Many to games via game_pk. Collapse pitches by this PA key before joining. Observed endings can disagree with scored credits.

Source — pitches by observed PA key. 2015-04-05 through 2026-09-14, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `game_pk` | BIGINT | MLB game ID | MLB game ID, shared by both sides. PA key adds at_bat_number; pitch key adds pitch_number too. | ID | dimension, no sum | default |
| `game_date` | DATE | Game date | Recorded game date; the reader's start and end filters are inclusive and must belong to the selected season. | date | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | Competition code: R regular season; F, D, L and W are the postseason codes supported by this reader. Do not silently include spring or exhibition games. S denotes spring games. | code | dimension, no sum | default |
| `at_bat_number` | BIGINT | At bat number | PA number within game, not a charged at bat. May skip numbers. | ordinal | dimension, no sum | default |
| `batting_team` | VARCHAR | Batting team | hitting club code | code | dimension, no sum | default |
| `pitching_team` | VARCHAR | Pitching team | fielding club code | code | dimension, no sum | default |
| `inning` | BIGINT | Inning | Inning number, shared by both halves. MIN(inning) over a whole pitcher-game gives first observed inning, not a verified role or number of outs. | ordinal | dimension, no sum | default |
| `inning_topbot` | VARCHAR | Half inning | half inning: Top = home defense, Bot = away defense | code | dimension, no sum | default |
| `sequence_ok` | BOOLEAN | Sequence ok | Unique consecutive source numbers 1..N in this PA. Not proof of all actual pitches or a completed trip. | flag | count true in scope | default |
| `pitch_rows` | BIGINT | Pitch rows | All observed source decisions, including automatic rows and missing tracking. | decisions | sum disjoint records within role | default |
| `automatic_rows` | BIGINT | Automatic rows | Count of automatic_ball/automatic_strike rows; not necessarily the only non-throws. | decisions | sum disjoint records within role | default |
| `pitcher_count` | BIGINT | Pitcher count | Distinct pitcher IDs seen in PA; check for substitutions. | players | nonadditive | default |
| `batter_count` | BIGINT | Batter count | Distinct batter IDs seen in PA; check for substitutions. | players | nonadditive | default |
| `event_rows` | BIGINT | Event rows | Number of non-null event labels in this PA group. | decisions | sum disjoint records within role | default |
| `completed` | BOOLEAN | Completed | Exactly one recognized completed event at an unambiguous end. Check sequence_ok separately. | flag | count true in scope | default |
| `hits` | INTEGER | Hits | Singles through home runs on observed completed endings. One if credited to the observed ending, zero otherwise among completed PAs. | count | sum disjoint records within role | no unambiguous completed ending |
| `strikeouts` | INTEGER | Strikeouts | Observed K including strikeout double plays (logs use credited totals). One if credited to the observed ending, zero otherwise among completed PAs. | count | sum disjoint records within role | no unambiguous completed ending |
| `walks` | INTEGER | Walks | Observed walk + intent_walk endings. One if credited to the observed ending, zero otherwise among completed PAs. | count | sum disjoint records within role | no unambiguous completed ending |
| `at_bats` | INTEGER | At bats | Observed completed AB component excluding walks, HBP, sacrifices and interference. One if credited to the observed ending, zero otherwise among completed PAs. | count | sum disjoint records within role | no unambiguous completed ending |
| `first_balls` | BIGINT | First balls | First observed decision. Balls in the count before this pitch. | balls | dimension, no sum | ambiguous order or unavailable source value |
| `first_strikes` | BIGINT | First strikes | First observed decision. Strikes in the count before this pitch. | strikes | dimension, no sum | ambiguous order or unavailable source value |
| `first_on_1b` | BIGINT | First on 1b | First observed decision. Runner MLBAM ID before decision at 1b. Null usually empty; check state coverage. | ID | dimension, no sum | ambiguous order, empty base or unavailable source value |
| `first_on_2b` | BIGINT | First on 2b | First observed decision. Runner MLBAM ID before decision at 2b. Null usually empty; check state coverage. | ID | dimension, no sum | ambiguous order, empty base or unavailable source value |
| `first_on_3b` | BIGINT | First on 3b | First observed decision. Runner MLBAM ID before decision at 3b. Null usually empty; check state coverage. | ID | dimension, no sum | ambiguous order, empty base or unavailable source value |
| `first_outs_when_up` | BIGINT | First outs when up | First observed decision. Outs before this observation, not credited pitching outs. | outs | nonadditive | ambiguous order or unavailable source value |
| `first_bat_score` | BIGINT | First bat score | First observed decision. Pre-decision runs for bat side; not necessarily final. | runs | nonadditive | ambiguous order or unavailable source value |
| `first_fld_score` | BIGINT | First fld score | First observed decision. Pre-decision runs for fld side; not necessarily final. | runs | nonadditive | ambiguous order or unavailable source value |
| `first_pitcher` | BIGINT | First pitcher | First observed decision. MLBAM ID of the pitcher. player_name is the pitcher's label, not the batter's name. | ID | dimension, no sum | ambiguous order or unavailable source value |
| `first_batter` | BIGINT | First batter | First observed decision. MLBAM ID of the batter; do not resolve a batter by joining the same row's player_name. | ID | dimension, no sum | ambiguous order or unavailable source value |
| `pitcher` | BIGINT | Pitcher | Last observed decision. MLBAM ID of the pitcher. player_name is the pitcher's label, not the batter's name. | ID | dimension, no sum | ambiguous order or unavailable source value |
| `batter` | BIGINT | Batter | Last observed decision. MLBAM ID of the batter; do not resolve a batter by joining the same row's player_name. | ID | dimension, no sum | ambiguous order or unavailable source value |
| `stand` | VARCHAR | Batting side | Last observed decision. Batting side (L or R) used on this pitch, not an immutable switch-hitter or roster attribute. | code | dimension, no sum | ambiguous order or unavailable source value |
| `p_throws` | VARCHAR | Pitching hand | Last observed decision. Pitching hand (L or R) on the recorded pitch. | code | dimension, no sum | ambiguous order or unavailable source value |
| `pitch_type` | VARCHAR | Pitch type | Last observed decision. Recorded classification such as FF, SI, SL or CH. Audit codes by season (including NULL and UN). SL/ST or SI/FT need explicit family choices; a documented code need not occur. | code | dimension, no sum | ambiguous order or unavailable source value |
| `events` | VARCHAR | Events | Last observed decision. Terminal label, normally NULL between outcomes. Exclude truncated_pa and administrative game_advisory for observed completed trips. Keep catcher_interf for PA, not AB. A pitch split here describes endings only. | code | dimension, no sum | ambiguous order or no recorded event on last decision |
| `description` | VARCHAR | Description | Last observed decision. Pitch outcome, distinct from terminal events. hit_into_play includes HR. foul and foul_tip are contact, swinging_strike_blocked is a miss. Classify bunts and pitchouts explicitly. | code | dimension, no sum | ambiguous order or unavailable source value |
| `post_bat_score` | BIGINT | Post bat score | Last observed decision. Post-decision runs for bat side; not necessarily final. | runs | nonadditive | ambiguous order or unavailable source value |
| `post_fld_score` | BIGINT | Post fld score | Last observed decision. Post-decision runs for fld side; not necessarily final. | runs | nonadditive | ambiguous order or unavailable source value |
| `woba_value` | DOUBLE | Weighted on-base value | Last observed decision. Source outcome weight. Use matching woba_denom, not count of non-null rows. | weight | sum aligned contributions, divide by pooled woba_denom | ambiguous order or unavailable source value |
| `woba_denom` | DOUBLE | Weighted on-base denominator | Last observed decision. Source denominator contribution. Check eligibility, zeros and nulls by event. | weight | sum aligned contributions, divide by pooled woba_denom | ambiguous order or unavailable source value |
| `babip_value` | DOUBLE | Batting average on balls in play component | Last observed decision. Source BABIP result component; not a complete scoring denominator. | component | nonadditive | ambiguous order or unavailable source value |
| `iso_value` | DOUBLE | Isolated power component | Last observed decision. Source isolated-power component. For ISO check extra bases per AB. | component | nonadditive | ambiguous order or unavailable source value |

## `appearances`

game_pk + team + role (pitcher/batter) + player_id. pitch_rows counts all decisions incl automatic_rows (not just completed_pa). entry_inning, exit_inning, observed_order (pitching proxy). Endings attributed to last IDs.

Join logs on non-null game_pk, team and player_id after selecting one role. Two roles can describe the same game.

Source — pitches and completed plate_appearances. 2015-04-05 through 2026-09-14, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `game_pk` | BIGINT | MLB game ID | MLB game ID, shared by both sides. PA key adds at_bat_number; pitch key adds pitch_number too. | ID | dimension, no sum | default |
| `game_date` | DATE | Game date | Recorded game date; the reader's start and end filters are inclusive and must belong to the selected season. | date | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | Competition code: R regular season; F, D, L and W are the postseason codes supported by this reader. Do not silently include spring or exhibition games. S denotes spring games. | code | dimension, no sum | default |
| `team` | VARCHAR | Team | Club in game/season and role, Savant coding. Historical codes may be relabeled. | code | dimension, no sum | default |
| `opponent` | VARCHAR | Opponent | Opposing club; same code system as team. | code | dimension, no sum | default |
| `role` | VARCHAR | Role | pitcher or batter. Separate populations even for the same player. | code | dimension, no sum | default |
| `player_id` | BIGINT | Player id | MLBAM ID for the specified role; nullable crosswalk in logs. | ID | dimension, no sum | default |
| `entry_inning` | BIGINT | Entry inning | Inning of first observed role interaction; not the substitution time. | ordinal | dimension, no sum | default |
| `exit_inning` | BIGINT | Exit inning | Inning of last observed role interaction; not the substitution time. | ordinal | dimension, no sum | default |
| `first_pa` | BIGINT | First pa | first observed PA number in role. | ordinal | dimension, no sum | default |
| `last_pa` | BIGINT | Last pa | last observed PA number in role. | ordinal | dimension, no sum | default |
| `first_number` | BIGINT | First number | Pitch number within first observed PA in role. | ordinal | dimension, no sum | default |
| `last_number` | BIGINT | Last number | Pitch number within last observed PA in role. | ordinal | dimension, no sum | default |
| `observed_order` | BIGINT | Observed order | First observed pitching entry rank on team; not certified order or starter. | ordinal | dimension, no sum | batter or team pitching order unresolved |
| `pitch_rows` | BIGINT | Pitch rows | All observed source decisions, including automatic rows and missing tracking. | decisions | sum disjoint records within role | default |
| `automatic_rows` | BIGINT | Automatic rows | Count of automatic_ball/automatic_strike rows; not necessarily the only non-throws. | decisions | sum disjoint records within role | default |
| `completed_pa` | BIGINT | Completed pa | Observed completed endings, attributed to last participants, not official scoring credit. Sum within role for last observed participants. Zero includes no completed endings. | PA | sum disjoint records within role | default |
| `hits` | BIGINT | Hits | Singles through home runs on observed completed endings. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `strikeouts` | BIGINT | Strikeouts | Observed K including strikeout double plays (logs use credited totals). Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `walks` | BIGINT | Walks | Observed walk + intent_walk endings. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `at_bats` | BIGINT | At bats | Observed completed AB component excluding walks, HBP, sacrifices and interference. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |

## `games`

game_pk; last observed scores, NOT verified results.

Use non-null game_pk to match game_summaries. Count the game once across both clubs.

Source — pitches and plate_appearances. 2015-04-05 through 2026-09-14, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `game_pk` | BIGINT | MLB game ID | MLB game ID, shared by both sides. PA key adds at_bat_number; pitch key adds pitch_number too. | ID | dimension, no sum | default |
| `game_date` | DATE | Game date | Recorded game date; the reader's start and end filters are inclusive and must belong to the selected season. | date | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | Competition code: R regular season; F, D, L and W are the postseason codes supported by this reader. Do not silently include spring or exhibition games. S denotes spring games. | code | dimension, no sum | default |
| `home_team` | VARCHAR | Home team | home club code | code | dimension, no sum | default |
| `away_team` | VARCHAR | Away team | visiting club code | code | dimension, no sum | default |
| `pitch_rows` | BIGINT | Pitch rows | All observed source decisions, including automatic rows and missing tracking. | decisions | sum disjoint records within role | default |
| `automatic_rows` | BIGINT | Automatic rows | Count of automatic_ball/automatic_strike rows; not necessarily the only non-throws. | decisions | sum disjoint records within role | default |
| `pa_groups` | BIGINT | Pa groups | Observed PA keys, including incomplete groups. | PA | sum disjoint records within role | default |
| `missing_pa_numbers` | BIGINT | Missing pa numbers | Unused numbers from 1 to last observed PA number. Not necessarily missing PAs. | PA numbers | sum disjoint records within role | default |
| `completed_pa` | BIGINT | Completed pa | Observed completed endings, attributed to last participants, not official scoring credit. | PA | sum disjoint records within role | default |
| `last_home_score` | BIGINT | Home club runs at last decision | Last observed post-decision home runs, not certified final. | runs | nonadditive | unreliable sequencing or missing post-score |
| `last_away_score` | BIGINT | Away club runs at last decision | Last observed post-decision away runs, not certified final. | runs | nonadditive | unreliable sequencing or missing post-score |

## `player_seasons`

season + game_type + team + role + player_id; sum across teams for player totals.

Many to team_seasons via season, game_type, team and role. Never add both roles. Compare to credits only for corresponding periods.

Source — appearances by player and role. 2015-04-05 through 2026-09-14, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of game dates. Group by game_type, role and team separately. | year | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | Competition code: R regular season; F, D, L and W are the postseason codes supported by this reader. Do not silently include spring or exhibition games. S denotes spring games. | code | dimension, no sum | default |
| `team` | VARCHAR | Team | Club in game/season and role, Savant coding. Historical codes may be relabeled. | code | dimension, no sum | default |
| `role` | VARCHAR | Role | pitcher or batter. Separate populations even for the same player. | code | dimension, no sum | default |
| `player_id` | BIGINT | Player id | MLBAM ID for the specified role; nullable crosswalk in logs. | ID | dimension, no sum | default |
| `games_played` | BIGINT | Games played | Distinct observed game appearances within this grouping. | games | distinct games, overlapping participants | default |
| `pitch_rows` | BIGINT | Pitch rows | All observed source decisions, including automatic rows and missing tracking. | decisions | sum disjoint records within role | default |
| `automatic_rows` | BIGINT | Automatic rows | Count of automatic_ball/automatic_strike rows; not necessarily the only non-throws. | decisions | sum disjoint records within role | default |
| `completed_pa` | BIGINT | Completed pa | Observed completed endings, attributed to last participants, not official scoring credit. Sum within role for last observed participants. Zero includes no completed endings. | PA | sum disjoint records within role | default |
| `hits` | BIGINT | Hits | Singles through home runs on observed completed endings. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `strikeouts` | BIGINT | Strikeouts | Observed K including strikeout double plays (logs use credited totals). Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `walks` | BIGINT | Walks | Observed walk + intent_walk endings. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `at_bats` | BIGINT | At bats | Observed completed AB component excluding walks, HBP, sacrifices and interference. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |

## `team_seasons`

season + game_type + team + role; never add pitcher and batter populations.

Match club_seasons via season, team and game_type for one role. Observed decisions do not certify a result or complete schedule.

Source — appearances by club and role. 2015-04-05 through 2026-09-14, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of game dates. Group by game_type, role and team separately. | year | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | Competition code: R regular season; F, D, L and W are the postseason codes supported by this reader. Do not silently include spring or exhibition games. S denotes spring games. | code | dimension, no sum | default |
| `team` | VARCHAR | Team | Club in game/season and role, Savant coding. Historical codes may be relabeled. | code | dimension, no sum | default |
| `role` | VARCHAR | Role | pitcher or batter. Separate populations even for the same player. | code | dimension, no sum | default |
| `participants` | BIGINT | Participants | Distinct observed role IDs in this grouping, not a roster. | players | nonadditive | default |
| `games_played` | BIGINT | Games played | Distinct observed game appearances within this grouping. | games | distinct games, overlapping participants | default |
| `pitch_rows` | BIGINT | Pitch rows | All observed source decisions, including automatic rows and missing tracking. | decisions | sum disjoint records within role | default |
| `automatic_rows` | BIGINT | Automatic rows | Count of automatic_ball/automatic_strike rows; not necessarily the only non-throws. | decisions | sum disjoint records within role | default |
| `completed_pa` | BIGINT | Completed pa | Observed completed endings, attributed to last participants, not official scoring credit. Sum within role for last observed participants. Zero includes no completed endings. | PA | sum disjoint records within role | default |
| `hits` | BIGINT | Hits | Singles through home runs on observed completed endings. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `strikeouts` | BIGINT | Strikeouts | Observed K including strikeout double plays (logs use credited totals). Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `walks` | BIGINT | Walks | Observed walk + intent_walk endings. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |
| `at_bats` | BIGINT | At bats | Observed completed AB component excluding walks, HBP, sacrifices and interference. Sum within role for last observed participants. Zero includes no completed endings. | count | sum disjoint records within role | default |

## `logs`

Retrosheet Daily Logs participant per gid/team/retro_id. lineup_slot 1–9, lineup_order=1 original. pa/ab/hits/home_runs/batting_strikeouts are batting. pitcher_order: 1 starter, 2+ relief, NULL non-pitcher. strikeouts/outs/batters_faced/earned_runs are pitching. runs/against repeat per team. Nullable link to appearances: game_pk + player_id + team AND appropriate role. Aggregate at the shared grain.

Reduce fielding by gid, retro_team and retro_id before joining. Use gid for game_summaries. A missing game_pk need not mean absent credits.

Source — Retrosheet gameinfo, batting and pitching with Chadwick and pitches linkage. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `gid` | VARCHAR | Retrosheet game ID | Native Retrosheet game key, not MLB game_pk. | ID | dimension, no sum | default |
| `game_date` | DATE | Game date | Retrosheet game date, not necessarily the date of resumed play. | date | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | R regular including tiebreakers, F/D/L/W postseason rounds. | code | dimension, no sum | default |
| `game_pk` | BIGINT | MLB game ID | Nullable corroborated MLB game bridge. Use gid for all log games. | ID | dimension, no sum | no unambiguous bridge |
| `game_number` | SMALLINT | Game number | Retrosheet game number, including doubleheader distinction. | ordinal | dimension, no sum | default |
| `park_code` | VARCHAR | Park code | Retrosheet site code, not assumed home park. | code | dimension, no sum | default |
| `team` | VARCHAR | Team | Savant team code. Use NYY, LAD, AZ and ATH. Check retro_team for Retrosheet codes. | code | dimension, no sum | default |
| `opponent` | VARCHAR | Opponent | Savant opponent code. Use retro_opponent for Retrosheet codes. | code | dimension, no sum | default |
| `retro_team` | VARCHAR | Retro team | Original Retrosheet club code. | code | dimension, no sum | default |
| `retro_opponent` | VARCHAR | Retro opponent | Original Retrosheet opponent code. | code | dimension, no sum | default |
| `is_home` | BOOLEAN | Is home | Designated home side, accounting for park host batting first. Use park_code for actual venues and distinct park counts. | flag | one flag per gid and team | default |
| `runs` | SMALLINT | Runs | Team final runs repeated per participant. Reduce to gid and team. | runs | one per gid and team | default |
| `against` | SMALLINT | Against | Opponent final runs repeated per participant. | runs | one per gid and team | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant ID. player_id is nullable bridged MLBAM. | ID | dimension, no sum | default |
| `player_id` | BIGINT | Player id | Nullable MLBAM link. For player groups project player_id and retro_id separately. A combined text key loses verified directory labels. | ID | dimension, no sum | no unambiguous bridge |
| `lineup_slot` | SMALLINT | Lineup slot | Batting slot 1–9 if assigned. | ordinal | dimension, no sum | outside batting order |
| `lineup_order` | SMALLINT | Lineup order | Sequence within slot; 1 = original lineup. | ordinal | dimension, no sum | outside batting order |
| `is_pinch_hitter` | BOOLEAN | Is pinch hitter | Recorded pinch hitter. | flag | count true in scope | default |
| `is_pinch_runner` | BOOLEAN | Is pinch runner | Recorded pinch runner. | flag | count true in scope | default |
| `is_dh` | BOOLEAN | Designated hitter indicator | Recorded DH. | flag | count true in scope | default |
| `pa` | SMALLINT | Plate appearances | Batting plate appearances. | PA | sum disjoint records within role | default |
| `ab` | SMALLINT | At bats | Batting at bats. | count | sum disjoint records within role | default |
| `hits` | SMALLINT | Hits | Batting hits, not hits allowed. | count | sum disjoint records within role | default |
| `home_runs` | SMALLINT | Home runs | Batting home runs. | count | sum disjoint records within role | default |
| `rbi` | SMALLINT | Runs batted in | Batting runs batted in. | runs | sum disjoint records within role | default |
| `batting_strikeouts` | SMALLINT | Batting strikeouts | Batting strikeouts. | count | sum disjoint records within role | default |
| `pitcher_order` | SMALLINT | Pitcher order | Recorded pitching order; NULL for non-pitchers. | ordinal | dimension, no sum | non-pitcher |
| `is_starter` | BOOLEAN | Is starter | Starting pitcher. Require pitcher_order IS NOT NULL before classifying relief. | flag | count true in scope | default |
| `outs` | SMALLINT | Outs | Credited pitching outs; divide by 3 for innings, not decimal notation. | outs | sum disjoint records within role | non-pitcher |
| `strikeouts` | SMALLINT | Strikeouts | Credited pitching strikeouts. | count | sum disjoint records within role | non-pitcher |
| `earned_runs` | SMALLINT | Earned runs | Pitcher earned runs. | runs | sum disjoint records within role | non-pitcher |
| `batters_faced` | SMALLINT | Batters faced | Credited batters faced. | batters | sum disjoint records within role | non-pitcher |

## `fielding`

Retrosheet defense per gid + retro_team + retro_id + position. COUNT(DISTINCT gid) games, COUNT_IF(started) team-listed starts, SUM(fielding_outs)/3 innings. Aggregate positions BEFORE joining logs by native participant or role-filtered appearances by team + non-null game_pk + player_id.

Many to logs via gid, retro_team and retro_id. One team out can appear at nine positions. Usage does not measure range or value.

Source — Retrosheet fielding, teamstats and logs. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `gid` | VARCHAR | Retrosheet game ID | Native Retrosheet game key, not MLB game_pk. | ID | dimension, no sum | default |
| `retro_team` | VARCHAR | Retro team | Original Retrosheet club code. | code | dimension, no sum | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant ID. player_id is nullable bridged MLBAM. | ID | dimension, no sum | default |
| `team` | VARCHAR | Team | Savant team code. Use NYY, LAD, AZ and ATH. Check retro_team for Retrosheet codes. | code | dimension, no sum | default |
| `player_id` | BIGINT | Player id | Nullable MLBAM link. For player groups project player_id and retro_id separately. A combined text key loses verified directory labels. | ID | dimension, no sum | no unambiguous bridge |
| `game_pk` | BIGINT | MLB game ID | Nullable corroborated MLB game bridge. Use gid for all log games. | ID | dimension, no sum | no unambiguous bridge |
| `game_date` | DATE | Game date | Retrosheet game date, not necessarily the date of resumed play. | date | dimension, no sum | default |
| `game_type` | VARCHAR | Game type | R regular including tiebreakers, F/D/L/W postseason rounds. | code | dimension, no sum | default |
| `position` | VARCHAR | Position | Defensive assignment, one row per position played. No DH. Use logs for batting. | code | dimension, no sum | default |
| `position_number` | SMALLINT | Position number | Standard 1 to 9: P, C, 1B, 2B, 3B, SS, LF, CF, RF. | ordinal | dimension, no sum | default |
| `position_order` | SMALLINT | Position order | Retrosheet d_seq for this player. Neither a start flag nor a timeline of stints. | ordinal | dimension, no sum | default |
| `started` | BOOLEAN | Started | Starting assignment in teamstats start_f1–9. Count with COUNT_IF(started). | flag | count true in scope | default |
| `reported_start` | BOOLEAN | Reported start | Individual d_gs credit. Can conflict with team starters. Use started for the lineup. | flag | count true in scope | default |
| `fielding_outs` | SMALLINT | Fielding outs | Outs on defense at this position. Divide by 3 for innings. Zero can be a real appearance. | outs | sum disjoint records within role | default |
| `putouts` | SMALLINT | Putouts | Individual putouts credited at position. | count | sum disjoint records within role | default |
| `assists` | SMALLINT | Assists | Individual fielding assists. | count | sum disjoint records within role | default |
| `errors` | SMALLINT | Errors | Charged errors. No adjustment for range or difficulty. | count | sum disjoint records within role | default |
| `double_plays` | SMALLINT | Double plays | Player participations, not distinct team double plays. | count | sum disjoint records within role | default |
| `triple_plays` | SMALLINT | Triple plays | Player participations, not distinct team triple plays. | count | sum disjoint records within role | default |
| `passed_balls` | SMALLINT | Passed balls | Passed balls allowed. Catcher only. NULL elsewhere. | count | sum disjoint records within role | non-catcher or missing credit |
| `wild_pitches` | SMALLINT | Wild pitches | Wild pitches while catching, not errors charged to the catcher. Catcher only. NULL elsewhere. | count | sum disjoint records within role | non-catcher or missing credit |
| `stolen_bases_allowed` | SMALLINT | Stolen bases allowed | Stolen bases allowed. Catcher only. NULL elsewhere. | count | sum disjoint records within role | non-catcher or missing credit |
| `caught_stealing` | SMALLINT | Caught stealing | Caught stealing recorded with this catcher. Catcher only. NULL elsewhere. | count | sum disjoint records within role | non-catcher or missing credit |

## `player_batting_seasons`

Recorded batting credits and rates including zero-PA participants per season,game_type,team,retro_id.

Match player tables on season, game_type, team, retro_id. Collapse positions first. For player totals pool components across teams, recompute rates and count distinct gid in logs for unique games (a player can play on both sides). Retrosheet batting credits can differ from observed PA endings.

Source — Retrosheet batting and logs. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `team` | VARCHAR | Team | Normalized Savant-compatible club code in logs. | code | Dimension. Group or match, never sum. | default |
| `retro_team` | VARCHAR | Retro team | Native Retrosheet club in this game or season. | code | Dimension. Group or match, never sum. | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant from logs. | ID | Dimension. Group or match, never sum. | default |
| `player_id` | BIGINT | Player id | MLBAM crosswalk from logs. NULL if ambiguous or missing. | ID | Dimension. Group or match, never sum. | default |
| `games` | BIGINT | Games | G, participant lines in logs including pitchers outside the batting order. | team-games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `lineup_games` | BIGINT | Lineup games | Games assigned a batting slot (logs.lineup_slot), even without a PA. | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pa` | BIGINT | Plate appearances | PA, plate appearances from batting.b_pa. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `ab` | BIGINT | At bats | AB, charged at-bats from batting.b_ab. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `hits` | BIGINT | Hits | H, hits from batting.b_h. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `doubles` | BIGINT | Doubles | 2B, doubles from batting.b_d. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `triples` | BIGINT | Triples | 3B, triples from batting.b_t. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `home_runs` | BIGINT | Home runs | HR, home runs from batting.b_hr. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `runs` | BIGINT | Runs | R, runs scored from batting.b_r. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `rbi` | BIGINT | Runs batted in | RBI, runs batted in from batting.b_rbi. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `walks` | BIGINT | Walks | BB, walks including intentional walks from batting.b_w. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `intentional_walks` | BIGINT | Intentional walks | IBB, intentional walks included in BB from batting.b_iw. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `hbp` | BIGINT | Hit by pitch | HBP, hit by pitch from batting.b_hbp. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `strikeouts` | BIGINT | Strikeouts | SO, batting strikeouts from batting.b_k. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `sf` | BIGINT | Sacrifice flies | SF, sacrifice flies from batting.b_sf. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `sh` | BIGINT | Sacrifice hits | SH, sacrifice hits from batting.b_sh. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `steals` | BIGINT | Steals | SB, stolen bases from batting.b_sb. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `caught_stealing` | BIGINT | Caught stealing | CS, caught stealing from batting.b_cs. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `singles` | BIGINT | Singles | 1B, singles = hits - doubles - triples - home_runs. | hits | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `total_bases` | BIGINT | Total bases | TB, total bases = hits + doubles + 2 * triples + 3 * home_runs. | bases | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `avg` | DOUBLE | Batting average | AVG, batting average = hits / nullif(ab, 0). | hits per AB | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `obp` | DOUBLE | On-base percentage | OBP, on-base percentage = (hits + walks + hbp) / nullif(ab + walks + hbp + sf, 0). | fraction | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `slg` | DOUBLE | Slugging percentage | SLG, slugging percentage = total_bases / nullif(ab, 0). | bases per AB | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `ops` | DOUBLE | On-base plus slugging | OPS, on-base plus slugging = obp + slg. | index | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |

## `player_pitching_seasons`

Outing credits, decisions and rates per season,game_type,team,retro_id.

Match player tables on season, game_type, team, retro_id. Collapse positions first. For player totals pool components across teams, recompute rates and count distinct gid in logs for unique games (a player can play on both sides). Individual earned runs can differ in sum from team earned runs.

Source — Retrosheet pitching and logs. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `team` | VARCHAR | Team | Normalized Savant-compatible club code in logs. | code | Dimension. Group or match, never sum. | default |
| `retro_team` | VARCHAR | Retro team | Native Retrosheet club in this game or season. | code | Dimension. Group or match, never sum. | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant from logs. | ID | Dimension. Group or match, never sum. | default |
| `player_id` | BIGINT | Player id | MLBAM crosswalk from logs. NULL if ambiguous or missing. | ID | Dimension. Group or match, never sum. | default |
| `games` | BIGINT | Games | G, credited pitching lines, including zero-out appearances. | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `starts` | BIGINT | Starts | GS, pitching starts (logs.pitcher_order = 1). | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `relief` | BIGINT | Relief | Relief appearances (logs.pitcher_order > 1). | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `wins` | BIGINT | Wins | W, pitching.wp credits. | wins | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `losses` | BIGINT | Losses | L, pitching.lp credits. | losses | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `saves` | BIGINT | Saves | SV, pitching.save credits. | saves | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `outs` | BIGINT | Outs | Credited pitching outs from pitching.p_ipouts. | outs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `batters_faced` | BIGINT | Batters faced | BF, batters faced from pitching.p_bfp. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `hits_allowed` | BIGINT | Hits allowed | Hits allowed from pitching.p_h. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `home_runs_allowed` | BIGINT | Home runs allowed | Home runs allowed from pitching.p_hr. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `walks_allowed` | BIGINT | Walks allowed | Walks allowed including intentional walks from pitching.p_w. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `strikeouts` | BIGINT | Strikeouts | SO, pitching strikeouts from pitching.p_k. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `runs_allowed` | BIGINT | Runs allowed | Runs allowed from pitching.p_r. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `earned_runs` | BIGINT | Earned runs | ER, earned runs charged from pitching.p_er. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `innings` | DOUBLE | Innings | IP, mathematical innings pitched (not .1/.2 notation) = outs / 3. | innings | Recompute from pooled operands. NULL for zero denominator or missing input. | default |
| `era` | DOUBLE | Earned run average | ERA, earned run average = 27 * earned_runs / nullif(outs, 0). | ER per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `whip` | DOUBLE | Walks and hits per inning pitched | WHIP, walks and hits per inning pitched = 3 * (walks_allowed + hits_allowed) / nullif(outs, 0). | runners per inning | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `k_per_9` | DOUBLE | Strikeouts per nine innings | K/9, strikeouts per nine innings = 27 * strikeouts / nullif(outs, 0). | K per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `bb_per_9` | DOUBLE | Walks per nine innings | BB/9, walks per nine innings = 27 * walks_allowed / nullif(outs, 0). | BB per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `hr_per_9` | DOUBLE | Home runs per nine innings | HR/9, home runs allowed per nine innings = 27 * home_runs_allowed / nullif(outs, 0). | HR per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |

## `club_seasons`

Team results, batting, pitching and fielding from teamstats per season,game_type,team.

Join on season, game_type, team after grouping players. Never add team totals repeated by a join.

Source — Retrosheet teamstats and game results. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `team` | VARCHAR | Team | Normalized Savant-compatible club code in logs. | code | Dimension. Group or match, never sum. | default |
| `retro_team` | VARCHAR | Retro team | Native Retrosheet club in this game or season. | code | Dimension. Group or match, never sum. | default |
| `games` | BIGINT | Games | G, unique teamstats sides. Two sides per game. | team-games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pa` | BIGINT | Plate appearances | PA, plate appearances from teamstats.b_pa. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `ab` | BIGINT | At bats | AB, charged at-bats from teamstats.b_ab. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `hits` | BIGINT | Hits | H, hits from teamstats.b_h. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `doubles` | BIGINT | Doubles | 2B, doubles from teamstats.b_d. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `triples` | BIGINT | Triples | 3B, triples from teamstats.b_t. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `home_runs` | BIGINT | Home runs | HR, home runs from teamstats.b_hr. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `runs` | BIGINT | Runs | R, runs scored from teamstats.b_r. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `rbi` | BIGINT | Runs batted in | RBI, runs batted in from teamstats.b_rbi. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `walks` | BIGINT | Walks | BB, walks including intentional walks from teamstats.b_w. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `intentional_walks` | BIGINT | Intentional walks | IBB, intentional walks included in BB from teamstats.b_iw. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `hbp` | BIGINT | Hit by pitch | HBP, hit by pitch from teamstats.b_hbp. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `strikeouts` | BIGINT | Strikeouts | SO, batting strikeouts from teamstats.b_k. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `sf` | BIGINT | Sacrifice flies | SF, sacrifice flies from teamstats.b_sf. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `sh` | BIGINT | Sacrifice hits | SH, sacrifice hits from teamstats.b_sh. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `steals` | BIGINT | Steals | SB, stolen bases from teamstats.b_sb. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `caught_stealing` | BIGINT | Caught stealing | CS, caught stealing from teamstats.b_cs. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `outs` | BIGINT | Outs | Credited pitching outs from teamstats.p_ipouts. | outs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `batters_faced` | BIGINT | Batters faced | BF, batters faced from teamstats.p_bfp. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `hits_allowed` | BIGINT | Hits allowed | Hits allowed from teamstats.p_h. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `home_runs_allowed` | BIGINT | Home runs allowed | Home runs allowed from teamstats.p_hr. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `walks_allowed` | BIGINT | Walks allowed | Walks allowed including intentional walks from teamstats.p_w. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pitching_strikeouts` | BIGINT | Pitching strikeouts | SO, pitching strikeouts from teamstats.p_k. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `runs_allowed` | BIGINT | Runs allowed | Runs allowed from teamstats.p_r. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `earned_runs` | BIGINT | Earned runs | ER, earned runs charged from teamstats.p_er. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `putouts` | BIGINT | Putouts | PO, putouts from teamstats.d_po. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `assists` | BIGINT | Assists | A, assists from teamstats.d_a. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `errors` | BIGINT | Errors | E, fielding errors from teamstats.d_e. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `double_plays` | BIGINT | Double plays | DP, double plays from teamstats.d_dp. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `triple_plays` | BIGINT | Triple plays | TP, triple plays from teamstats.d_tp. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `wins` | BIGINT | Wins | Team wins from teamstats.win. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `losses` | BIGINT | Losses | Team losses from teamstats.loss. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `ties` | BIGINT | Ties | Team ties from teamstats.tie. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `singles` | BIGINT | Singles | 1B, singles = hits - doubles - triples - home_runs. | hits | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `total_bases` | BIGINT | Total bases | TB, total bases = hits + doubles + 2 * triples + 3 * home_runs. | bases | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `avg` | DOUBLE | Batting average | AVG, batting average = hits / nullif(ab, 0). | hits per AB | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `obp` | DOUBLE | On-base percentage | OBP, on-base percentage = (hits + walks + hbp) / nullif(ab + walks + hbp + sf, 0). | fraction | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `slg` | DOUBLE | Slugging percentage | SLG, slugging percentage = total_bases / nullif(ab, 0). | bases per AB | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `ops` | DOUBLE | On-base plus slugging | OPS, on-base plus slugging = obp + slg. | index | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `innings` | DOUBLE | Innings | IP, mathematical innings pitched (not .1/.2 notation) = outs / 3. | innings | Recompute from pooled operands. NULL for zero denominator or missing input. | default |
| `era` | DOUBLE | Earned run average | ERA, earned run average = 27 * earned_runs / nullif(outs, 0). | ER per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `whip` | DOUBLE | Walks and hits per inning pitched | WHIP, walks and hits per inning pitched = 3 * (walks_allowed + hits_allowed) / nullif(outs, 0). | runners per inning | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `k_per_9` | DOUBLE | Strikeouts per nine innings | K/9, strikeouts per nine innings = 27 * pitching_strikeouts / nullif(outs, 0). | K per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `bb_per_9` | DOUBLE | Walks per nine innings | BB/9, walks per nine innings = 27 * walks_allowed / nullif(outs, 0). | BB per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `hr_per_9` | DOUBLE | Home runs per nine innings | HR/9, home runs allowed per nine innings = 27 * home_runs_allowed / nullif(outs, 0). | HR per 9 innings | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |

## `player_fielding_seasons`

Position workloads, starts, shares and traditional credits per season,game_type,team,retro_id,position.

Match player tables on season, game_type, team, retro_id. Collapse positions first. For player totals pool components across teams, recompute rates and count distinct gid in logs for unique games (a player can play on both sides). Exposure and scoring credits do not measure defensive quality.

Source — Retrosheet fielding and teamstats via fielding. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `team` | VARCHAR | Team | Normalized Savant-compatible club code in logs. | code | Dimension. Group or match, never sum. | default |
| `retro_team` | VARCHAR | Retro team | Native Retrosheet club in this game or season. | code | Dimension. Group or match, never sum. | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant from logs. | ID | Dimension. Group or match, never sum. | default |
| `player_id` | BIGINT | Player id | MLBAM crosswalk from logs. NULL if ambiguous or missing. | ID | Dimension. Group or match, never sum. | default |
| `position` | VARCHAR | Position | Recorded defensive position, P through RF. DH excluded. | code | Dimension. Group or match, never sum. | default |
| `games` | BIGINT | Games | Fielding appearances at position including zero outs. Use profiles across positions. | position-games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `starts` | BIGINT | Starts | Team-listed starts at position (fielding.started). | starts | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `reported_starts` | BIGINT | Reported starts | Separate d_gs starts from fielding.reported_start, possibly conflicting. | starts | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `fielding_outs` | BIGINT | Fielding outs | Credited outs at position from fielding.fielding_outs. | outs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `innings` | DOUBLE | Innings | Mathematical defensive innings = fielding_outs / 3. | innings | Recompute from pooled operands. NULL for zero denominator or missing input. | default |
| `outs_share` | DOUBLE | Outs share | Position outs / player fielding outs on this team in this season and competition. | fraction | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `starts_share` | DOUBLE | Starts share | Position starts / player defensive starts on this team in this season and competition. | fraction | Recompute from pooled operands. NULL for zero denominator or missing input. | zero denominator or missing component |
| `putouts` | BIGINT | Putouts | PO, putouts from fielding.d_po. Individual credits, DP/TP count player participations. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `assists` | BIGINT | Assists | A, assists from fielding.d_a. Individual credits, DP/TP count player participations. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `errors` | BIGINT | Errors | E, fielding errors from fielding.d_e. Individual credits, DP/TP count player participations. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `double_plays` | BIGINT | Double plays | DP, double plays from fielding.d_dp. Individual credits, DP/TP count player participations. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `triple_plays` | BIGINT | Triple plays | TP, triple plays from fielding.d_tp. Individual credits, DP/TP count player participations. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `passed_balls` | BIGINT | Passed balls | Passed balls from fielding.d_pb. Catchers only, NULL elsewhere. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `wild_pitches` | BIGINT | Wild pitches | Wild pitches while catching from fielding.d_wp. Catchers only, NULL elsewhere. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `stolen_bases_allowed` | BIGINT | Stolen bases allowed | Stolen bases allowed from fielding.d_sb. Catchers only, NULL elsewhere. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `caught_stealing` | BIGINT | Caught stealing | Caught stealings on defense from fielding.d_cs. Catchers only, NULL elsewhere. | events | Sum disjoint rows. Missing source counts propagate to NULL. | default |

## `player_season_profiles`

Participation, roles, DH and ranked positions per season,game_type,team,retro_id.

Match player tables on season, game_type, team, retro_id. Collapse positions first. For player totals pool components across teams, recompute rates and count distinct gid in logs for unique games (a player can play on both sides). Participation establishes neither roster status nor eligibility.

Source — Retrosheet logs, fielding and original assignments. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `team` | VARCHAR | Team | Normalized Savant-compatible club code in logs. | code | Dimension. Group or match, never sum. | default |
| `retro_team` | VARCHAR | Retro team | Native Retrosheet club in this game or season. | code | Dimension. Group or match, never sum. | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant from logs. | ID | Dimension. Group or match, never sum. | default |
| `player_id` | BIGINT | Player id | MLBAM crosswalk from logs. NULL if ambiguous or missing. | ID | Dimension. Group or match, never sum. | default |
| `games` | BIGINT | Games | G, participant lines in logs including pitchers outside the batting order. | team-games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `lineup_games` | BIGINT | Lineup games | Games assigned a batting slot (logs.lineup_slot), even without a PA. | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `lineup_starts` | BIGINT | Lineup starts | Original batting slots (logs.lineup_order = 1). | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pa` | BIGINT | Plate appearances | Plate appearances from logs.pa. | PA | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pitching_games` | BIGINT | Pitching games | Outings (logs.pitcher_order present). | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pitching_starts` | BIGINT | Pitching starts | Starts on mound (logs.is_starter). | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `pitching_outs` | BIGINT | Pitching outs | Total logs.outs over pitching games. Zero for no outings. | outs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `fielding_games` | BIGINT | Fielding games | Distinct fielding.gid across positions. | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `fielding_starts` | BIGINT | Fielding starts | Games with a team-listed defensive start (fielding.started). | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `fielding_outs` | BIGINT | Fielding outs | Total fielding.fielding_outs across positions. Zero for no defense. | outs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `primary_position` | VARCHAR | Primary position | First defensive position by usage, NULL without defense. Descending fielding_outs, then starts, games and finally ascending position number (1–9). | code | Dimension. Group or match, never sum. | default |
| `secondary_positions` | VARCHAR | Secondary positions | All other positions by usage, comma separated. NULL if none. Descending fielding_outs, then starts, games and finally ascending position number (1–9). | code | Dimension. Group or match, never sum. | default |
| `dh_games` | BIGINT | Designated hitter appearances | Recorded DH games (logs.is_dh), including substitutions. | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `dh_starts` | BIGINT | Designated hitter starts | Team-listed DH starts (teamstats.start_f10). Excludes unresolved DH flags. | games | Sum disjoint rows. Missing source counts propagate to NULL. | default |

## `game_summaries`

Recorded results, site and starters even without game_pk per gid.

Join logs by gid after reducing to games. Join games by mapped game_pk only. No inferred finality.

Source — Retrosheet gameinfo and linked participants. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `gid` | VARCHAR | Retrosheet game ID | Retrosheet game identifier. | ID | Dimension. Group or match, never sum. | default |
| `game_date` | DATE | Game date | Retrosheet game date, possibly before resumed play. | date | Dimension. Group or match, never sum. | default |
| `game_pk` | BIGINT | MLB game ID | Verified MLB game link from logs. NULL if unmatched. | ID | Dimension. Group or match, never sum. | default |
| `game_number` | BIGINT | Game number | Retrosheet game number, 0 if unnumbered. | ordinal | Dimension. Group or match, never sum. | default |
| `park_code` | VARCHAR | Park code | Recorded site in logs, independent of designated home. | code | Dimension. Group or match, never sum. | default |
| `home_team` | VARCHAR | Home team | Designated home club per logs, normalized code. | code | Dimension. Group or match, never sum. | default |
| `home_runs` | BIGINT | Home club runs | Recorded home score from logs.runs once per game. | runs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `home_starter_retro_id` | VARCHAR | Home starter retro id | Native home starting pitcher ID from logs.is_starter. | ID | Dimension. Group or match, never sum. | default |
| `home_starter_id` | BIGINT | Home starter id | MLBAM home starter from logs.player_id. NULL if unlinked. | ID | Dimension. Group or match, never sum. | default |
| `away_team` | VARCHAR | Away team | Designated away club per logs, normalized code. | code | Dimension. Group or match, never sum. | default |
| `away_runs` | BIGINT | Away runs | Recorded away score from logs.runs once per game. | runs | Sum disjoint rows. Missing source counts propagate to NULL. | default |
| `away_starter_retro_id` | VARCHAR | Away starter retro id | Native away starting pitcher ID from logs.is_starter. | ID | Dimension. Group or match, never sum. | default |
| `away_starter_id` | BIGINT | Away starter id | MLBAM away starter from logs.player_id. NULL if unlinked. | ID | Dimension. Group or match, never sum. | default |
| `used_dh` | BOOLEAN | Used dh | Game-level gameinfo.usedh, NULL if unknown. Does not prove either team used a DH. | flag | Count true rows within the stated grain. | default |
| `suspend_date` | DATE | Suspend date | Date in gameinfo.suspend. NULL if not recorded. No inferred status. | date | Dimension. Group or match, never sum. | default |
| `box_available` | BOOLEAN | Box available | Gameinfo.box indicates a recorded box score. NULL if unknown. | flag | Count true rows within the stated grain. | default |
| `pbp_available` | BOOLEAN | Play-by-play availability | Gameinfo.pbp indicates play-by-play availability at source. NULL if unknown. | flag | Count true rows within the stated grain. | default |

## `game_starting_lineups`

Original batting slots and team-listed starting roles, including pitchers outside order per gid,retro_team,retro_id.

Join logs by gid, retro_team, retro_id. Match game_summaries by gid. Filter lineup_slot IS NOT NULL for original batters. A starting defender can be a batting substitute.

Source — Retrosheet teamstats, logs and fielding. 2015-04-05 through 2026-10-28, competitions D, F, L, R, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year of Retrosheet game date. | year | Dimension. Group or match, never sum. | default |
| `game_type` | VARCHAR | Game type | Competition from logs. R regular including tiebreakers, F/D/L/W postseason rounds. | code | Dimension. Group or match, never sum. | default |
| `gid` | VARCHAR | Retrosheet game ID | Retrosheet game identifier. | ID | Dimension. Group or match, never sum. | default |
| `game_date` | DATE | Game date | Retrosheet game date, possibly before resumed play. | date | Dimension. Group or match, never sum. | default |
| `game_pk` | BIGINT | MLB game ID | Verified MLB game link from logs. NULL if unmatched. | ID | Dimension. Group or match, never sum. | default |
| `team` | VARCHAR | Team | Normalized Savant-compatible club code in logs. | code | Dimension. Group or match, never sum. | default |
| `retro_team` | VARCHAR | Retro team | Native Retrosheet club in this game or season. | code | Dimension. Group or match, never sum. | default |
| `retro_id` | VARCHAR | Retro id | Native Retrosheet participant from logs. | ID | Dimension. Group or match, never sum. | default |
| `player_id` | BIGINT | Player id | MLBAM crosswalk from logs. NULL if ambiguous or missing. | ID | Dimension. Group or match, never sum. | default |
| `lineup_slot` | BIGINT | Lineup slot | Original slot from teamstats.start_l1–9 checked against logs. NULL for non-original batters. | slot | Dimension. Group or match, never sum. | default |
| `lineup_order` | BIGINT | Lineup order | Logs sequence in batting slot. 1 original, >1 substitute, NULL outside order. | ordinal | Dimension. Group or match, never sum. | default |
| `position` | VARCHAR | Position | Team starting assignment from fielding.started (start_f1–9). NULL if none listed. | code | Dimension. Group or match, never sum. | default |
| `is_dh` | BOOLEAN | Designated hitter indicator | Team-listed DH (start_f10). NULL for an original with a DH flag but no team DH listed. | flag | Count true rows within the stated grain. | default |
| `reported_dh` | BOOLEAN | Reported dh | DH participation from logs.is_dh, independent of starting role. | flag | Count true rows within the stated grain. | default |
| `is_pitcher` | BOOLEAN | Is pitcher | Starting pitcher per logs.is_starter. Can also bat or be DH. | flag | Count true rows within the stated grain. | default |

## `player_identities`

Observed identities by season + identity_key across competitions. Names, bats/throws and edition spans. No official career dates.

From logs and Statcast player_seasons, Chadwick bridge/directory and Retrosheet allplayers. Join on season plus non-null player_id or retro_id. Never join by name. Spans use the entire edition including later years.

Source — player_seasons, logs, Chadwick and Retrosheet allplayers. 2015-04-05 through 2026-10-28, competitions D, F, L, R, S, W. Parent coverage only, no completeness claim.

| Field | SQL type | Name | Meaning and calculation | Unit | Aggregation | NULL |
|---|---|---|---|---|---|---|
| `season` | BIGINT | Season | Year observed in logs or player_seasons, all competitions including spring. | year | group | default |
| `identity_key` | VARCHAR | Identity key | m:MLBAM ID if available, else r:Retrosheet ID. Unresolved identities remain separate. | key | distinct within edition | default |
| `player_id` | BIGINT | Player id | MLBAM ID from observed role or unique Chadwick pair. Null for missing or ambiguous links. | ID | join by ID | default |
| `retro_id` | VARCHAR | Retro id | Retrosheet participant or unique register counterpart. Null without unique mapping for MLBAM. | ID | join by ID | default |
| `display_name` | VARCHAR | Display name | Reviewed directory label from a unique Chadwick entry. Null without an unambiguous label. Names may be shared. | name | label only | default |
| `alternate_names` | VARCHAR | Alternate names | Distinct other Retrosheet allplayers first + last spellings this season, pipe separated. Null if none. | names | label only | default |
| `bats` | VARCHAR | Bats | Annual allplayers batting side R right, L left, B both. Null if missing or conflicting. Not stance on a pitch. | code | group | default |
| `throws` | VARCHAR | Throws | Annual allplayers throwing hand R right, L left, B both. Null if missing or conflicting. | code | group | default |
| `first_observed_season` | BIGINT | First observed season | Minimum observed year in edition for this identity across roles and competitions. | year | minimum | default |
| `last_observed_season` | BIGINT | Last observed season | Maximum observed year in edition for this identity across roles and competitions. | year | maximum | default |
