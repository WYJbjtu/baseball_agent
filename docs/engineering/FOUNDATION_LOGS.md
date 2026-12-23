# Offline Daily Logs staging

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

This is a private input to an operator-built edition, separate from the three packaged projections. [Retrosheet’s notice](https://www.retrosheet.org/notice.txt) requires the statement above to appear prominently for transfers and products. Keep it with derivatives. Retrosheet offers no accuracy guarantee and can revise its records. Its permission does **not** cover other inputs. Use lawfully held [Savant](https://www.mlb.com/official-information/terms-of-use) and [Chadwick register](https://github.com/chadwickbureau/register) material only within applicable permissions. Do not publish the joined tables, register, source files, manifests or receipts. See [attribution](../../ATTRIBUTION.md) and [publication policy](../PUBLICATION.md). Staging does not enable lookup, provider processing or any runtime source.

## Rebuild outside the checkout

1. Review the current notice, download listing and access conditions. Use the **year** links on the [Daily Logs page](https://www.retrosheet.org/downloads/csvdownloads.html), not Game Logs, box scores or player pages. The reviewed downloads used `https://www.retrosheet.org/downloads/YYYY/YYYYcsvs.zip` for 2015–2026. The checked robots rules did not restrict these paths. Obtain only needed archives, serially, pausing at least three seconds between requests; stop on refusal, redirect or unexpected content. The acquisition checked HTTPS, HTTP 200, ZIP content type, a 100-second limit, at most 64 MiB per ZIP, 20 entries and 512 MiB total expanded per archive, and CRCs. Cache files, response headers and notices privately. Do not infer approval for a new channel or edition.
2. Prepare matching `mlb_statcast_YYYY.parquet` pitch partitions first and select **one** pinned Chadwick public release ZIP (16 `data/people-*.csv` shards) or local register Parquet with native `key_retro` and `key_mlbam`. No lookup by name or external identity service. Use the project analytics environment (DuckDB and PyArrow). Inputs must remain immutable throughout the build.
3. Set the following paths to private local locations. Use a fresh staging directory; the command replaces individual target files atomically, not an entire edition. Omit `--year` to build all twelve seasons. No downloader, credentials or network connection are needed.

```bash
umask 077
python -m ballagent.foundation_logs --pitches "$PITCH_DIR" --archives "$ZIP_DIR" \
  --register "$REGISTER" --out "$LOG_STAGE" --year 2024
```

The Python equivalent is `build_logs(year, pitches, zip_path, register, out)` with four file paths and `out` named `logs_YYYY.parquet`. Each JSON result reports counts and input SHA-256 digests. Parquet metadata carries `credit`, `source` (year URL), `year`, `zip_sha256`, `register_sha256` and `pitch_file_sha256` (exact pitch file bytes). Retain the digests with the operator’s input selection; they record provenance, not a guarantee of upstream authenticity. Review changes before attaching with the edition builder’s `--logs` option; use its matching pitch partitions. An interrupted batch is not a ready edition.

## Grain and matching

Read `gameinfo`, `pitching` and `batting` CSV members in the ZIP, using only `stattype=value` player records. Exclude All-Star games, not regular club appearances. Keep **one row per `(gid, retro_id, team)`**, including zero-PA participants, substitutes and pitchers outside the batting order. A two-way appearance on one club is one row. An appearance is not evidence of roster rights or current availability.

* Check game and participant identifiers, date, season, sides, park, competition and game number. Require unique player records per side, nine original slots with consecutive sequences, and contiguous pitching order starting at one agreeing with `p_gs`. Every pitcher must occur among participants. Check nonnegative counts and reconcile each side’s final runs with its batting runs.
* Use only unique, bidirectional pairs of nonempty Retro and positive integer MLBAM keys in the selected register. Missing or conflicting IDs stay null, even in a linked game. A link is not evidence that every participant was observed by Statcast.
* Reconcile the designated home side before matching (`htbf=true` means the listed host batted first). Preserve raw club codes and score orientation. Normalize to observed Savant codes, including `ARI` → `AZ` and historic `OAK` → `ATH` in these inputs. Map regular and regular-season tiebreaker `playoff` games to `R`, wildcard to `F`, division series to `D`, LCS to `L`, World Series to `W`.
* Require consistent date, competition and home/away pair across the observed `game_pk`, with both derived team columns consistent with each half. Rank decisions by inning, PA and pitch number within each half designation. Require one unambiguous earliest decision per side in inning one, pitch number one, PA one for the top and a later PA for the bottom. **Both** distinct observed arms must match the corresponding registered starting pitchers. Accept only a unique match in both directions. This disambiguates doubleheaders without sorting game IDs, guessing from scores or using names. Partial observations can remain unlinked. Never discard the native record because a bridge failed.

## Columns (32)

`?` indicates nullable. Totals are Retrosheet credits, not reconstructions from pitch observations.

| Columns | SQL type | Meaning |
| --- | --- | --- |
| `gid`, `game_date`, `game_type`, `game_pk` | VARCHAR, DATE, VARCHAR, BIGINT? | Native game key, game date, competition code and optional observed MLB game key |
| `game_number`, `park_code` | SMALLINT, VARCHAR | Native 0 for unnumbered, 1/2 for numbered games; actual site code |
| `team`, `opponent`, `retro_team`, `retro_opponent` | VARCHAR | Savant-compatible pair, then native pair |
| `is_home`, `runs`, `against` | BOOLEAN, SMALLINT, SMALLINT | Designated home flag and final runs for/against this side |
| `retro_id`, `player_id` | VARCHAR, BIGINT? | Native player key and optional MLBAM key |
| `lineup_slot`, `lineup_order` | SMALLINT? | Batting slot 1–9; sequence within slot (1 original, >1 replacement) |
| `is_pinch_hitter`, `is_pinch_runner`, `is_dh` | BOOLEAN | Recorded PH, PR and DH indicators, not substitution timestamps |
| `pa`, `ab`, `hits`, `home_runs`, `rbi`, `batting_strikeouts` | SMALLINT | Batting PA, at-bats, hits, HR, runs batted in, K |
| `pitcher_order`, `is_starter` | SMALLINT?, BOOLEAN | Pitching entry sequence; true only for starting **pitcher** |
| `outs`, `strikeouts`, `earned_runs`, `batters_faced` | SMALLINT? | Credited pitching outs, K, ER and BF; null for non-pitchers |

Reduce to one row per `(gid, team)` before summing results. For relief use `pitcher_order > 1`, not merely `NOT is_starter`. Zero outs is a real pitching line; divide total outs by three for innings. Restrict to the intended role when comparing with observed appearances, joining by non-null `game_pk`, `team`, `player_id`; never multiply these credits by pitch rows. Report unmatched coverage separately.

## Verification snapshot

The twelve checked archives yielded **825,632** unique participant rows across **28,102** games (241,421 pitching lines, 56,204 starts). The three overlapping ZIP digests agreed with the packaged projection inputs. The initially cached register left 6,877 participant rows unmapped in 2026. The final build used the [Chadwick Baseball Bureau Persons Register, revision 836c6e8](https://github.com/chadwickbureau/register/tree/836c6e8ad3904d175a6efa858eccc54a59bb8b53) under [ODC-By 1.0](https://opendatacommons.org/licenses/by/1-0/), not a union of register editions. The register is a delayed public extract, not a current roster. The independent optional name lookup is limited to IDs observed in the pitch edition.

| Seasons | Participants | Games | Linked games | Numbered games linked | Unmapped participants |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2015–2025 | 752,052 | 25,633 | 25,633 | 830 / 830 | 0 |
| 2026 | 73,580 | 2,469 | 2,255 | 42 / 50 | 0 |
| Total | 825,632 | 28,102 | 27,888 | 872 / 880 | 0 |

In 2026 the pitch inputs ended September 14, while Daily Logs extended through October 28. All 214 unmatched games came later: 174 regular-season games September 15–27 and 40 postseason games. Do not treat the linked subset as a full season. Independent checks against the pitch-derived games and appearances found no linked side/date/type conflicts or first-arm mismatches in 55,776 linked starts. Six linked team results differed from the last observed pitch scores; the latter are not certified finals. Coverage belongs to these inputs, not a permanent guarantee.

Run `python -m pytest -q tests/test_foundation_logs.py` for synthetic doubleheaders, reversed sides, nullable links, identity collisions, incomplete/tied evidence, damaged records and provenance checks. No private data are required for the tests.
