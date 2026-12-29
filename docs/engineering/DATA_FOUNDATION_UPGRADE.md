# Baseball Agent V2 · private data foundation

See the [defense extension and current selection](DEFENSIVE_DATA_AND_BASEBALL_KNOWLEDGE.md) for the subsequent eight-relation edition and rollback.

**Retained seven-relation base edition: `edition-20261223-r2` + `knowledge-20261223-r2.sqlite3` (PostgreSQL off).** The edition has **8,502,933 Statcast decision rows in 29,098 games**, a pitch relation, five derived relations and an optional seventh relation with **825,632** Retrosheet participant lines. Statcast ends **2026-09-14**. Daily Logs reach October 28, but cannot supply the missing pitches. The two data sources are not interchangeable. Activation changes the private startup selection, not the retained Parquets, PostgreSQL tables or previous knowledge database. No source data, built edition or operator configuration accompanies the source code.

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".** Player bridge and optional identity directory: [Chadwick Baseball Bureau Persons Register](https://github.com/chadwickbureau/register), [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/). See [attribution](../../ATTRIBUTION.md).

## What changed and why

The [prior inventory](../knowledge/PITCH_DATA.md) described 26-field pitch projections. The historical archiver and recent loader both selected fields and required both plate coordinates. The schedule backfill recovered a competition label, not sequence, game state or omitted rows. The nine historical Parquets and the guarded PostgreSQL reader were examined read-only. The installed directory is not a historical player census. The [independent audit](FOUNDATION_AUDIT.md) balanced every retained field and multiplicity: **8,365,003** matching records, **zero** surplus on either side after the location filter. The filter removed 137,930 decisions, 57,382 non-null event labels and **640 entire games**. A location requirement belongs in a location denominator, not at ingestion.

The original local pybaseball cache already had **5,041** single-date snapshots. The build recovered the cached Parquet bytes, not the original wire CSV. All 119 names survived there, with **77** physical layouts (including nullable/all-null variations). We selected one complete *file* per date, not a claim of a complete schedule. The 2,400 selected files had September 16, 2026 UTC capture epochs. Retaining revisions matters: 1,276,113 of 8,312,453 matched keys changed at least one value between first and last captures on overlapping dates; three keys appeared and two disappeared. Neither a visible-field `DISTINCT` nor appending overlapping refetches is valid.

