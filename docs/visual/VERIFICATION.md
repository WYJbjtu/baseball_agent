# Dynamic visual answers · verification and limitations

**2026-12-22 UTC.** This is a capability check, not a new model benchmark or a claim that every phrasing yields a diagram. [How selections work](PRESENTATION.md) · [Chart definitions](SPATIAL.md) · [Portrait census](PORTRAITS.md) · [Credits](../../ATTRIBUTION.md).

This page describes the earlier release at `5f94ba6`. See the [follow-up review](DELIVERY.md) for guarded **live PostgreSQL** checks, comparison pagination, tactical framing, inspector changes and current limitations. The older images and offline test counts below are historical, not new runs.

## What ran

Chromium 153 drove the real loopback desk at **1,340 and 390 CSS pixels**. Ordinary natural-language questions went through the normal Send control, NDJSON stream, configured model roles and terminal renderer, **not** the gallery, exact lookup, a mocked worker or preselected layouts. The local seasonal Wiki and operator-held 2015–23 Parquet archive were available. PostgreSQL, live web acquisition and chat-native research were disabled for this check. Planner and Web Research retained the local Pro allocation; Orchestrator, Analytics, Judge and Composer retained Flash. No new provider or role. Model calls use the normal accounting policy.

The driver observed draft and terminal callbacks without substituting responses, opened the matching request’s authorized result handles, checked page width and inspected component captures. No visible `:::visuals` control text or page-level horizontal overflow was observed in the successful examples below. Tables and wide trends may scroll **inside** their containers. The linked images are cropped browser captures of the visual components only. No user histories, raw streams, receipts, session IDs, private SQL tables, player directories or original photos are included. Captures span iterations; later typography, metric labels and selection guidance may differ.

| Live task | Result and check |
|---|---|
| Explain a walk-off in a sentence | Plain answer, no chart. |
| Explain hypothetical targets for two fastballs and a changeup | [Numbered zone and legend](../screenshots/live-targets.png). Illustrative, no measured flight. |
| Teach a Fenway cutoff with a runner scoring from first | One turn selected a [dated park profile](../screenshots/live-park.png), a [relay and route](../screenshots/live-relay.png) ([phone](../screenshots/live-relay-narrow.png)) and a second decision board after a later paragraph. No actual play or player positions claimed. |
| Compare Cole and Ohtani in Chinese, 2022 regular-season four-seamers | [Cards](../screenshots/live-players.png) · [phone](../screenshots/live-players-narrow.png). Cole: 97.77 mph / 2,428.2 rpm, both n=1,695. Ohtani: 97.27 mph (717), 2,217.5 rpm (713). Actual native non-null counts, not assumed identical. Images credited separately from season labels. |
| Compare Scherzer’s 2020–22 four-seam samples | [Multi-year compact cards](../screenshots/live-trade.png). WSH, WSH + LAD, NYM. Washington and New York photos around an anonymous mixed-year card, not a claim that the full-season samples belong to one club. |
| Identify the three highest 2022 regular-season four-seam means, minimum 1,000 measured | [Ranked cards](../screenshots/live-rank.png). Native dense ranks and counts: Greene 1,185, Strider 1,525, Cole 1,695. No inferred ordering from a truncated preview. Two silhouettes where appropriate photos were unavailable. |
| Explain Cole’s repertoire and compare velocity over years | [Usage bars](../screenshots/live-mix.png) retain even the three sinkers; 1,695 of 3,274 pitches were four-seamers. A separate 2019–22 trend used n=1,733, 632, 1,400, 1,695. [Two-season trend](../screenshots/live-trend.png) illustrates years with a gap, not measurements for missing years. |
| Compare Snell’s 2022 regular-season FF and SL to right-handed batters | [Fixed-zone grids](../screenshots/live-heat.png). 473/1,053 and 169/456 inside. 580 and 287 outside. Modal in-zone cells: middle right 94 and bottom left 37, respectively. Common maximum cell share 8.93%. |
| Compare Cole sliders by batter side, 2022 regular season | [Fixed-zone densities](../screenshots/live-density.png). Left 52/158 inside, 45 beyond plot; right 198/581 inside, 148 beyond plot. One scale, not each panel at its own maximum. |
| Locate Ohtani sweepers against left-handed batters, 2023 regular season | [Personalized binned scatter](../screenshots/live-scatter-narrow.png). 140/298 inside (47.0%), 241 in display window, 57 located beyond it. Dots represent **bins**, not one per pitch. |
| Load a reviewed but uncached photo on demand | Before adding John Lackey’s 2016 Cubs derivative to the bundle, installed only reviewed pins in a private lazy overlay. A real card request triggered a separate image GET. The resulting 240 × 240 WebP digest matched its pin, the cache and a subsequent GET. `resolve` then reported a cache hit. The turn itself was partial: the measured four-seam mean was available, not a full official pitcher line. |

