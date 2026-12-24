# What is in the pitch sources?

Read-only local profile, 2026-12-23. This is an observation about **one installation**, not a shipped dataset, service promise or source of answers at runtime. The product discovers the configured logical columns; it does not silently substitute these dates, rates or codes for a query. No Statcast data, connection configuration, player directory or private index is included.

## Two different editions

The tables below describe **retained legacy sources**, not the active `edition-20261223-r2` on the reference installation. The [data foundation](../engineering/DATA_FOUNDATION_UPGRADE.md) replaces both routes for local serving and preserves the full recovered daily observations: 119 source fields, 117 reviewed logical fields including seven derived columns, 8,502,933 decisions and 29,098 games. It adds PA keys, player-game roles, game and team/player season views, plus optional linked Daily Logs. Don't apply the legacy projection's missing-field assumptions or denominators to it. For availability by year and observed tracking eras see the [independent audit](../engineering/FOUNDATION_AUDIT.md); for exact logical field lists and grain see [the catalog](../../ballagent/foundation_catalog.py). Both pitch editions end September 14 in 2026. Later game records do not fill in pitch data.

## How the legacy observations were checked

* Read the Arrow schemas and scanned all nine authorized Parquet partitions in an in-memory DuckDB session. Compared filename years to `game_date` (no mismatches). Used `ballagent.pg.reader` with its verified, read-only role and SELECTs against `ONLY public.statcast_pitches` and `ONLY public.player_dictionary`. Checked the live catalog, not just `pg_catalog.json`. No loader, update, export, migration or change to either source. The two datasets cover disjoint years here.
* Grouped by calendar year and competition for row, game, role and date counts. Counted missing values in **every** column by year; cross-tabulated `events`, `description`, location, pitch labels, tracking and outcome coverage. Checked same-game duplicates of proposed grouping keys, first innings seen, names, role IDs and dictionary matches. A separate full-row equality check in **2023 and 2024 only** found no duplicate 26-field tuples. There is no natural pitch key to prove completeness or uniqueness.
* Inspected the local preparation code, not just CSV field documentation. Both paths select a limited projection and discard rows missing `plate_x` or `plate_z`; the historical competition backfill maps schedule `gamePk` to `game_type`. The archiver requests a date window, skips existing partitions and doesn't certify every day. The PG loader replaces a requested date interval, not necessarily a season. A column added later need not be backfilled in every installation. The directory has a separate synchronization path. These details are consistent with the retained data, not proof of the exact upstream version or of the mechanism behind any individual gap.

### Regular-season inventory

`R` only. Dates are inclusive extrema, not proof of continuous coverage. Games are distinct `game_pk`. `In play` counts `description='hit_into_play'` including homers; `EV`, `angle` and `xBA` count their **own** non-null measurements on that population. `No spin` counts missing `release_spin_rate` over **all regular-season pitches**. Numbers were not reconciled to official totals.

| Source | Year | First – last | Games | Pitch rows | No spin | In play | EV | Angle | xBA |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| Parquet | 2015 | 04-05 – 10-04 | 2,429 | 701,682 | 49,725 | 130,363 | 125,903 | 125,906 | 124,506 |
| Parquet | 2016 | 04-03 – 10-02 | 2,428 | 715,721 | 56,758 | 128,822 | 125,285 | 125,291 | 123,881 |
| Parquet | 2017 | 04-02 – 10-01 | 2,428 | 718,557 | 14,279 | 127,044 | 125,480 | 125,481 | 124,167 |
| Parquet | 2018 | 03-29 – 10-01 | 2,426 | 718,266 | 10,964 | 125,822 | 124,492 | 124,419 | 123,004 |
| Parquet | 2019 | 03-28 – 09-29 | 2,416 | 727,783 | 12,620 | 124,949 | 123,873 | 123,873 | 122,538 |
| Parquet | 2020 | 07-23 – 09-27 | 898 | 263,560 | 1,259 | 43,975 | 43,671 | 43,671 | 43,140 |
| Parquet | 2021 | 04-01 – 10-03 | 2,427 | 709,276 | 2,428 | 121,619 | 121,326 | 121,323 | 119,419 |
| Parquet | 2022 | 04-07 – 10-05 | 2,429 | 708,156 | 1,898 | 124,215 | 123,733 | 123,845 | 122,107 |
| Parquet | 2023 | 03-30 – 10-01 | 2,430 | 717,673 | 4,041 | 124,197 | 123,888 | 123,977 | 122,220 |
| PostgreSQL | 2024 | 03-20 – 09-30 | 2,429 | 709,226 | 3,382 | 124,162 | 123,831 | 123,894 | 122,120 |
| PostgreSQL | 2025 | 03-18 – 09-28 | 2,430 | 709,909 | 1,759 | 124,866 | 124,452 | 124,532 | 122,582 |
| PostgreSQL | 2026 | 03-25 – 09-14 | 2,255 | 663,035 | 1,134 | 115,719 | 115,249 | 115,309 | 113,413 |