**Acquisition decision.** Checked [Savant definitions](https://baseballsavant.mlb.com/csv-docs) and [MLB terms](https://www.mlb.com/official-information/terms-of-use). The prohibition on automated collection was a reason not to run a new Savant download or schedule a crawler. No alternate access route or subscription was used. Future full-day CSV import is **offline** and requires an operator with the necessary rights, including separate permission for any model processing. No missing-day backfill is implied by this code. The separate [Daily Logs review](FOUNDATION_LOGS.md) covers the notice, bounded acquisition of twelve yearly archives and crosswalk. A pinned public Chadwick release replaced the incomplete cached bridge. No names, scores alone or ordering of MLB game IDs were used to match games. No new play-by-play, biomechanics, contracts, transactions, roster or scouting feed was assumed.

A June 15 pilot used 2015, 2019, 2023 and 2026 (3,930 / 4,399 / 3,120 / 2,791 decisions respectively). It exercised multiple measurement eras and automatic/null cases before the full build. The 2026 partition is right-truncated, 2020 is short and spring coverage is uneven. None of these are zero observations for the missing periods.

## What is available

All-competition counts unless marked R. R is regular season. Extrema are recorded game dates, **not** a statement about when suspended play resumed or a proof of daily continuity. The last three columns include **all** available competitions.

| Year | Games | Decisions | R games | R decisions | R unlocated | R first – last | PA keys | Completed | Role-games |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| 2015 | 2,465 | 712,844 | 2,429 | 702,306 | 624 | 04-05 – 10-04 | 186,786 | 186,300 | 72,480 |
| 2016 | 2,464 | 726,275 | 2,428 | 715,823 | 102 | 04-03 – 10-02 | 187,640 | 187,202 | 72,563 |
| 2017 | 2,468 | 735,954 | 2,430 | 724,627 | 6,070 | 04-02 – 10-01 | 188,489 | 188,081 | 73,061 |
| 2018 | 2,464 | 734,567 | 2,431 | 724,452 | 6,186 | 03-29 – 10-01 | 188,120 | 187,680 | 73,878 |
| 2019 | 2,564 | 763,198 | 2,429 | 735,090 | 7,307 | 03-20 – 09-29 | 197,066 | 196,705 | 78,427 |
| 2020 | 951 | 280,398 | 898 | 264,262 | 702 | 07-23 – 09-27 | 70,657 | 70,519 | 27,550 |
| 2021 | 2,678 | 765,733 | 2,429 | 712,320 | 3,044 | 04-01 – 10-03 | 200,866 | 200,516 | 83,515 |
| 2022 | 2,738 | 775,330 | 2,430 | 710,210 | 2,054 | 04-07 – 10-05 | 205,732 | 205,306 | 82,722 |
| 2023 | 2,666 | 774,038 | 2,430 | 720,684 | 3,011 | 03-30 – 10-01 | 202,285 | 201,868 | 78,904 |
| 2024 | 2,629 | 760,249 | 2,429 | 711,899 | 2,673 | 03-20 – 09-30 | 198,091 | 197,632 | 77,497 |
| 2025 | 2,626 | 770,795 | 2,430 | 712,528 | 2,619 | 03-18 – 09-28 | 198,326 | 197,859 | 77,414 |
| 2026 partial | 2,385 | 703,552 | 2,255 | 665,555 | 2,520 | 03-25 – 09-14 | 180,932 | 180,505 | 70,761 |

The 27,448 R games have 8,099,756 rows. There are also 1,210 spring games and 440 postseason games (`F/D/L/W`). Some early years have no spring observations. The staged 2019 regular season starts March 20, not the March 28 of the narrow archive. Do not assume that filtering out spring games fixes every location-related omission.

### Grains, keys and joins

[Exact reviewed columns and definitions](../../ballagent/foundation_catalog.py) · [derivation code](../../ballagent/foundation.py) · [log schema and mapping](FOUNDATION_LOGS.md)

| Logical relation | Rows | Key and semantics |
|---|---:|---|
| `pitches` | 8,502,933 | Candidate `(game_pk, at_bat_number, pitch_number)` orders **recorded decisions**, including 24,904 `automatic_ball` / `automatic_strike` rows. IDs and pre/post state belong to that decision. |
| `plate_appearances` | 2,204,990 | `(game_pk, at_bat_number)`. First observed state/IDs, ending IDs/event, decision counts, substitutions and separate completion and order flags. Not a table of charged at bats. |
| `appearances` | 868,772 | `(game_pk, team, role, player_id)`. Whole observed batter or pitcher participation including 203 with no completed ending attributed. `entry_inning` and `observed_order` are observed, not official role, appearance time or separate re-entry stints. |
| `games` | 29,098 | `game_pk`; both sides, last observed post-decision scores, PA and decision coverage. Not certified final scores. |
| `player_seasons` | 42,683 | `(season, game_type, team, role, player_id)`. Sum components across clubs for a player total; a team line is not a continuous stint. |
| `team_seasons` | 1,596 | `(season, game_type, team, role)`. Distinct participants/games and additive components, not an official standings table. |
| `logs` (optional) | 825,632 | `(gid, retro_team, retro_id)`; normalized club, nullable MLB game and player keys, park, game number, lineup, PH/PR/DH, batting and credited pitching line. `pitcher_order=1` is starter; `>1` relief; null non-pitcher. Runs repeat per side. |

* **Sequencing:** No duplicate or missing pitch keys, nonconsecutive PA sequences or competing terminal events in the selected inputs. An independent predecessor self-join agreed on every applicable row. `sequence_ok` means unique numbers `1..N`, not every real throw. `previous_*` is within the PA, not the last row surviving a filter. Check pitcher/batter changes. Gaps suppress predecessor inference; duplicate numbers also suppress first/last attribution. Unbindable required IDs or conflicting sides fail the build, not a silent deletion. There were **403 unused PA numbers across 401 games**; no replacement rows were created.
* **Completion:** 2,200,173 groups had an unambiguous ending and exactly one reviewed completed event. The remainder: 1,237 without events, 3,578 `truncated_pa`, two `game_advisory`. Unknown labels are retained and reported, not treated as outs. Strikeout double plays count one K, intentional walks count in BB, catcher interference contributes a completed trip but not an AB. There were 684 multi-pitcher and 226 multi-batter groups. The last observed IDs are not a scorer's adjudication of inherited counts. A valid ending does not prove intact sequencing.
* **Multiplicity:** Top means home pitching, bottom means away pitching. Both sides share a game ID. Keep team and role in joins; both roles count each underlying decision once. There were 17,103 player-games with both observed roles and 1,863 regular-season player-role-year groups spanning multiple clubs. Every role reconciled across appearance and season summaries, including hits, K, BB and AB. Never repeat an outing's outs for every pitch. Aggregate pitches first or join `appearances` to `logs` on game, team and player, restricting to the corresponding role. Use `gid`, not a nullable bridge, to count all log games.
* **External checks:** 28,102 distinct Daily Logs games; **27,888 linked**, including every 2015–25 game in the logs and 2,255 in 2026. All 214 unmatched games fall after the pitch endpoint (174 R and 40 postseason). Of 880 numbered games, 872 linked. All participant IDs mapped on this register. Linked dates, competition, sides and 55,776 starting arms agreed. Of 239,444 linked pitching lines, six had no observed pitching appearance and four comparable ranks differed; 340 comparable BF totals differed from last-ID endings. Six team scores differed from the last observed score. Log PA totaled 2,108,967 vs 2,108,838 observed completions on linked sides (128 sides differed); net logs minus observed AB −8, hits −3, K 0. A net zero does not prove individual agreement. Differences are **not** overwritten, and their individual causes have not all been adjudicated.
* **Identity:** the separate, optional directory found labels for all 7,409 observed MLBAM role IDs (4,882 batters and 3,868 pitchers, overlapping), but only 7,349 distinct display strings. Match by ID. Names can be shared, abbreviated or missing; a directory candidate proves neither roster nor availability. No biographies or full register table are exposed. The original cached crosswalk left 6,877 log participants unmapped; the final source revision is documented in [the log review](FOUNDATION_LOGS.md).

### Fields and missingness

`pitches` stores 119 reviewed native fields plus seven derived columns (`pitching_team`, `batting_team`, `automatic`, `sequence_ok`, `previous_pitch_type`, `previous_description`, `previous_pitcher`). **117** are logical SQL fields: 110 native plus seven derived. Free text `des`, `sv_id`, umpire and deprecated fields remain private. Unreviewed future columns stay in raw and schema receipts until explicitly reviewed. No column is granted from its spelling alone. The annual report records schema presence, non-null counts, observed categories, competitions, dates, exclusions and hashes. `inspect_schema` can distinguish absent vs present-but-all-null native fields. Derived fields have no native schema days.

| Family | Practical interpretation |
|---|---|
| Pitch, release, flight | Velocity mph (pre-2017 adjustment, later tracking), spin rpm; release coordinates/extension and `pfx_x/z` feet. Velocity/acceleration components at y=50 feet are not a tracked trajectory. Spin axis wraps around and first appears in 2016. 2020 is a tracking transition; arm angle first appears July 23, 2020. |
| Location, state, defense | Catcher-view `plate_x/z` feet, pre-pitch counts/outs/runner IDs, home/away and offense-relative scores, fielder IDs and alignment categories. Runner null generally means empty; check coverage. A catcher ID is not receiving skill. Through 2025 front of plate/operator zone, from 2026 middle of plate/ABS-defined bounds. Do not impute missing points or clip outliers silently. |
| Contact, expected values | `description='hit_into_play'` includes HR. `bb_type` is the native shape, `launch_speed_angle=6` a barrel class. EV can also occur on fouls. `hc_x/y` are chart coordinates, not a physical landing survey. Match actual and expected outcomes on the same eligible rows. `woba_value` needs the applicable denominator and weighting convention. |
| Bat tracking | Bat speed mph, swing length feet, attack direction/angle and tilt degrees, intercept offsets inches. First observed **2023-07-14**, not a full year. Missing does not mean a take or zero. Straight recorded averages are not the official top-90% average. No assumed unit for miss distance. |
| Time and expectancy | `delta_run_exp` is pitch-level, `delta_home_win_exp` is PA-related; don't accumulate a PA quantity per pitch. Win probability is not leverage index. Distinguish prior PA count from pitcher lineup passes. Age definitions differ; days to next game would leak future information in a pregame model. |

For example, the edition has 8,365,609 horizontal vs 8,365,753 vertical movement values, 8,201,022 spin rates, 4,444,447 arm angles, 1,120,896 bat speeds and 1,451,546 contact quality classes. These are not rates over eligible swings. Recorded extrema include 21.7–105.7 mph release speeds and a plate z below −57 ft. No out-of-range pre-pitch counts/outs or inconsistencies in the checked batting-side score mapping. The [field-era audit](FOUNDATION_AUDIT.md) found that horizontal `api_break_*` numeric values match signed `pfx_x` in **feet**, despite documentation saying inches. Keep original values. Prefer the verified `pfx` frame and explicitly convert; do not assign that finding to the vertical API field or later exports.

## Building and operating an edition

Use a trusted local Linux environment with the project's `analytics` and `knowledge` extras. The checked build used Python 3.14.4, DuckDB 1.5.4, PyArrow 24.0.0 and SQLGlot 30.18.0. Source file paths below are examples outside the checkout. No service, browser key or network call is required. Keep original archives, licenses, captures and retrieval metadata private. Do not put them under Git, a static server or the sandbox.

```bash
set -eu
umask 077
D="$HOME/.local/share/baseball-agent/foundation"
mkdir -p "$D"
CACHE="$HOME/.pybaseball/cache"       # only an already authorized, reviewed local cache
STORE="$D/raw"
# Exact old league-wide daily detail query only. No downloader.
python -m ballagent.foundation recover --store "$STORE" --cache "$CACHE" \
  --start 2015-01-01 --end 2026-12-31

# Choose NEW private destinations for each new release.
P="$D/pitches-new"; L="$D/logs-new"; E="$D/edition-new"
K="$D/knowledge-new.sqlite3"
python -m ballagent.foundation build --store "$STORE" --years 2015:2026 --out "$P"
python -m ballagent.foundation verify "$P" --store "$STORE"

# Optional, when all twelve authorized YYYYcsvs.zip files and the matching
# Chadwick public release ZIP are present. No need for logs to use P alone.
python -m ballagent.foundation_logs --archives "$D/retro" --register "$D/register.zip" \
  --pitches "$P" --out "$L"
python -m ballagent.foundation build --store "$STORE" --years 2015:2026 \
  --reuse "$P" --logs "$L" --names "$D/register.zip" --out "$E"
python -m ballagent.foundation verify "$E" --store "$STORE" --logs "$L" \
  --archives "$D/retro" --register "$D/register.zip"
python -m tools.check_edition "$E" --benchmark
# Additional full source-value control for this 119-field Parquet cache only:
python -m tools.check_edition "$E" --compare-cache "$STORE"

# Optional: a new local index, NOT the installed knowledge DB.
python -m ballagent knowledge --db "$K" build --archive "$E"
python -m ballagent knowledge --db "$K" audit
```

**Storage contract.** `foundation_store` writes raw bytes once per SHA-256 plus separate layout and capture receipts. A receipt commits last, after object persistence; rerunning the same capture is idempotent. The reviewed query, UTC acquisition time, day, field layout, row count, bytes and digest travel with each choice. A supplied CSV retains literal bytes including unknown fields; blank cells become null, identical duplicate headers collapse only in the typed projection, conflicting duplicates fail. Invalid input stays with the operator; a retained object that cannot be normalized stays in raw. Identifiers must cast without fractional loss. Derived values never replace native observations.

`selection.json` freezes the daily choices, process version and optional input pins. `YYYY.json` records the partition ID, annual checks and file digests; `catalog.json` binds partitions, log pins and optional directory. `READY` seals that catalog. The CLI verifies the chain and optional sources; keep an independent copy of the seal and reviewed build revision. Checksums detect changes, not a malicious operator who can replace every file. The serving root must be immutable and trusted. `verify --store` checks selected raw captures, not every superseded file. The source audit and `--compare-cache` are independent controls, not code run by the agent.

**Corrections and updates.** Supply one legitimately obtained, complete replacement detail export per game date (not a team subset or just the changed rows). The operator must check scope: dates and column checks cannot certify completeness. Example with explicit operator-supplied variables:

```bash
python -m ballagent.foundation import-day --store "$STORE" --day "$GAME_DAY" \
  --acquired "$CAPTURE_WITH_UTC_OFFSET" --csv "$FULL_DAY_CSV"
python -m ballagent.foundation build --store "$STORE" --years 2015:2026 \
  --reuse "$E" --out "$D/pitches-next"
```

Latest eligible capture wins **by day**; `build --as-of <offset-timestamp>` can select an earlier pitch vintage. That cutoff is not an as-of claim about logs or register. A tie with conflicting bytes is refused when selecting that vintage. Earlier captures are not deleted. There is no automatic tombstone for a day with no rows. Every requested year needs input; individual missing dates remain gaps. Inspect added/removed dates, counts, field drift, identifiers and corrections against the prior reports. Use a single writer. A partial build lives in a hidden sibling `.NAME.building`; the same arguments resume verified yearly checkpoints, changed inputs require a fresh destination. Completed editions are never overwritten. Reuse copies unchanged validated partitions rather than hard-linking them. Attach matching log partitions only after rebuilding the changed-year crosswalk with the **exact** new pitch file; renew all mappings if the register changes. Run verification, comparisons and any separate index build again. Bump the process/schema revision when changing derivations; don't reuse older logic by accident.

**Verified release.** Under the example `D`, the checked private destinations are `edition-20261223-r2`, `logs-r2`, `raw`, `retro`, `register.zip` and `knowledge-20261223-r2.sqlite3`. The staged index audited at 15,235 active records. The edition has 84 Parquet files; 994,905,861 bytes including metadata and directory. Raw: 4,752 distinct objects, 3,117,706,192 bytes, 5,041 receipts. Allow additional space for original archives, scratch and at least one previous complete serving copy. Approximate observed wall times: recovery 65 s; full pitch/derived build 119 s; logs 29 s; reuse, attach and add names 6 s; verify with selected raw inputs 3.4 s. A fresh 2025 reconstruction matched all six Parquet digests and report statistics. Reproducibility is scoped to these pinned inputs and build environment; compare logical values across different encoders.

### Explicit activation and rollback — operator only

1. Verify the intended root, inputs, hashes, access rights and staged index. Record the previous code, archive, PG, knowledge, directory, logs and research settings. Do not point the service at a raw store, an interrupted directory, a symlink or mixed editions. Use a **new process and thread**; don't mix previously retained results with a different source edition.
2. To test without switching the service, use process-only settings. For example, with `E` and `K` set to the verified edition and index:

   ```bash
   BASEBALL_ARCHIVE="$E" BASEBALL_KNOWLEDGE_DB="$K" BASEBALL_PG_ENABLED=0 \
   BASEBALL_WEB_ENABLED=0 BASEBALL_DEEPSEEK_NATIVE_SEARCH=0 BASEBALL_DEEPSEEK_TOOLS=0 \
   python -m ballagent lookup 'Logan Webb' 2022 pitch_speed --pitch SI
   ```

3. **Only after approval**, stop the old server when idle. Back up the previous operator settings outside the checkout (0700 directory, 0600 files). Preserve any existing `serving.json` or record its absence, explicit overrides and the separate research configuration. Leave credentials, holds and accounting in place. Do not modify the old datasets. The legacy PG reader overlaps this edition in 2024–26; product startup rejects PG with a foundation archive.
4. **One-time selection or future upgrade:** supply the two verified paths together. For the reference pair, `D="$HOME/.local/share/baseball-agent/foundation"`, `E="$D/edition-20261223-r2"` and `K="$D/knowledge-20261223-r2.sqlite3"`. For a new edition build into new destinations and repeat offline `verify` (including original inputs) and `knowledge --db "$K" audit` first. Compare hashes and coverage with the independent release record. With the project Python, after backup, atomically install just the selection:

   ```bash
   umask 077
   python - "$E" "$K" <<'PY'
   from pathlib import Path
   import json, sys
   from ballagent import product
   from ballagent.foundation_store import write_atomic
   edition, index = (Path(p).absolute() for p in sys.argv[1:])
   settings = {
       'BASEBALL_ARCHIVE': str(edition), 'BASEBALL_KNOWLEDGE_DB': str(index),
       'BASEBALL_PG_ENABLED': '0', 'BASEBALL_DEEPSEEK_NATIVE_SEARCH': '0',
       'BASEBALL_FOUNDATION_NAMES': '1', 'BASEBALL_FOUNDATION_LOGS': '1',
   }
   write_atomic(product.directory() / 'serving.json', (json.dumps(settings, indent=2) + '\n').encode())
   PY
   ```

   Set either opt-in to `'0'` if not authorized. Names are limited to observed IDs. `logs` requires the existing web and Retrosheet switches, request scope and no applicable hold. This file does **not** grant web access. For a logs-only policy, when already authorized, keep `BASEBALL_SEARCH_INDEX=none`, `BASEBALL_WEB_PUBLISHERS=''`, `BASEBALL_WIKI_ENABLED=0`, `BASEBALL_DEEPSEEK_TOOLS=0` and `BASEBALL_DEEPSEEK_NATIVE_SEARCH=0` in the server environment. Do not broaden source or model rights. Private RAG records and raw analytical extracts remain local; only existing permitted results and context can reach the processor.
5. **Normal startup:** in a fresh configured shell with no stale overrides, run `./start-local`. Read `capabilities.serving` in [loopback status](../DEVELOPER_SETUP.md#persistent-local-edition) and compare its seal and fingerprint with the approved pair. For this edition expect 117 pitch fields, five derived relations, optional `logs` and 7,409 directory IDs when enabled. Check PG is disabled and the intended research channels are available. Use **New conversation**; do not resume old results.
6. **Rollback:** stop the server and restore the previous `serving.json` from the protected backup. If there was **no** file before activation, as on the reference installation, use the following from the project root in a fresh shell (choose a free `.off` name). This restores the sibling Parquets, guarded PG reader, default knowledge DB and previous identity settings. The standalone research file and credential source are independent and unchanged.

   ```bash
   mv -i ~/.baseball-agent-product/{serving.json,serving.json.off}
   ./start-local
   ```

   Restore any previous explicit settings if applicable. Check status for the prior archive years, PG reader, knowledge fingerprint and research policy; start a fresh conversation. To reselect the same verified pair, stop, reverse the rename and restart. No rebuild, migration, Git reset or restoration of an old usage ledger is required.

## Workbench and validation

The same seven cognitive roles decide how to investigate. No new plan router, model browsing mode, canned answer service or generated SQL endpoint. The 22-method [playbook](../knowledge/SHARED_KNOWLEDGE.md) supplies optional guidance by role. `list_datasets`, `inspect_schema` with source/years and optional `query` relation and `columns`, `describe_field` and focused retrieval expose compatible schema, source spans, definitions and measurement coverage. Definitions are not availability or evidence. A legacy file doesn't acquire new permissions just by adding a column. The PostgreSQL projection is unchanged.

The parser authorizes logical relations only. The Parquet adapter checks bounded descriptors, physical schema and per-year binding against a sealed catalog, then registers closed Arrow datasets with column pruning. Each relation is independently year-filtered before joins. The artifact records exact method, versions, partition identities, relevant spans and dependencies. The [current processing policy](DETAILED_DATA_PROCESSING_POLICY.md) permits bounded inspection of authorized detailed rows and summaries. Preserve IDs, roles and denominator components where relevant. Neither name lookup nor a field alias grants source access. Existing isolated Python and SQL result limits still apply. See [security checks](WORKBENCH_SECURITY.md).

`tools.check_edition --compare-cache` used a second parser and batched, null-safe full joins over all 119 fields against the selected originals. **All 8,502,933 keys matched without a differing native value.** This complements, rather than replaces, the [independent audit against both installed stores](FOUNDATION_AUDIT.md). The checker compares predecessor and terminal keys, score/side consistency, role totals, season sums and log bridge discrepancies. Additional guarded-query controls, not live model outcomes:

* 2025 R completed trips starting with someone in scoring position, by 0/1/2 outs: **8,200 / 15,363 / 19,518**, hits **1,927 / 3,472 / 4,062**. Independent Python paired opener state with final events by PA key. Terminal state isn't necessarily entry state.
* 2025 R `hit_into_play`: **10,737** class-6 contacts; **460** missing a quality class, not zero-quality events. Across all R decisions 330,422 bat speeds averaged 69.62776 mph. Both agreed with raw counters. This population differs from fair contact alone, below.
* 2025 R outing-level join, restricted to pitching, matched all 4,860 starts and 16,008 relief lines. For club totals, summing team-specific player components gave the same results as the team tables; individual roles must not be combined.

### Measured query costs

One local run, milliseconds from `sql_tools.execute` through bounded results. Fresh locked in-memory DuckDB per query, two threads, 384 MB engine limit, no disk spill. First invocation, then median of three more; not a cold-disk benchmark or end-to-end model timing. Single-year queries use partial 2026, three years use 2024–26, panel uses all twelve. [Exact benchmark queries](../../tools/check_edition.py).

| Guarded query | First ms | Subsequent median ms |
|---|---:|---:|
| Pitch type and horizontal movement | 96.7 | 40.9 |
| Completed PA event distribution | 26.4 | 27.7 |
| Pitcher order and workload | 27.5 | 27.6 |
| Pitches joined to role-game entries | 140.1 | 100.5 |
| Same-arm second decision by previous result | 45.3 | 38.6 |
| PA entry state and scoring components | 25.0 | 25.8 |
| Three years of contact shape, EV and bat speed | 102.7 | 89.2 |
| Twelve-year role totals from player seasons | 81.2 | 101.1 |
| Twelve-year measured pitch movement | 281.8 | 248.3 |

These are different questions, not a matched speedup claim. Raw joins can still multiply rows or exceed the time/memory limits; use narrower grains and compare matched counts. Arrow and the Python process also consume memory outside the DuckDB limit.

### Real, metered investigations

Eight independent product turns during development, **five** distinct tasks. `delivery.deliver`, fresh conversations, existing local accounting and finalization, no external search or native model research. Enabled Retrosheet for the role question; PG off. The last tracking turn used the final sealed edition and staged index. Earlier results were checked against the final data; the code changed between trials. Pro handled interpretation and planning when invoked, Flash the other active roles. Web Research was not needed. No expected answers were supplied. Counts below include unsuccessful and local-only executions. Estimates are local accounting estimates, not invoices.

| Task / stage | Seconds | Sends | SQL / Python | Estimated USD | Product status |
|---|---:|---:|---:|---:|---|
| Adjacent decisions | 35.274 | 9 | 2 / 0 | .008618 | supported |
| Ground-ball share, first | 27.846 | 5 | 1 / 0 | .003988 | partial, chart |
| Relief workloads, first | 157.784 | 34 | 17 / 0 | .037746 | partial, schema mismatch |
| Relief after grain/recovery guidance | 43.160 | 12 | 3 / 0 | .011452 | supported |
| Ground-ball share, two further iterations | 39.911 + 23.350 | 8 + 5 | 2 / 0 | .011015 | both partial, chart |
| Two-season movement, Chinese | 119.320 | 18 | 1 / 3 | .021116 | partial, assessment |
| Bat-speed trend, fresh task | 18.954 | 5 | 1 / 0 | .003640 | supported, chart compiled |

Total **96 sends**, 27 SQL and three isolated Python executions, 465.599 worker seconds, estimated **$0.097576**, no unpriced send or model transport error. There were 14 schema errors across these turns. Interpretation, schema repairs and support judgments can fail despite correct data. This is not a controlled model comparison. The [earlier matched trials](ANALYTICAL_PLAYBOOK.md) used different fields and populations.

1. **2023 R sequencing.** Independent Python grouped the original decisions by game and PA, matched numbers 1 and 2 by pitcher and required a classified second pitch. FF followed `ball` in 21,034/66,850 (31.4645%) vs `called_strike` in 14,943/55,974 (26.6963%). The agent used the correct counts and signed evidence, but described the absolute gap with the subtraction order. Called strike minus ball is **−4.7681 percentage points**. A supported status is not a prose correctness guarantee.
2. **2016 vs 2025 R ground balls.** Independent raw counts on `hit_into_play` with native `bb_type`: 59,411/128,819 vs 52,920/124,891 (46.12% vs 42.37%), six vs eight unclassified. The analytical counts were right; chart binding failed for different expression shapes. Final offline replay of all three model-query shapes produced bound annual trends with the correct values. The missing live charts are **not** reclassified as successes. The general binder requires an actual year, fixed regular-season scope, a verified count ratio or measured mean and all result rows; no model-supplied chart points. It retains projected counts only when expressions match, and marks gaps between displayed years.
3. **2025 R relief.** First attempt conflated decisions with terminal event counts, created private intermediates and failed to establish the comparison. After clearer relation and aggregate-recovery guidance, the model aggregated at outing grain and joined recorded order and outs. First relievers: 4,831 outings, 18,796 outs, 104,053 decisions (3.89 and 21.54 per outing). Later: 11,177, 34,793, 194,635 (3.11 and 17.41). Independent counters used original pitching CSV credits and separately ordered original game-side observations, not the model's table. Zero observed order disagreements here, not in every year.
4. **2022–23 R Gerrit Cole FF movement.** Raw `fsum` means for catcher-view x/z: −0.86540 / 1.52663 ft (1,695 each) and −0.69757 / 1.45278 ft (1,736 each). The agent supplied correct measurements and compiled player cards with units and per-component counts. It also spent three Python executions on figures and left a visual-related evidence obligation open. It remained partial. These measurements are not plate locations or intended targets.
5. **2024–25 R bat speed on balls hit into play, HR included.** Independent original rows gave 70.84695 mph on 114,094/124,207 contacts and 71.12961 on 119,507/124,899. The final agent delivered **+0.28 mph**, both denominators and a native two-point chart with the measured sample columns. Coverage changed. This is neither an official top-90% statistic nor proof that individual hitters improved.

### Release checks and remaining boundaries

The integrated checkout passed **874 Python tests**, **4 Node tests** and the Chromium 153 browser smoke suite. Reproduce with `python -m pytest -q`, `node --test tests/client.test.cjs` and, with the existing optional browser dependencies, `python -m tools.visual_smoke --chromium /path/to/chrome`. A prompt-size regression initially prevented the reserved historical composer call in two capacity tests; keeping the old campaign contract and making new directory guidance conditional restored both, without raising limits. Synthetic coverage includes corrections, schema drift, duplicate and missing keys, unknown events, substitutions, resume/reuse, tamper and symlink rejection, source constraints, crosswalk collisions and doubleheaders, SQL privacy, identity ambiguity, unit/denominator lineage and annual chart rejection. Browser checks use local fixtures, not live answers, and exercise streaming, Finish Now, cancellation, session figures, visual binding, layout and fallbacks. No credentials or real data are needed for these tests.

Not delivered or implied: full late-2026 Statcast, a daily refresh service, permission to collect new data, a source of exact fielder paths or umpire intent, automatic scoring corrections, complete historical rosters or a guarantee of autonomous model accuracy. A validated analytical substrate makes more questions computable; it does not remove the need to inspect the method, units, population and evidence.
