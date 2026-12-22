# Plate locations · native distribution artifacts

This is an optional aggregate in Analytics’ existing `execute_sql` path, not a chart computed from answer text, a second query engine or a public query endpoint. Analytics chooses the population and splits. Composer may reference a delivered table but cannot send points, counts, labels or scales for a measured plot. See [presentation](PRESENTATION.md).

## Request and review

For example, this Analytics action compares two classifications by recorded batting side, across all pitchers in the selected regular-season partition:

```json
{"tool":"execute_sql","source":"auto","years":[2022],"zone":"fixed","sql":"SELECT pitch_type, stand FROM pitches WHERE game_type='R' AND pitch_type IN ('FF','SL')"}
```

- `zone` is `fixed` or `personal`. Omit it for ordinary SQL. The two modes have independent request-cache entries. A missing field is an error; there is no implicit conversion to the other zone.
- Select up to six dimensions: `pitcher`, `batter`, `pitch_type`, `game_type`, `stand`, `p_throws`, `balls`, `strikes`, `inning`, available `pitching_team` / `batting_team`, or `EXTRACT(YEAR FROM game_date) AS season`. Use `COUNT(*)` alone for one group. Grouping by all selected dimensions is implicit; matching explicit `GROUP BY` and `COUNT(*)` are accepted. **Include season to split by year**, otherwise selected years on that engine are pooled. Different engines retain separate results. No row is manufactured for an absent group.
- Optional `WHERE` supports a conjunction of `=` or `IN` (1–12 simple literals each) on dimensions except season, plus `game_date`. Filter years with `years`. Resolve IDs as usual. `balls` and `strikes` are the **pre-pitch** count. Do not restrict to measured pitches yourself. The full filtered population is needed for coverage. No joins, nested queries, calculated grouping keys, coordinates, custom bin expressions or `LIMIT`.
- `spatial.prepare` reduces the checked syntax to a categorical `COUNT(*)` query. That query receives normal SQL, identity, privacy and source checks. The server extends the aggregate with a fixed SQL histogram. PostgreSQL first counts by group and tile (including NULL for invalid and −1 for outside the window). Its 108 filtered projections operate on those counts, not every pitch. The normal read-only, plan-cost and execution guards remain in force. DuckDB retains the direct histogram. Only counts and the permitted group keys come back. Existing engine guards, result-size limits, `tN` registration, assessment, retention and artifact inspection apply. `version.spatial` records scope and frame; `code` retains the grouping request and the local inspector can show the executed SQL. No raw coordinates, plots of individual pitches or local-only extracts become publishable. Other SQL and Python may use these aggregates, but cannot mint spatial authority by copying the schema. For dependent SQL select scalar columns rather than the array.

## Reading a panel

`n` counts observed pitch rows, **not** plate appearances or certified complete totals. `located` counts rows with finite `plate_x` and `plate_z`; personal mode additionally requires finite `sz_top > sz_bot`. `n − located` is excluded from all location shares. Record-level estimates of the zone are not the rulebook strike decision. Every interval is lower-inclusive and upper-exclusive. Coordinates describe the ball center at the plate, **not** a physical trajectory, intent or umpire call.

| Axis | Definition |
|---|---|
| Horizontal | Catcher view, positive right. Reference width 17 inches, `−17/24 ≤ plate_x < 17/24` ft. Normalized `u = 0.5 + plate_x × 12/17`. |
| Vertical · fixed | Positive up. Reference `1.5 ≤ plate_z < 3.5` ft. `v = (plate_z − 1.5)/2`. |
| Vertical · personal | Normalize each pitch separately: `v = (plate_z − sz_bot)/(sz_top − sz_bot)`. Only relative heights are comparable within these panels, not absolute feet. |

- For MLB Statcast, **through 2025** the measurement plane was at the front of the plate; **from 2026** it is at the middle. Statcast also changed how zone boundaries are defined. Personal normalization doesn't move a measurement back to the earlier plane. Prefer splitting seasons. The caption uses the grouped season or, if pooled, the enforced year scope and flags mixed planes. A fixed reference is not an ABS ruling. See [Savant field definitions](https://baseballsavant.mlb.com/csv-docs) and [2026 changes](https://baseballsavant.mlb.com/changelog/2026-02-19-new-strike-zone-images).
- `stand` is recorded **batting side**, not the pitcher's `p_throws`, nor a permanent handedness classification. A split on one must not silently filter the other. The axes mark reference-box edges and midpoint (x in inches, z in feet or % of the recorded zone height), not the edges of the wider plot.
- `cell1`…`cell9` are a 3×3 grid over `[0,1) × [0,1)`, **top row first, left to right**. `inside` is their sum. Each cell combines four bins from the same density histogram.
- `density` is 108 integer counts, 12 columns × 9 rows in the same order. Bins are 1/6 of a zone width and height, covering `−1/2 ≤ u < 3/2`, `−1/3 ≤ v < 7/6`. Their centers are `((column − 2.5)/6, (6.5 − row)/6)` with zero-based indices. `window` is their sum. The binned scatter uses bin centers, **not** actual individual positions; no jitter or smoothing. `located − window` stays in the denominator and is not clamped to an edge.
- `spatial.summaries(tab)` gives synthesis a compact check of the same registered rows without the 108-bin array. `outside = located − inside`, **not** the number off the plot. The nine-cell modal count is the count **per** tied maximum cell, not the sum of ties; empty grids have no mode. Percentages use `100 × count / located`, unrounded, or null for a zero denominator. This does not establish a mode outside the zone, a most frequent trajectory or a causal explanation.
- Judge and Composer receive bounded named group summaries, with row offsets for omitted groups. A complete two-group summary with positive denominators includes the higher and lower inside-share labels and an unrounded percentage-point gap (null labels for a tie). This compares shares, not counts. The cited table still contains every bin.
- A single `locations` comparison binds up to 36 panels in one zone mode, at most six per page and six components total, including any other views. One selector shares its scale **across its pages**. Separate selectors are independent. The intensity scale is shared and uses each bin's share of **all located pitches in that panel**, not its share of displayed cells or of the union of all panels. Compare sample sizes and exclusions before interpreting intensity differences. A zero denominator cannot produce a plot. No mixing fixed and personal frames in one shared-scale plot.

Run `python -m pytest -q tests/test_spatial.py` for synthetic SQL integration, frame boundaries, missing measurements, count/season/handedness splits, scope, private-data guards and reuse. No private partitions or live provider are required.
