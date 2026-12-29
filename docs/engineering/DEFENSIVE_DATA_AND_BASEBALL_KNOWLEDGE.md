# Defensive data, baseball knowledge and playable lineups

Reviewed 2026-12-28. The reference installation now serves `edition-20261228-d2` with `knowledge-20261228-d2.sqlite3`. The seven existing SQL relations are unchanged. The eighth, **`fielding`**, adds recorded positions, starting assignments, workload and traditional credits. No advanced defensive leaderboard is installed.

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".** Identity links use the [Chadwick Baseball Bureau Persons Register](https://github.com/chadwickbureau/register) at the existing pinned release `836c6e8`, [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/). See [attribution](../../ATTRIBUTION.md). Keep notices with derivatives and transfers. All editions, source files, approvals, private indexes and operator selections stay local.

## Evidence already on disk

The review started with [the sealed base](DATA_FOUNDATION_UPGRADE.md), its full logical schema and actual values, the [Daily Logs bridge](FOUNDATION_LOGS.md), original ZIP members and local source inventory. No new data download was needed. In the base, `pitches` represents 8,502,933 decisions in 29,098 games from 2015-04-05 through 2026-09-14. This includes automatic events, incomplete tracking and spring games. Counting repeated pre-pitch IDs gives decision exposure. One ID at the same position in the same game can have hundreds of observations.

