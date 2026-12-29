# Persistent baseball data mart

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

Identity linkage and display labels use the [Chadwick Baseball Bureau Persons Register](https://github.com/chadwickbureau/register) under [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/). See [attribution](../../ATTRIBUTION.md), [source scope](FOUNDATION_LOGS.md) and [Statcast coverage](DATA_FOUNDATION_UPGRADE.md).

The [generated dictionary](DATA_DICTIONARY.md) lists the complete logical schema, keys, joins, units, calculations and missing-value conventions. The reference selection is `edition-20261229-m1` with `knowledge-20261229-m1.sqlite3`. The retained [D2 edition](DEFENSIVE_DATA_AND_BASEBALL_KNOWLEDGE.md) remains available for rollback.

## Where the data lives

Git contains the reader, reviewed contracts, processing and verification code, documentation and synthetic tests. The existing small attributed examples remain separate. No production files or operating preferences are part of the export.

The private foundation directory holds raw content-addressed objects and receipts, Retrosheet ZIPs, the authorized register, annual Parquets, directory projection, selection and checksums, SQLite indexes and verification receipts. The product directory holds a single private serving selection and retained copies. No network operation, inference, SQL service or build runs on behalf of data maintenance at application startup.

The SQL worker binds selected annual Parquets with DuckDB. Every relation below has twelve physical files, sorted by reviewed keys. File-backed scans retain year restrictions and closed schemas. A fresh process can query the same bytes. The measurements are already stored before the worker starts.

Under the [research processing policy](DETAILED_DATA_PROCESSING_POLICY.md), the operator authorizes bounded model access to individual observations and curated statistics from permitted analytical relations. A single decision, an ordered plate appearance or a season line can each be evidence. Choose the grain for the question and inspect the method before drawing conclusions. Research SQL remains read-only and isolated Python works on selected results. Source permissions, attribution and redistribution limits still apply. Edition activation and rollback remain offline operations.

### M1 inventory

All sizes are file bytes before filesystem allocation rounding. Each row of the first table is a new materialization.

| Relation | Rows | Bytes | Grain and interpretation |
|---|---:|---:|---|
| `player_identities` | 24,350 | 634,792 | Observed identity and season, across clubs and competitions |
| `player_season_profiles` | 24,585 | 561,708 | Player, season, club and competition, including zero-PA participation |
| `player_batting_seasons` | 24,585 | 905,021 | Same participant grain with batting credits and rates |
| `player_pitching_seasons` | 13,544 | 722,052 | Same dimensions, pitchers with a credited outing |
| `player_fielding_seasons` | 34,607 | 855,744 | Same dimensions plus defensive position |
| `club_seasons` | 608 | 308,555 | Season, club and competition, one combined line |
| `game_summaries` | 28,102 | 512,485 | One native Retrosheet game |
| `game_starting_lineups` | 547,265 | 2,221,276 | One player per side per game with an original slot or listed starting role |

| Unchanged D2 relation | Rows | Bytes | Population |
|---|---:|---:|---|
| `pitches` | 8,502,933 | 955,437,170 | Statcast decisions, 117 logical columns |
| `plate_appearances` | 2,204,990 | 23,970,146 | Observed trip keys, including incomplete groups |
| `appearances` | 868,772 | 6,625,277 | Role, participant, team and MLB game |
| `games` | 29,098 | 259,866 | Observed scores and decision coverage |
| `player_seasons` | 42,683 | 482,946 | Role, player, team, competition and year |
| `team_seasons` | 1,596 | 53,664 | Role, team, competition and year |
| `logs` | 825,632 | 5,846,235 | Retrosheet game participants |
| `fielding` | 767,428 | 4,789,342 | Participant and defensive position per game |

The six Statcast relations run from 2015-04-05 through 2026-09-14, including 1,210 spring games. The two existing season tables count decisions and observed endings. They remain useful for reconciling splits, including PA completion and pitcher or batter substitution effects. Adding both roles would count a decision twice. The new credits have a different source and population.

Retrosheet covers 2015-04-05 through 2026-10-28 with 27,622 regular games and 480 postseason games. R includes regular-season tiebreakers. Keep F, D, L and W separate unless intentionally pooling rounds. All-Star games are excluded. The 214 games after the pitch cutoff retain their native IDs and null MLB links, including 174 R and 40 postseason games. There are 27,888 corroborated links. Extrema do not certify a continuous schedule. The data does not supply later Statcast measurements, live status, contract rights, current rosters or official OAA, FRV or other tracking-based defense.

The 96 new Parquets occupy **6,721,633 bytes**. M1 totals 1,006,450,831 logical bytes. All 96 D2 Parquets share their original inodes. The new edition files including metadata add 8,986,185 logical bytes (9,211,904 allocated). The private index adds 64,618,496 bytes. The original sources, earlier editions and indexes were retained.

## Statistical decisions

* **Identities.** Join the annual projection on season and either non-null MLBAM `player_id` or native `retro_id`. There are 7,411 distinct MLBAM IDs and 7,351 display strings. The identity key keeps unresolved native identities separate. Unique bidirectional register links, observed roles and annual Retrosheet spellings supply the projection. The register and broader optional lineup-label index remain private. Missing or conflicting handedness stays null. B indicates both sides. A pitch's `stand` describes that decision. First and last observations span the entire edition, so they can leak future information in an as-of study.
* **Participation.** For one season and competition join player credit tables on `season, game_type, team, retro_id`. A club line can encompass multiple stints. Profiles include original batting starts, appearances in the order, DH participation, pitching and defensive workloads. There were 1,797 player-season-competition groups on multiple clubs. Pool operands across clubs for player totals. Count distinct `gid` in logs for unique games across clubs. One player in this edition appears on both sides of a game.
* **Defense.** Collapse position rows before adding batting or pitching credits. Profiles count distinct defensive games, including zero-out appearances. There were 21,452 multi-position player-side-games. Rank positions by outs, then team-listed starts, games and ascending standard position number. Secondary positions include all other recorded assignments in that order. Keep the actual counts and shares for other criteria. Shares use the player's club-season-competition defensive outs or starts. A zero denominator yields null. DH is separate. Usage establishes no grade or eligibility. The 505,836 listed starts differ from 505,837 individual start credits. PO, A, E and catcher outcomes are source credits. DP and TP participation can involve several defenders on a single play.
* **Batting.** G counts all participant games, including nonbatting pitchers. Use `lineup_games` for games in the order. The edition has 2,125,034 PA and 1,900,413 AB. BB includes IBB. Singles equal H minus doubles, triples and HR. Total bases equal H + 2B + 2 × 3B + 3 × HR, where 2B and 3B are counts of doubles and triples. AVG = H / AB. OBP = (H + BB + HBP) / (AB + BB + HBP + SF). SLG = TB / AB. OPS = OBP + SLG. Sacrifice hits and interference do not enter that OBP denominator. Use pooled operands for each rate. Source blanks in additive credits propagate to the corresponding total. Undefined rates remain null.
* **Pitching.** There are 241,421 outings and 1,497,027 credited outs. GS uses pitching order 1. Relief uses order above 1. Decision flags record credited wins, losses and saves, with blank flags indicating no credit. IP is mathematical outs / 3. In baseball notation 17 outs is 5.2, meaning five innings and two outs. ERA = 27 × ER / outs. WHIP = 3 × (BB + H) / outs. K, BB and HR per nine use 27 times the count divided by outs. All 38 zero-out pitching groups have null ERA.
* **Clubs.** Each source team side contributes once. Team earned runs total 232,272 versus 232,671 individual earned runs. Use teamstats credits for club ERA and distinct team DP/TP. The 13,473,243 position outs are nine times pitching outs. Team PA, AB, H, R, pitching outs, BF and runs allowed reconcile to the corresponding joined components.
* **Games and starters.** Use `gid` for complete native coverage, nullable `game_pk` for corroborated joins and `park_code` for the actual site. Designated home accounts for the park host batting first. In game summaries `home_runs` means the home score. Scores come from game records, never the last observed pitch. Box and play-by-play flags and 36 suspension dates describe source information, without inferring finality, resumptions, inning scores or series state.
* **Lineups.** Original slots come from teamstats start_l1–9 checked against the first sequence for each slot. Select non-null `lineup_slot` for original batters. Use start_f1–9 via `fielding.started` for positions and start_f10 for listed DH. The union keeps starting pitchers outside the batting order. It includes 78 dual pitcher/DH starts and 145 defensive starters with a later batting sequence. Nine original batting DH flags without a listed DH retain null `is_dh` and true `reported_dh`. No modern rule is imposed by year. The linked foundation requires complete source batting and defensive lists. Inconsistent or incomplete required inputs fail staging and leave the last release intact.

For example, the following pools the inputs from disjoint team lines. Include the required years in the workbench selection.

```sql
SELECT season, game_type, player_id, retro_id, sum(ab) AS ab,
       sum(hits) / nullif(sum(ab), 0) AS batting_average,
       sum(hits + walks + hbp) / nullif(sum(ab + walks + hbp + sf), 0) AS obp
FROM player_batting_seasons
WHERE game_type = 'R'
GROUP BY season, game_type, player_id, retro_id
```

Check operand completeness before pooling new vintages. SQL SUM skips nulls. For dynamic splits, define the eligible population directly on decisions or PA keys. Join game and role facts only after reducing each input to the intended grain. Use the source denominator and applicable weights for wOBA. The mart places no restrictions on research methods beyond the existing workbench and processor permissions.

## Offline construction and updates

Use the project environment with the analytics and knowledge extras. These checks used Python 3.14.4, DuckDB 1.5.4 and PyArrow 24.0.0. Keep the data directory on trusted private storage outside the checkout, on the same filesystem as the base. Confirm the actual backing volume and free space, including temporary storage. Maintain the original authorizations and notices. The following are shell commands from the application directory.

```bash
set -eu
umask 077
export OPENBLAS_NUM_THREADS=1
D="${BASEBALL_DATA_ROOT:-$HOME/.local/share/baseball-agent/foundation}"
R=20261229-m1
E="$D/edition-$R"
K="$D/knowledge-$R.sqlite3"
BASE="$D/edition-20261228-d2"
python3 -m ballagent.mart inspect --data "$D" --base "$BASE" --release "$R"
python3 -m ballagent.mart build --data "$D" --base "$BASE" --release "$R"
python3 -m ballagent.mart verify --data "$D" --release "$R"
python3 -m ballagent.mart index --data "$D" --release "$R"
python3 -m ballagent.mart verify --data "$D" --release "$R"
```

The default inputs are `$D/raw`, `$D/retro/YYYYcsvs.zip` and `$D/register.zip`. Supply `--store`, `--archives` and `--register` consistently for a different local snapshot. The base provides the year set and reusable detailed files. For a first build from the authorized raw store with no prior edition, replace `--base "$BASE"` with `--years 2015:2026`. `build` regenerates all curated relations in a fresh destination. Repeating a completed command with identical inputs and release suffix verifies and reuses it. Never edit an installed file, including via another hard link. A changed snapshot requires a new suffix.

Acquisition is a separate operator responsibility. No crawler or scheduler was installed. Retain source revisions separately. To correct Statcast data, supply a complete replacement league date and its actual acquisition timestamp with UTC offset. For Retrosheet, supply a complete replacement annual ZIP in a new source directory with the other seasons present. To add a year, explicitly extend `--years` and supply both feeds with reviewed layouts and permissions.

```bash
# Set GAME_DAY, ACQUIRED and FULL_DAY_CSV for an authorized date replacement only.
python3 -m ballagent.foundation import-day --store "$D/raw" \
  --day "$GAME_DAY" --acquired "$ACQUIRED" --csv "$FULL_DAY_CSV"

# Set NEXT to a fresh release ID and ZIPS to the selected annual archive directory.
python3 -m ballagent.mart inspect --data "$D" --base "$E" --archives "$ZIPS" --release "$NEXT"
python3 -m ballagent.mart update --data "$D" --base "$E" --archives "$ZIPS" --release "$NEXT"
python3 -m ballagent.mart verify --data "$D" --archives "$ZIPS" --release "$NEXT"
python3 -m ballagent.mart index --data "$D" --release "$NEXT"
python3 -m ballagent.mart activate --data "$D" --archives "$ZIPS" --release "$NEXT"
```

* The latest eligible receipt per game date wins. Conflicting same-time bytes fail. Compare receipt selections, annual archive SHA-256, register digest, engine and transformation versions. The inherited raw store has no automatic tombstone for a completely empty date. For a withdrawn full date use a separately reviewed snapshot excluding that date's receipts while retaining the originals. Retain at least one populated date and a compatible linked dataset per selected year.
* Recompute changed years from complete source populations, including removals, late credits and suspended games as recorded against the game date. A pitch correction rebuilds observations and links. A changed ZIP rebuilds the annual bridge, fielding and credits. A changed register refreshes all linked seasons. Fresh edition-wide identity spans can invalidate earlier annual identity files even if local game inputs did not change. The source pins prevent accidental append or reuse after a change. A scan of the small identity projections is part of every update.
* The builder shares unchanged sealed Parquets via hard links. Correction outputs are new files in a private temporary sibling. On ordinary failure that workspace is removed. After an abrupt host failure an unpublished temporary directory can remain. Use a fresh invocation and review abandoned workspaces separately. The catalog and READY seal precede the directory rename. No startup code constructs tables. The selection stores the build timestamp. Compare annual file hashes for reproducibility, since new builds can have different timestamps and seals.
* The commands use nonblocking file locks, structured progress on stdout and nonzero failure exits. For future scheduling, run inspection on a stable local snapshot after an authorized handoff. Use a unique release suffix per snapshot, keep private logs, stop on error and serialize activation and restart after successful checks. No change in acquisition or processor access follows from scheduling transformation.

## Knowledge, checks and rollback

The [curated contract](../../ballagent/mart_schema.py) combines reviewed source fields, formulas and identity definitions. It drives the writer, exact Arrow schema checks and runtime catalog alongside the [existing contracts](../../ballagent/foundation_catalog.py). The [dictionary generator](../../ballagent/data_dictionary.py) checks every annual physical schema against the logical selection. Bump the transformation version for logic changes and the dictionary revision for semantic changes. A schema migration can rebuild from the compatible retained detailed base. Keep the matching reader revision for older contracts.

The index contains 15,620 active records, including 16 table and 465 field contracts. All 481 exact titles ranked first in the schema collection under both structured and hybrid retrieval. Planner and Analytics receive compact relation descriptions. `list_datasets` gives the scoped inventory, `inspect_schema` returns columns, definitions and coverage, and `describe_field` accepts qualified names. Planner can request qualified fields. Shared Knowledge supplies the same meanings through the existing bounded context mechanism. The restricted common policy remains Logs-only without linked IDs. A disabled source cannot grant access to its derivatives.

```bash
python3 -m ballagent knowledge --db "$K" audit
python3 -m ballagent knowledge --db "$K" inspect schema:player_batting_seasons:obp
python3 -m ballagent knowledge --db "$K" search 'player_pitching_seasons.era' --collection schema
python3 -m ballagent.data_dictionary "$E" > docs/engineering/DATA_DICTIONARY.md
# For a separate rebuild, use a new absolute path and pass --index on verify and activate too.
python3 -m ballagent.mart index --data "$D" --release "$R" --index "$D/knowledge-$R-rebuilt.sqlite3"
```

Activation repeats the independent checks against local sources, audits SQLite, compares dictionary metadata and active revisions, and verifies edition and pitch fingerprints. A mismatched pair fails before selection. The private selection inherits the existing operator's source switches. On a fresh installation first configure the [local source selection](DATA_FOUNDATION_UPGRADE.md) under the operator's authorizations. Clear conflicting shell overrides. The switch retains previous configurations by digest and atomically replaces the single owner-only `serving.json`. The companion verification receipt binds both fingerprints and the database file hash. Protected SQLite paths cannot be overwritten through the knowledge writer. The service pins its paths on startup, so drain and restart it to use another release. A running turn keeps its selected edition. The optional broader lineup-label index still checks the directory digest. M1 and D2 have identical directories. If a future directory changes, prepare the [matching optional labels](../visual/LINEUPS.md#optional-broader-identity-coverage) separately.

```bash
# Activate M1 and start the conversational desk.
python3 -m ballagent.mart activate --data "$D" --release 20261229-m1
./start-local
# From a second shell, check the resulting local inventory.
curl -fsS -H 'X-Baseball-Desk: 1' http://127.0.0.1:8765/api/status
```

For rollback stop the desk, select a retained verified pair, then start it again. This checks the sealed data and matching index without requiring the old source snapshot. Use the same command with `20261229-m1` to return to M1 after its first activation.

```bash
D="${BASEBALL_DATA_ROOT:-$HOME/.local/share/baseball-agent/foundation}"
python3 -m ballagent.mart rollback --data "$D" --release 20261228-d2
./start-local
```

### Verification record

* The [independent verifier](../../ballagent/mart_check.py) compared original CSV members, linked game sides, identities, lineup roles, positional starts, operands, nulls, rates, rankings and joined club totals across all twelve years. Run it separately with `python3 -m ballagent.mart_check "$E" "$D/retro"`. The maintenance verifier also checks the register, logical key uniqueness, cross-year identity spans, physical contracts and checksums.
* A disposable archive revision withdrew one 2020 game. The incremental output had 950 game summaries that year. All twelve annual manifests and all 192 Parquet hashes matched a full curated rebuild over the same revision. Retrying preserved the same seal. The 16,450,883 bytes of unshared temporary files were cleaned. Synthetic tests also changed batting credits, removed observations from a historical pitch date, invalidated its game bridge and checked identical full rebuilds.
* Fresh processes verified M1, D2, then M1 again. Light, Standard and Expert executed SQL across all eight new tables. In the 2024 R sample an isolated Python reduction of 30 team groups matched pooled club H/AB at 0.2432874938. A separate pitch query used count, handedness, previous pitch, location and sequence validity, returning 4,923 decisions across 13 pitch types. Intercepted requests demonstrated catalog delivery and indexed guidance in five roles. These checks measure availability and transmission. No autonomous reasoning comparison was performed.
* `python3 tools/offline_tests.py` passed 1,793 tests and cleaned a sampled 238.3 MiB fixture peak. `node tests/client.test.cjs` passed all seven checks. Provider inference, paid search and paid fetch used zero requests and zero tokens, costing $0.00. The normal desk and local status endpoint returned HTTP 200 with PostgreSQL and native search disabled.

| Release item | SHA-256 |
|---|---|
| M1 edition seal | `654cafdb49ba051a182b99c39da8d4cc76928c057c2282b4503ab5beca25f524` |
| Knowledge corpus | `f00c89727f861d744d36f31acada564c1a8352e8572ddf81243b19271fae2b9d` |
| Dictionary | `a933dc8fdb77aa152968211ccaa2369d3d8f29c2690662bd424b4dd243c0e0b0` |