Across **all competitions**, 6,168,817 Parquet rows in 20,956 games (2015-04-05 through 2023-11-01) and 2,196,186 PG rows in 7,502 games (2024-03-15 through 2026-09-14). Each game key mapped to a single date and competition within its source. Both contain `R`, postseason `F/D/L/W` and some `S`. Spring coverage is uneven even within a partition (one `S` game in 2016; none in 2020). **Only R and S in 2026**; a partial September endpoint is not a full season or a zero postseason. Distinct dates and games, not a year label, are the right first check. 2020 is short. A career panel can have left and right truncation, gaps and different roles.

An operator can repeat the following aggregate in each read-only engine using its trusted projection as `pitches`. This is an audit example, not a runtime operation or required analysis. For conditional coverage of a nullable measure, use `COUNT(measure) FILTER (WHERE ...)`, not `COUNT(*)`.

```sql
SELECT EXTRACT(YEAR FROM game_date) AS season, game_type,
       MIN(game_date), MAX(game_date), COUNT(DISTINCT game_pk), COUNT(*),
       COUNT(*) - COUNT(release_spin_rate) AS missing_spin,
       COUNT(*) FILTER (WHERE description='hit_into_play') AS in_play,
       COUNT(launch_speed) FILTER (WHERE description='hit_into_play') AS ev,
       COUNT(launch_angle) FILTER (WHERE description='hit_into_play') AS angle_n,
       COUNT(estimated_ba_using_speedangle) FILTER (WHERE description='hit_into_play') AS xba_n
FROM pitches GROUP BY 1,2 ORDER BY 1,2
```

## Field and relationship checks

Both sources expose the same **26 logical pitch fields** in this profile. PG `pitcher_id` and `batter_id` map to logical `pitcher` and `batter`. PG uses a date and several floating measurements where these Parquet files use timestamp or integer types. Do not rely on integer division or unverified cross-partition types. There were no nulls in keys, date, competition, pitcher name, `description`, hands, counts, inning, zone, coordinates or zone bounds. That is a property of these *surviving* rows.

- **Identity.** `player_name` labels the pitcher. Each observed pitcher ID had one spelling per source in this scan; not the inverse. PG `players(player_id,player_name)` had 3,726 IDs but 3,712 distinct labels. All pitch IDs in PG matched a directory ID; only 989/2,563 distinct archive pitchers and 1,401/3,289 archive batters did. An inner join to recent names would silently discard historical players. Resolve names separately and compare MLBAM IDs, retaining the role. `p_throws` and `stand` each had L/R; the latter is the batting side on that pitch.
- **Pitch and count.** `balls` 0–3 and `strikes` 0–2 are pre-pitch; `inning` starts at one (regular-season maximum 19 in this span). `pitch_type` shared codes were CH, CS, CU, EP, FA, FC, FF, FO, FS, KC, KN, PO, SC, SI, SL, ST, SV and UN. Also AB and IN in early Parquet, **not** FT in either scan. Parquet had 1,592 NULL pitch types (through 2019); PG had none but 27 UN. Check family definitions; old labels can have been reclassified. `release_speed` (mph) had 43 missing in Parquet and six in PG. Spin (rpm) coverage varies much more. Neither measures movement. The Wiki's measurement-era notes distinguish pre-2017 speed, the 2020 tracking transition and the 2026 plate reference change. Those are documentation, not changes proved by a discontinuity in these values.
- **Location.** `plate_x`, `plate_z`, `sz_top`, `sz_bot` are in feet. Positive zone height on every regular-season row does not validate the coordinate: 2025 included an x near 35 ft and a z below −57 ft. Check tails and sensitivity; do not silently clip. Recorded `zone` values were 1–9 and 11–14, not umpire decisions. Use like frames and the right denominator for [location charts](../visual/SPATIAL.md). No release trajectory, intended target, spin axis or horizontal/vertical break here.
- **Contact.** `launch_speed` (ball exit mph) was present on **712,630** non-`hit_into_play` rows in Parquet and **346,682** in PG, almost entirely ordinary fouls. `launch_angle` is vertical degrees, not spray direction. `hit_distance_sc` (projected feet) was present on only 113,247 of 130,363 regular-season in-play rows in 2015 versus 124,487/124,866 in 2025. These narrow projections lack a batted-ball type, barrel flag, bat speed or landing point. Angle bands can approximate contact shape, not provider classifications. For expected hits compare `estimated_ba_using_speedangle` on outcome-known in-play rows with those same actual outcomes: four archive estimates occurred on `swinging_strike`. `estimated_woba_using_speedangle` also occurred on balls and called strikes; maxima exceeded 2. It is a weighted value, not a probability.

