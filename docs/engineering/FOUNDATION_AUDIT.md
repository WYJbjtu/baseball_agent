# Statcast foundation: local source audit

**The legacy stores match the located subset exactly, not the full source.** Requiring both plate coordinates removes 137,930 rows and every row of 640 games. Use that filter for location analysis, not as a prerequisite for counting events.

## Snapshot and reproduction

[Audit script](../../tools/audit_foundation.py), run independently of derived relations. From the repository root, with the analytics and PostgreSQL extras, trusted local inputs and the existing read-only reader configured:

```sh
BASEBALL_PG_ENABLED=1 python -m tools.audit_foundation --cache "$CACHE_DIR" --archive "$ARCHIVE_DIR"
```

The script reads Parquet footers directly, not a saved index. It uses DuckDB 1.5.4 in memory (two threads, 1.5 GB, no spill) and only guarded PostgreSQL `SELECT`s. Run against stationary stores: date batches use separate read transactions. Output is aggregate JSON lines: inventory, game-year summaries, then first observations and combined totals. A missing refetch counter means zero. No remote fetch or row export is needed.

Observed 5,041 nonempty, single-date slices with the same 119 field names. For each `game_date`, keep the complete file with the greatest numeric filename epoch, not the newest mtime or the union of versions. All 2,400 winners were fetched on 2026-09-16 UTC. Game dates span 2015-04-05 through 2026-09-14; 2026 is partial. Counts include all game types unless marked `R`. These are observations of the cache, not a schedule completeness check.

## What the legacy projection loses

| Game years / store | Raw games | Legacy games | Raw rows | Located rows = legacy rows | Entire games lost |
|---|---:|---:|---:|---:|---:|
| 2015–23 Parquet | 21,458 | 20,956 | 6,268,337 | 6,168,817 | 502 |
| 2024–26 PostgreSQL | 7,640 | 7,502 | 2,234,596 | 2,196,186 | 138 |
| Total | 29,098 | 28,458 | 8,502,933 | 8,365,003 | 640 |

There were no rows missing just one coordinate. After requiring non-null `plate_x` and `plate_z`, neither side had unmatched games, unequal per-game counts or surplus copies of any 26-field tuple. The comparison groups **all** retained values including nulls, maps the two PostgreSQL participant ID columns and balances multiplicities both ways. It does not depend on order or hashes. Before filtering, 375 distinct narrow tuples recur, all unlocated. `DISTINCT` on that projection would silently discard **519** separately keyed rows.

| Population | Source | Lost | Lost share |
|---|---:|---:|---:|
| All rows | 8,502,933 | 137,930 | 1.62% |
| Non-null `events` | 2,203,753 | 57,382 | 2.60% |
| Regular-season rows (`R`) | 8,099,756 | 36,912 | 0.46% |
| Regular-season non-null `events` | 2,078,948 | 9,816 | 0.47% |

Omitted rows include 33,248 `type='X'`, 1,589 `home_run`, 4,704 `walk` and 12,273 `strikeout` labels; 1,519 have release speed and 299 have exit velocity. These counts overlap. A source row need not represent a delivered pitch, and a non-null event is not an independently adjudicated plate appearance.

## Re-fetches change history

Compare each earlier slice to September on the same game dates. Within each cohort the triple `(game_pk, at_bat_number, pitch_number)` was complete and unique, and games did not span dates. Full-join on that triple; count changes to any of the other 116 fields with null-safe comparisons. `+ / −` are September-only / earlier-only keys. “Retained changed” counts matched rows located both times that changed in at least one legacy field.

| Earlier fetch (UTC, 2026) | Dates | Matched | + / − | Changed | Retained changed |
|---|---:|---:|---:|---:|---:|
| June 20 | 1,781 | 6,268,337 | 0 / 0 | 697,090 | 12,211 |
| July 30, first per date | 571 | 2,044,116 | 3 / 2 | 579,023 | 17,745 |
| July 30, second per date (overlapping subset) | 289 | 1,039,195 | 2 / 2 | 464,560 | 15,947 |

Only the first two rows are additive: 2,352 dates with earlier versions, 48 September-only. Of 8,312,453 earliest-to-latest matches, **1,276,113 (15.35%)** changed. Field counts overlap: `bat_win_exp` 897,409; `delta_run_exp` 385,461; `estimated_woba_using_speedangle` 22,703; `pitch_type` 3,636; `release_speed` 19; `events` 14. Ten gained both coordinates; none lost them. Even identical row counts do not imply interchangeable vintages. These comparisons identify differences, not which value is correct.

## Availability and unit checks

Non-null counts, not eligibility rates. A row without a swing or batted ball is not necessarily missing a measurement.

| Year | All rows | Unlocated | Spin axis | Arm angle | Bat speed | Miss distance |
|---|---:|---:|---:|---:|---:|---:|
| 2015 | 712,844 | 642 | 0 | 0 | 0 | 0 |
| 2016 | 726,275 | 102 | 715,411 | 0 | 0 | 0 |
| 2017 | 735,954 | 6,174 | 729,778 | 0 | 0 | 0 |
| 2018 | 734,567 | 6,290 | 728,277 | 0 | 0 | 0 |
| 2019 | 763,198 | 17,749 | 745,449 | 0 | 0 | 0 |
| 2020 | 280,398 | 762 | 278,309 | 208,298 | 0 | 0 |
| 2021 | 765,733 | 21,914 | 741,382 | 697,923 | 0 | 0 |
| 2022 | 775,330 | 26,485 | 744,625 | 715,496 | 0 | 0 |
| 2023 | 774,038 | 19,402 | 750,314 | 722,962 | 150,118 | 35,227 |
| 2024 | 760,249 | 17,421 | 739,509 | 718,992 | 322,911 | 74,800 |
| 2025 | 770,795 | 18,108 | 750,860 | 722,894 | 340,048 | 79,661 |
| 2026 partial | 703,552 | 2,881 | 699,659 | 657,882 | 307,819 | 70,925 |

Spin axis first appears 2016-04-03 and arm angle 2020-07-23. Bat speed, swing length, miss distance, attack angle/direction, swing path tilt and both intercept offsets first appear **2023-07-14**. Do not treat earlier nulls as zero or 2023 as a full tracking year. The [Savant CSV documentation](https://baseballsavant.mlb.com/csv-docs) also distinguishes adjusted pre-2017 release speeds from later tracking (both mph), and the 2026 move from front- to middle-of-plate coordinates and operator to ABS strike-zone bounds.

**Horizontal break discrepancy.** The documentation labels `pfx_x` in feet but both horizontal API fields in inches. For all 8,365,609 paired rows, `api_break_x_arm` equals `-pfx_x` for right-handed throwers and `pfx_x` for left-handed throwers, exactly. `api_break_x_batter_in` gives the same result using batter stance instead. For each comparison, multiplying the signed reference by 12 matches only the 23,113 zeros. In this snapshot both API fields therefore have the *numeric scale of feet*, not inches. Preserve source values; for inch displays derive signed `pfx_x × 12` explicitly. This test says nothing about vertical break or future exports.