The [Savant CSV definitions](https://baseballsavant.mlb.com/csv-docs) and the archived columns identify the defensive side. In every decision `pitching_team` matched the home side in the top half or the away side in the bottom half. All nine ID columns had **zero nulls in every season**. IDs refer to the defending players, including when looking at the opposing batter's row.

| Position | Pitch field | Distinct observed player, team, game groups |
|---|---|---:|
| 1 P | `pitcher` | 253,102 |
| 2 C | `fielder_2` | 67,797 |
| 3 1B | `fielder_3` | 69,072 |
| 4 2B | `fielder_4` | 70,120 |
| 5 3B | `fielder_5` | 69,188 |
| 6 SS | `fielder_6` | 66,209 |
| 7 LF | `fielder_7` | 75,042 |
| 8 CF | `fielder_8` | 70,315 |
| 9 RF | `fielder_9` | 72,435 |

An independent grouping found 22,139 player-team-games at multiple non-pitcher positions. An ordered change of observed ID or role can reveal a change between decisions. It cannot time substitutions during unobserved play. Grouping by player, period, club and competition supports comparisons of common and less frequent roles. A primary or secondary designation is an analytical inference whose basis should be stated. `if_fielding_alignment` records categories such as standard, shade and shift. `of_fielding_alignment` includes strategic and fourth-outfielder categories. Each lacks 221,631 values. Neither field provides coordinates, a play-level success probability or individual fielding chances.

The old `logs` projection has 825,632 participant rows. Batting slot, order in slot, DH, pinch roles, pitching order, starter and pitching outs are useful, but none establishes a non-pitcher's starting assignment or innings. The original 12 annual ZIPs already included game information, batting, pitching, team statistics, fielding, play and player files. The new build reads the fielding and team starting records directly. It does not add a second play log, a roster census or another identity authority.

## Recorded defense

The [Retrosheet overview](https://www.retrosheet.org/downloads/csvoverview.html), [data dictionary](https://www.retrosheet.org/downloads/csvcontents.html) and [notice](https://www.retrosheet.org/notice.txt) informed the mapping. Each local `YYYYfielding.csv` had the same 28 columns. We use `stattype=value`, Retrosheet's selected values, and exclude 602 All-Star rows. These are source-recorded credits. We do not represent each value as an independently certified MLB ruling. No alternate discrepancy lines are added. Regular-season tiebreakers stay in R. The archive contains 27,622 R games and 480 postseason games across F, D, L and W.

| Season | Decisions | Nulls per alignment field | Fielding rows | Games | Linked games | Position outs | Zero-out rows |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2015 | 712,844 | 33,196 | 65,968 | 2,465 | 2,465 | 1,189,701 | 554 |
| 2016 | 726,275 | 13,582 | 66,023 | 2,463 | 2,463 | 1,186,281 | 507 |
| 2017 | 735,954 | 6,771 | 66,514 | 2,468 | 2,468 | 1,186,101 | 512 |
| 2018 | 734,567 | 6,058 | 67,554 | 2,464 | 2,464 | 1,190,790 | 520 |
| 2019 | 763,198 | 16,851 | 68,183 | 2,466 | 2,466 | 1,190,205 | 520 |
| 2020 | 280,398 | 1,261 | 26,410 | 951 | 951 | 442,881 | 111 |
| 2021 | 765,733 | 26,207 | 67,999 | 2,466 | 2,466 | 1,168,227 | 307 |
| 2022 | 775,330 | 39,986 | 67,283 | 2,470 | 2,470 | 1,182,807 | 244 |
| 2023 | 774,038 | 29,259 | 67,569 | 2,471 | 2,471 | 1,183,005 | 233 |
| 2024 | 760,249 | 24,318 | 67,448 | 2,472 | 2,472 | 1,184,661 | 235 |
| 2025 | 770,795 | 19,999 | 67,889 | 2,477 | 2,477 | 1,186,326 | 243 |
| 2026 | 703,552 | 4,143 | 68,588 | 2,469 | 2,255 | 1,182,258 | 204 |
| **All** | **8,502,933** | **221,631** | **767,428** | **28,102** | **27,888** | **13,473,243** | **4,190** |

The last 214 games, 6,170 rows from September 15 through October 28, 2026, lack `game_pk`. Retrosheet extends past the Statcast cutoff. Do not drop these games from a Logs-only analysis or silently mix the two 2026 periods. In the other direction, 1,210 Statcast games fall outside this fielding population. Availability describes the files reviewed and carries no guarantee against future corrections.

* **Keys and grain.** One row per `gid, retro_team, retro_id, position`. Retain `game_date`, `game_type`, normalized `team`, nullable MLBAM `player_id` and nullable `game_pk` from the verified participant bridge. The selected edition has 4,265 distinct MLBAM players and no missing player links. The directory grew from 7,409 to 7,411 IDs through the same pinned register, covering two defenders beyond the pitch cutoff.
* **Starts.** `position_number` follows the table above. `started` compares the player to `teamstats.start_f1` through `start_f9`. This gives exactly 505,836 starting assignments, one per side and position. The separate `reported_start` retains `d_gs`. It agrees on all team-listed starters but credits an additional catcher in one 2024 game. Five listed starters have `d_seq` greater than one. Treat `position_order` as that player's source sequence, never a start flag or a time-resolved series of stints. DH is a batting role available from `logs`.
* **Exposure.** `fielding_outs` comes directly from `d_ifouts`. Divide accumulated outs by three for innings. Zero can be a real appearance. Each of the nine positions balanced independently to 1,497,027 pitching outs. Their sum counts nine players on defense for each team out. It must never serve as the team innings denominator.
* **Credits.** The edition has 1,497,027 putouts, 503,107 assists, 30,941 errors, 124,318 double-play and 125 triple-play player participations. These fields and outs have no missing values. For fielding percentage use pooled (PO + A) / (PO + A + E) with a nonzero denominator. Scored chances leave unmeasured balls the defender never reached. The 63,480 catcher lines have 3,517 passed balls, 19,373 wild pitches while catching, 32,265 steals allowed and 10,530 caught stealings. Those four fields are null for other positions. A wild pitch is not an error charged to the catcher. These counts do not isolate receiving, blocking or throwing skill.

### Checks and examples

The extraction uses typed Python records with duplicate, side, position, sequence, starter, participant and pitching reconciliation checks. [The independent verifier](../../tools/check_fielding.py) reads original ZIP members with Arrow CSV, independently projects the columns in DuckDB, compares both directions with `EXCEPT ALL` and checks team totals. All 12 years passed. Team differences were zero for PO, A, E, PB, WP, SB and CS. Every one of the 84 original annual Parquets retained its checksum. The extractor and verifier share the previously verified identity bridge. No names or fuzzy links are used as join keys.

On shared games, the first observed non-pitcher defenders agreed with all 446,208 team-listed assignments. All recorded non-pitcher position groups appeared in pitch observations, with one extra observed group. This high agreement does not make the first available decision an official start. Keep both observations and listed assignments, particularly for suspended games, substitutions and truncated coverage.

A season aggregation at player, club, competition and position produced 34,607 groups. Across all years, the 767,428 rows represent 745,598 player-team-games, including 21,452 with multiple positions. This example compares usage within each competition. The workbench's selected years define the outer scan.

```sql
SELECT year(game_date) AS season, game_type, team, player_id, position,
       count(DISTINCT gid) AS games, count_if(started) AS starts,
       sum(fielding_outs) AS defensive_outs,
       sum(putouts) AS po, sum(assists) AS a, sum(errors) AS e
FROM fielding
WHERE player_id IS NOT NULL
GROUP BY 1,2,3,4,5
```

To compare with batting, first collapse the position rows. This left join preserved all 825,632 participants, 2,125,034 PA and 1,497,027 pitching outs. For an individual position filter within the subquery. Keep unmatched measurements null.

```sql
WITH defense AS (
    SELECT gid, retro_team, retro_id, sum(fielding_outs) AS defensive_outs
    FROM fielding GROUP BY 1,2,3
)
SELECT count(*) AS participants, sum(l.pa) AS pa, sum(l.outs) AS pitching_outs,
       sum(d.defensive_outs) AS defensive_outs
FROM logs l LEFT JOIN defense d USING (gid, retro_team, retro_id)
```

An independent left join from `appearances` by non-null `game_pk, team, player_id` after collapsing positions preserved 615,670 batter lines and 253,102 pitcher lines. Each side separately retained 8,502,933 decisions. Choose one role before aggregating. Avoid attaching counts to every pitch or adding batting and pitching exposures. For season totals match years, competition, teams and cutoff on both sides. Count distinct games before removing the position dimension.

## Discovery and permissions

The old detailed pitch catalog already mapped fielders. The short capability summary named only the catcher, and it could point elsewhere for starts and credited outs even with linked data. Routine feedback could remove the selection map, the fallback catalog described pitches alone, and assessment saw pitch fields after a batting-only acquisition. Candidate extraction also missed small supplemental position groups. These are verified gaps in the information supplied to the roles. They do not diagnose the foundation models.

The scoped catalog, `list_datasets`, `inspect_schema`, `describe_field`, Planner retrieval, Analytics feedback and Judge field context now distinguish recorded defense, observed IDs and available workloads. Annual schema inspection exposes non-null counts. Compact analytical feedback preserves the defensive map. Role-specific playbook guidance and retained artifact lineage make a previous batting-only result a reason to check scope. The discovery mechanism uses catalog metadata, knowledge retrieval and the interpreted objective. It does not route particular questions to predetermined SQL.

`fielding` follows the existing linked Logs, Retrosheet, source scope and processor controls. A fielding-only scope does not open other tables. The restricted common policy remains Logs-only with linked IDs withheld. The [current processing policy](DETAILED_DATA_PROCESSING_POLICY.md) permits individual fielding records under these grants. Lineage, labels, historical reuse checks and portable notices remain in force. Product requests carry the Retrosheet notice and applicable register credit. Final delivery credits the used sources. No provider, profile, effort, web route, price or limit was changed.

### Advanced statistics still unavailable

No approved leaderboard files were present. We reviewed [Savant OAA](https://baseballsavant.mlb.com/leaderboard/outs_above_average), [FRV](https://baseballsavant.mlb.com/leaderboard/fielding-run-value), arm and catcher board descriptions and CSV controls under the [MLB terms](https://www.mlb.com/official-information/terms-of-use). A public display does not establish permission to automate collection, keep and normalize files, redistribute data or submit measurements to model processors. No MLB crawler, automated export or new tracking data acquisition was used.

The [offline import guide](SAVANT_DEFENSE.md) documents supported seasons, exact manifest, allowed units, original-byte preservation and permission checks. The operator would need legitimately obtained per-scope player CSVs, MLBAM keys, verified headers, units, cutoff, split, season, qualifier, reviewed rights and proof covering local import and the intended product processing. An authorized bundle can add `savant_defense` to a fresh extension after independent comparison. Its grain is player, regular season, position or ALL, board and metric across clubs. Filter totals separately from components and preserve the relevant workload. Missing values remain null. Only synthetic files exercised the importer and optional SQL attachment. Actual export headers and values still require verification.

**No official OAA, FRV, range, arm or other component runs, tracking opportunities, framing, blocking, throwing or DRS are available through this addition.** The selected edition contains no `savant_defense` relation. Defensive outs, error rates, called strikes and catcher outcomes do not reconstruct those statistics.

## Shared Knowledge and role delivery

The existing [reference pack](../knowledge/SHARED_KNOWLEDGE.md) now has 27 reviewed `baseball-1` sections covering 19 domain topics and eight metric definitions. The new index has 15,256 active records. Relative to the previous database there are 21 additions, no deleted IDs, six revised baseball sections and eight revised pitch-field descriptions. The 26-method analytical playbook includes separate guidance for position usage and defensive value.

The sections reference the [2026 Official Baseball Rules](https://mktg.mlbstatic.com/mlb/official-information/2026-official-baseball-rules.pdf), [MLB DH history](https://www.mlb.com/glossary/rules/designated-hitter-rule), [position numbering](https://www.retrosheet.org/eventfile.htm), statistical glossaries and the individual data sources. They are project summaries with dates, locators, reference URLs and applicability where relevant. They distinguish strategic hypotheses and common responsibilities from formal rules. Topics include lineup exchange, batting sequence, changes and substitutions, pitchers, the eight other fielders, DH eras, regular and postseason distinctions, workload, credits, opportunity denominators, advanced metrics, bench use, platoons and positional costs. No fixed lineup formula, eligibility threshold or universal advanced-metric requirement was added.

1. **Stored and indexed.** The SQLite audit passed. Stable refs, editorial source checks, alias lookup and season filters use the same reference pack, not a second retrieval system.
2. **Discoverable.** On the activated database, a 2021 NL DH query located the 2020–21 section and a 2024 query located the 2022–26 section. Position workload returned the fielding method and defensive innings. Substitution, OAA, framing, FRV and blocking queries retrieved the corresponding notes. Tests also cover pre-2020 rules.
3. **Delivered.** Up to two relevant extra notes fit in 1,200 UTF-8 bytes where scope and context permit. The Semantic Interpreter, Planner, Analytics, Judge and Composer received the indexed defensive-innings reference in intercepted serialized requests. Routine follow-ups and closed repairs skip the extra guidance. An explicit evidence acquisition remains separate. [Projection tests](../../tests/test_baseball_guidance.py) distinguish candidate refs from those actually sent and exercise context pressure.
4. **Use by a model.** No live model was evaluated. Retrieval and controlled messages establish availability and delivery. They do not establish comprehension, a better strategic choice or an autonomous improvement rate.

## Playable selections and recovery

[The existing lineup component](../visual/LINEUPS.md) shares structural checks with decision selection and retained orders. A proposed batting order interpreted as needing full alignment or actual experience must resolve nine distinct identities, one assignment per slot, C, 1B, 2B, 3B, SS, LF, CF and RF plus DH or P according to the scenario. A two-way starter using the DH rule has one batting slot. An open scenario admits either conventional structure. Pure sequencing, hitter rankings, partial constraints, rosters and recorded orders have their own scope. The semantic reading still determines the applicable rules and whether a playable team was requested.

A maximum matching on observed candidate pairs detects missing groups and shared players competing for scarce assignments. It bounds potential coverage without choosing players. Experience-constrained proposals require admitted ID and position pairs using direct fielding groups or filters, participant columns or checked union branches. An arbitrary label on a batting result, a tracking split or a position constant alone cannot establish that link. Workload, periods, actual eligibility, defensive quality and the cost of a reassignment still require judgment.

The existing research loop can seek a missing group, retain earlier candidates and reassess. Before prose, the bound selector reports specific slots, duplicates and absent roles. The existing bounded correction accepts a revised selection or just reassigned positions. A successful decision supplies the article's order, native card and retained slots. Unresolved selections preserve independent supported choices and a concrete limitation and cannot be retained as a completed nine. Article selectors, plural orders and duplicate lists receive checks as well. These checks govern structured orders and recognizable repetitions. They cannot verify every free-text strategic assertion or simulate unusual substitution sequences.

[Assignment tests](../../tests/test_assignments.py) include competing candidates, limited position evidence, historical no-DH scenarios, pure sequencing, duplicate people and positions, corrections, offensive-only acquisition and incomplete delivery. One scripted turn executed isolated SQL over a synthetic fixture, received a missing-evidence judgment, acquired the defensive groups, reassessed and delivered the same checked nine in text and the card. Controlled role responses verify the recovery path. No extra approval role or routine model round trip was added.

## Build, verification and rollback

The private extension version is `fielding-1`. It copies verified annual files unchanged, checks selected ZIP hashes and the register, projects only new records and the extended directory, then seals a fresh edition. No pitch re-extraction, complete historical warehouse rebuild or database server is required. Only a new destination may be installed. Preserve the original inputs and use the pinned environment from [the base guide](DATA_FOUNDATION_UPGRADE.md).

```bash
umask 077
python3 -m ballagent.foundation_fielding --base "$BASE" --archives "$ZIPS" \
  --register "$REGISTER" --out "$NEW"
python3 -m ballagent.foundation verify "$NEW" --store "$RAW" --logs "$LOGS" \
  --archives "$ZIPS" --register "$REGISTER"
python3 -m tools.check_fielding "$BASE" "$NEW" "$ZIPS"
OPENBLAS_NUM_THREADS=1 python3 -m ballagent knowledge --db "$INDEX" build --archive "$NEW"
python3 -m ballagent knowledge --db "$INDEX" audit
```

The raw receipts, ZIPs, original Logs files, register, manifests, old and new partitions and both catalogs were checked. Use the edition seal and the audited corpus fingerprint to identify the selected pair.

| Private selection | Edition seal | Knowledge fingerprint |
|---|---|---|
| Retained `20261223-r2` | `07214b79a63840d43ea3816295455ea9d3071a48a824f0ad78cd5785b418bdf4` | `52113cb699f7db51cc7fffeb54e07b5bbffd89ce03002ea480134917637279dd` |
| Active `20261228-d2` | `f92668705120c17318c61aa7a149f797978cee54eab1be867d5c5732a85f233c` | `cd4e9b83be2b64c59a586888a878bd7022c6363a108f620182650c3973ee0bca` |

Defense index fingerprints include the edition seal. Both mixed pairs failed startup validation despite identical pitch partitions. The optional historical lineup name index binds to the directory digest. It was regenerated from the same register with all 22,965 label keys and mappings unchanged. The two original private files were preserved byte-for-byte. The reference installation keeps versioned, owner-only copies in the product directory. For a different installation, first prepare its own verified selections and [optional name index](../visual/LINEUPS.md#optional-broader-identity-coverage).

Stop the local desk before switching. On the reference installation, the following selects the retained base. Use `20261228-d2` instead to select the reviewed extension. Both files are individually replaced atomically. Start only after both replacements finish and check the startup inventory. Clear conflicting shell overrides first.

```bash
python3 - 20261223-r2 <<'PY'
import sys
from ballagent import foundation_store, product
root = product.directory()
release = sys.argv[1]
assert release in ('20261223-r2', '20261228-d2')
files = {k: (root / f'{k}-{release}.json').read_bytes()
         for k in ('lineup-names', 'serving')}
for key, data in files.items():
    foundation_store.write_atomic(root / f'{key}.json', data)
PY
./start-local
```

Fresh processes confirmed eight relations, rollback to seven, then eight again, including the matching optional labels. The normal launcher served the root and the status request with the desk header with HTTP 200 on loopback. Status reported the matching index, 117 logical pitch fields, eight relations, PostgreSQL disabled and native search disabled. The smoke listener was shut down cleanly. No public service was launched.

### Verification and cost

* The bounded local regression runner passed **1,721 Python tests**. All **seven client tests** passed. The normal Light, Standard and Expert selections each exercised dataset discovery, position coverage, identity labels, artifact inspection, isolated SQL and Python locally. A 2024 regular-season club sample had 82 player-position groups, all eight non-pitcher roles covered, 161 listed starts and 4,284 outs at each of nine positions. Python recovered 1,449 total starts. The original side records independently supported the 161-game denominator. These checks did not ask a live model to make a selection.
* OpenAI used **0 requests, 0 input, cached or output tokens and $0.00**. DeepSeek, provider search and provider fetch used zero requests and cost $0.00. Public documentation was reviewed separately. No accounting records, unsettled reservations, billing settings, credentials or interactive limits were changed.
* The host D: volume had 216.64 GiB free before the build, the Linux workspace about 898 GiB and the temporary filesystem 7.75 GiB. The new edition occupies 999,698,622 bytes including 4,789,342 bytes of new fielding Parquets. Its knowledge index occupies 62,570,496 bytes. The old sealed pair and source caches remain intact. A disposable pre-activation build and index occupied 1,063,751,789 bytes. They were removed after verification of their fingerprints and equality of all 96 Parquets to the reviewed edition. The full runner sampled a 238.3 MiB fixture peak and cleaned its disposable root. These are measured sizes and sampled peaks, not an estimate of instantaneous maximum disk use. The separate publication checkout contains source and public fixtures only.