### Observed vocabulary, not an exhaustive future contract

`description` records pitch behavior. In both: `ball`, `blocked_ball`, `called_strike`, `hit_by_pitch`, `swinging_strike`, `swinging_strike_blocked`, `hit_into_play`, `foul`, `foul_tip`, `missed_bunt`, `foul_bunt`, `bunt_foul_tip`, `pitchout`, `foul_pitchout`, `swinging_pitchout`. Parquet also had `intent_ball`. A swing definition should state what it does with bunt and pitchout variants. A `foul_tip` is not a swing and miss.

`events` was NULL on 4,586,753 Parquet and 1,631,879 PG rows. Both had `single`, `double`, `triple`, `home_run`, `walk`, `hit_by_pitch`, `strikeout`, `strikeout_double_play`, `field_out`, `field_error`, `fielders_choice`, `fielders_choice_out`, `force_out`, `double_play`, `grounded_into_double_play`, `triple_play`, `sac_fly`, `sac_fly_double_play`, `sac_bunt`, `catcher_interf`, `truncated_pa`. Parquet additionally had `sac_bunt_double_play`, `intent_walk` and one `game_advisory` on a 2017 regular-season in-play row. There were **2,473 / 994** truncated trips respectively. `intent_walk` occurred in 2015–16 only: absence of the code does not establish absence of intentional awards. `catcher_interf` even appeared on in-play descriptions (85 / 29). `description` and `events` are not interchangeable. For example, in **2023 R** the `hit_into_play` rows include 429 sacrifice bunts and 13 interference outcomes. Conversely, one `field_out` was not on an in-play description. Just removing homers from that pitch-description group gives 118,330 opportunities, not the 117,889 from observed AB − K − HR + SF.

### What changes with grain?

- Excluding NULL, `truncated_pa` and `game_advisory` gives **1,579,590 / 563,313** observed completed terminal records (all competitions), including interference. This is a reconstruction of outcomes, not official credit. Counting K includes `strikeout_double_play` once. AB, OBP opportunities, BF, swings, pitches and measured fair contact all differ. Count the terminal event once rather than each pitch. Splitting that count on pitch type describes **ending** pitches only.
- A `game_pk × pitcher × batter × inning` cell is not a PA. In 2023 R, 91 such cells had multiple completed outcomes and 692 had none. Two-strike fouls can repeat a count. Neither physical row order nor a player's ID supplies time. There is no `at_bat_number` or `pitch_number`. Different innings give partial order; e.g. restrict to pair-games with unambiguous separated outcomes. For actual consecutive-pitch sequences, acquire ordered data. For tactical tendencies compare offerings by pre-pitch count, not an invented sequence.
- **Game appearances**: 174,016 / 60,785 regular-season pitcher-games, of which 76 / 24 had no observed completed BF. Corresponding batter-games were 423,156 / 143,646, with 144 / 30 lacking a completed trip. Counting only events loses appearances. Both clubs share the game and inning. In 280 / 92 regular-season games the number of observed first-inning pitchers differed from two. Classify minimum inning over the **whole** outing before splitting the pitches; entry after the first is a relief proxy. A pitcher can work late without entering late. No certified starting role, pitching outs or decisions here.
- **Sides and situation**: direct opponents are observed. With reliable dated anchors, shared opponents can connect a subset of a side. Neither a season directory nor a connected component proves full team membership. No team, half-inning, score, outs, base state or park in either pitch projection. Late innings are not leverage. For official roles, scores and side assignments use compatible game records, such as permitted Daily Logs where covered, with ID, competition, date and doubleheader reconciliation. Ordered play-by-play is needed for state changes. A game's final score cannot recover runners or prior leverage.

## Independent game-log coverage

The separate, packaged Retrosheet Parquet projections have 71,883 / 72,417 / 73,580 participant rows in 2017 / 2023 / 2026. Within each competition the row counts matched distinct `(gid, team, retro_id)` tuples. Regular-season game counts: **2,430 / 2,430 / 2,429**, with 4,860 / 4,860 / 4,858 order-one pitching rows. This exposes real coverage differences: two more regular-season game IDs in the 2017 logs than in that year's pitch partition, and the 2026 logs extend through September 27 regular play and October 28 postseason while the local pitch data end September 14. Counts alone do not identify the missing games. `runs` and `against` repeat from a team's perspective; reduce to game and side before combining. Pitching order and outs are role-specific, not zeros for all other participants. These are bounded structured lookups when authorized, **not** a third logical `pitches` relation.

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

For operational guidance and reproducible method retrieval see [Shared Knowledge](SHARED_KNOWLEDGE.md). For checked research outcomes, limitations and costs see [the engineering review](../engineering/ANALYTICAL_PLAYBOOK.md).