### Independent numerical checks

Read-only DuckDB selections over the source partitions used player ID, regular-season game type, pitch classification and batter side. For all **five** spatial groups above, an independent calculation in Python checked finite values and applicable bounds, then used `floor(3u)`, `2−floor(3v)` inside the zone and `floor(6u)+3`, `6−floor(6v)` in the wider window. All 9 cell counts, all 108 density bins, located and observed counts matched the rendered record for every group. `u` and `v` are defined in [SPATIAL.md](SPATIAL.md). A separate grouped source read confirmed both speed and spin means and their different sample counts for Cole/Ohtani. The archive itself has retention filters: these are not claims of official completeness. PostgreSQL compilation was syntax-checked, **not live-tested**.

## What failed or remains limited

- An initial Fenway prompt produced no usable view; another used a zone for a field explanation. A generic relay with an empty extra legend property was rejected. More explicit coordinate frames, named anchors, a base-route primitive, bounded legend handling and visible arrowheads improved later results. A Giants/Oracle request still produced only prose with a verification gap. Model-chosen tactics, overlap and wording are not mechanically certified; one earlier runner path crossed itself. A board depicts a possible coaching choice, not verified tracking or a guaranteed correct instruction.
- A request for a personalized scatter originally returned only a separately computed zone count, **not** a native distribution. It did not have the same result as the checked personal-frame query. No coordinates were invented to fill the gap. A later request selected the native histogram. An early heatmap was numerically correct but accompanying prose confused array positions and inside/outside counts. Named server-side group summaries, modal cells and exclusions replaced positional arrays in the normal Composer preview. The corrected outputs above were checked against the source.
- An early comparison used 717 pitch rows for Ohtani spin. Only 713 were measured. The revised SQL binding traces matching counts, and verified values replace an incompatible suggested sample. An initial multi-season request produced endpoint cards without a trend. One later comparison produced no cards and another selected a trend instead of the requested cards. The editor now favors the requested component when available; it is still discretionary. Some answers duplicate a visual with a Markdown table. There is no guaranteed visual or fixed answer layout.
- No live trajectory source, real defender tracking, surveyed park geometry, automatic unreviewed photo discovery or complete historical/active portrait coverage. The photo selection tests cover PIT/HOU/NYY, LAA/LAD, BOS and explicitly scoped versus mixed WSH/LAD. Do not read photo dates as sample dates. See [dated coverage, acquisition attempts and remaining gaps](PORTRAITS.md).

## Repeatable offline checks

Development checkout: **713 Python tests passed**, **4 Node tests passed**, JavaScript syntax checks, the 30-venue catalog check and the Chromium smoke test passed. Verified all 892 image digests, decodes, dimensions and the 117 preserved original derivative records. Use the [developer setup](../DEVELOPER_SETUP.md), a private disk-backed `TMPDIR` with several GB free, and leave port 8765 available for the smoke test.

```sh
env -u DEEPSEEK_API_KEY -u POSTGRES_PASSWORD -u BASEBALL_WEB_ENABLED BASEBALL_PG_ENABLED=0 python -m pytest -q
node --test tests/client.test.cjs
for f in ballagent/ui/*.js; do node --check "$f"; done
python -m tools.prepare_parks --check
python tools/prepare_portraits.py coverage
python -m tools.visual_smoke --chromium /absolute/path/to/chrome
```

The smoke test deliberately uses an **offline worker**, separately from the live checks above. It exercises draft replacement, Finish Now, inspection, PNGs, follow-up context, cancellation, reset, stale-plan rejection, placement, CJK, all 30 distinct park plans, missing images, club resolution and gallery navigation at 320/390/768/1,400 pixels. The Python suite covers schema rejection, optional failures, request/citation isolation, private-copy protection, streaming/accounting, SQL bindings, native spatial aggregates, roster integrity, overlay safety and restoration. To check live behavior separately with billing authorization, start the configured local desk, ask the tasks above conversationally, inspect the actual method and counts, and compare the final graphic to its own cited table. Never substitute a gallery screenshot for a live result.
