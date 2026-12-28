# Authorized Savant defense imports

**Review date 2026-12-28. No advanced Statcast leaderboard data are installed.** The local foundation and pybaseball cache inventory yielded no qualifying OAA, FRV, arm, framing, blocking or catcher throwing export. The current collector-free path supports offline review, normalization and optional attachment to a new edition. Tests use invented column labels and data. No current CSV headers or player values have been validated against a live export.

## Permission and source review

The [MLB terms](https://www.mlb.com/official-information/terms-of-use) reviewed here show March 11, 2025 as the last update. Section 1 prohibits automated collection and limits copying, derivative use, distribution and display, with a narrow personal-use exception. We inspected official descriptions and the visible CSV controls. We did not request a CSV or use a script to fetch MLB data. A download control and the existing pitch archive arrangement do not establish permission for new product or processor uses.

The operator needs a legitimately supplied CSV for **each desired leaderboard scope**, its acquisition time with offset, verified coverage cutoff, season, competition, qualifier, position split, player field, exact column and unit mapping, a record of applicable rights and an independent source review. Confirm permission to retain and normalize the exports locally before staging. To include a bundle in a serving edition the rights must also cover use of the resulting measurements, including individual player-season statistics where applicable, through both existing DeepSeek and shared research processing (DeepSeek and OpenAI), operator display and retained analyses. Review any additional conditions with the provider before enabling use. Existing product processing controls still apply. The restricted common policy cannot use this relation. No redistribution permission is inferred.

## What the boards measure

Each linked board has a CSV control. Supported years below are import bounds through 2026, subject to what the reviewed export actually contains. Missing cells, players, components and years never imply zero. Check minimums, position filters, version changes and the end date of each comparison.

| Board and source | Cumulative fields in this importer | Workload if supplied and interpretation |
|---|---|---|
| [oaa](https://baseballsavant.mlb.com/leaderboard/outs_above_average), from 2016 | `oaa` in outs above average | `fielding_attempts`. Range credit depends on play difficulty. Outfield and infield models differ. The [MLB definition](https://www.mlb.com/glossary/statcast/outs-above-average) describes the later infield expansion and gives retrospective examples. Verify actual splits for older seasons. Tracking roles may differ from official assignments. |
| [frv](https://baseballsavant.mlb.com/leaderboard/fielding-run-value), from 2018 | `frv` total and any available `range_runs`, `arm_runs`, `double_play_runs`, `receiving_runs`, `framing_runs`, `blocking_runs`, `throwing_runs` | `defensive_outs` or explicit `baseball_innings`. Runs saved relative to average. The board dates most components to 2016 and blocking to 2018. The [MLB glossary](https://www.mlb.com/glossary/statcast/fielding-run-value) gives 2018 as the start of the combined board. We use the latter bound. [First-base receiving](https://baseballsavant.mlb.com/leaderboard/first-base-scoops-receiving) has a separate year selection beginning in 2021. Verify each component independently. |
| [arm](https://baseballsavant.mlb.com/leaderboard/baserunning?type=Fld), from 2016 | `arm_runs` | `extra_base_opportunities`. Fielder view, all situations. Includes deterrence of extra bases on batted balls. Excludes steal attempts. Throw speed alone cannot establish this value. |
| [framing](https://baseballsavant.mlb.com/leaderboard/catcher-framing), from 2018 | `framing_runs` | `takes` or `shadow_takes` as documented for the selected column. Adjusted receiving value on called pitches. The 2015–17 archived model is outside this contract. |
| [blocking](https://baseballsavant.mlb.com/leaderboard/catcher-blocking), from 2018 | `blocks_above_average`, `blocking_runs` | `blocking_chances`. Difficulty-adjusted WP/PB prevention. Exclude per-game figures. |
| [throwing_all, throwing_2b, throwing_3b](https://baseballsavant.mlb.com/leaderboard/catcher-throwing), from 2016 | `cs_above_average`, `throwing_runs` | `steal_attempts`. Caught stealings above expectation given opportunities. Preserve the target-base filter. |

Use one player or fielder view per file, one regular season from its start, all clubs combined, one row per MLBAM ID, all situations and no monthly, team, batter, pitcher or other splits. Use `ALL` for all-position totals. For OAA or FRV, use a single verified position split (`1B`, `2B`, `3B`, `SS`, `LF`, `CF`, `RF`, plus `C` for FRV) per file. A primary position label on a total cannot establish a split. Catcher boards require `C`, arm requires `ALL`. Use `qualified`, `all` or `min_N` with the actual integer N. Record exact filter details in the private review.

## Staging

Put each original UTF-8 CSV beside a private JSON manifest. The following illustration deliberately lacks grants. Replace example labels with verified headers from the actual export, pin its SHA-256 using `sha256sum`, and set the applicable flags only after authorization. The source field is the canonical board URL linked above. Use a single bundle for all approved seasons and scopes.

```json
{
  "version": 1,
  "rights_reference": "",
  "review_reference": "",
  "local_import_authorized": false,
  "research_and_existing_authorized": false,
  "exports": [{
    "file": "range.csv",
    "sha256": "<64 lower-case hex digits>",
    "source": "https://baseballsavant.mlb.com/leaderboard/outs_above_average",
    "acquired": "2025-01-15T13:00:00Z",
    "through_date": "2024-09-30",
    "season": 2024,
    "game_type": "R",
    "position": "CF",
    "qualifier": "qualified",
    "board": "oaa",
    "columns": {
      "player_id": "athlete",
      "season": "yr",
      "oaa": "range",
      "opportunities": "plays"
    },
    "opportunity_unit": "fielding_attempts"
  }]
}
```

Map the native year column when present. Omit both the opportunity column mapping and unit if absent. The optional `summary_rows` array identifies independently reviewed non-player totals by one-based CSV record number after the header, excluding blank lines, only when the MLBAM cell is empty. The importer rejects duplicate headers, unknown mappings, duplicate IDs within a scope, unsupported units and malformed numbers. Blank numeric fields become NULL. Baseball innings notation such as 8.2 means 26 outs only under `baseball_innings`. No conversion of rates to totals or estimates to official metrics occurs. Keep unsupported formats for further review.

```bash
umask 077
python -m ballagent.savant_defense import --manifest "$MANIFEST" --out "$NEW_BUNDLE"
python -m ballagent.savant_defense verify "$NEW_BUNDLE"
# Only after source checks and explicit approval for both processing policies
python -m ballagent.foundation_fielding --base "$SEVEN_RELATION_BASE" \
  --archives "$DAILY_LOG_ZIPS" --savant "$NEW_BUNDLE" --out "$NEW_EDITION"
python -m ballagent.foundation verify "$NEW_EDITION" --archives "$DAILY_LOG_ZIPS"
```

Use new destinations. The bundle keeps the original files by content hash, exact manifest, derived Parquets and a seal over the manifest including input hashes. Verification reprojects the original cells. The edition builder checks processor authorization before stamping reviewed rows. It copies no raw exports or review references into the serving edition. Checksums detect changes, while source authenticity, units, rights, scope, missing rows and independent comparison remain operator review responsibilities. Check IDs against the selected local season and investigate unmatched IDs without guessing from names. Verify full coverage and totals against the source before activating a new edition. Preserve the previous configuration for rollback.

## Research scope

The optional `savant_defense` key is `season, game_type, player_id, position, board, metric`. Query observed coverage first. In individual comparisons select one board, metric and split, and reduce the other relation to the same player-season and competition across clubs before joining. Never add component runs to total FRV or combine all-position results with position splits. Board workloads repeat across metrics. The same contribution may also appear on another board. Higher values indicate better defense relative to average. Use only like units, cutoffs and qualifiers.

```sql
SELECT season, game_type, position, board, metric, unit, through_date,
       qualifier, opportunity_unit, count(*) AS lines,
       count(value) AS measured, count(opportunities) AS with_exposure
FROM savant_defense
GROUP BY season, game_type, position, board, metric, unit, through_date,
         qualifier, opportunity_unit
```
