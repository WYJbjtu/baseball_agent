# Visual product foundation · V2

> Historical report for the first visual release. For subsequent live integration, roster coverage, and verification see [Dynamic visual answers](../visual/VERIFICATION.md). Counts and gallery-only boundaries below describe the earlier revision.

**Baseline:** `0e38a4c` → **implementation:** `e53fffce3d02553c6914030608e571aea120ad8d`. [Publication and revision mapping](../PUBLICATION.md) · [setup](../DEVELOPER_SETUP.md) · [presentation contract](../visual/PRESENTATION.md).

## What shipped

A navy and paper editorial desk with an original ballpark engraving, local Newsreader/Source Sans/Barlow fonts, condensed statistical numerals, a tab-local turn index, sticky follow-up composer, progress and draft views, and expandable methods, sources, accounting and Research inspector. The renderer creates inert text and allowlisted DOM/SVG, not model HTML. The live NDJSON, Finish now, cancellation, cookie/thread and artifact boundaries are unchanged. No new role, Semantic Interpreter, provider permission, model allocation, ingestion, planning or finalization change.

| Capability | Status |
|---|---|
| Simple prose, Markdown subset, comparison tables, retained PNG near its citation, paged method and results | Live desk |
| Scoped player, comparison and compact ranked cards; pitch-type usage bars | Native published observations, including exact lookup where applicable. No values extracted from prose. |
| Historical comparisons, trends, team/park panels, relay, baserunning, pitch sequence and measured location grid | Working library fixtures, not automatically chosen by the cognitive roles |
| Dynamic placement, arbitrary analytical table mappings, spray overlays from live tracking | Future integration; requires admitted references, scope, units, denominators and coordinate calibration |

## Data and limits

- [Portrait register and update](../visual/PORTRAITS.md): 117 reviewed CC BY or CC BY-SA derivatives; 41/44 Wiki identities; 92/2,563 unique archive pitchers in 2015–23, including all 50 highest by retained rows. This is **not** full historical or roster coverage. Missing images use an anonymous silhouette. Uniforms aren't affiliation evidence.
- [Atlas and update](../visual/PARKS.md): 30/30 home venues on 2025-09-28, 148/150 reference distances. Tampa’s two missing gaps stay unknown. Headings are approximate; walls, foul territory and seating are schematic. Prior Oakland/Tampa venues are identity notes, not archived drawings. Positions and motion are illustrative. The measured 3×3 grid instead counts 598 in-window pitch centers using a fixed window, not an umpire zone.
- Local JSON/SVG/WebP and font files are packaged separately from results. See [licenses, upstream sources and examples](../../ATTRIBUTION.md). Refresh measured examples only with a permitted archive via `python -m tools.prepare_visual_examples`, then recheck authored fixture commentary. Normal rendering needs no remote assets.

## Verification

`./start-local` opened the real loopback desk; **Exact lookup** returned Logan Webb’s 2022 regular-season sinker at **91.82 mph, n=969**. `./start-local --archive-only` and credential-free `./start-local --gallery` also ran. The latter exposed no `/api` handlers. The packaged wheel included all UI assets. The offline Wiki build audited 6,806 active records. No paid live inference or new formal model evaluation.

Chromium 153 at 320, 390, 768 and 1400 pixels: inspected English/Chinese, long copy and tables, portrait failures, all 30 distinct field paths, diagram overlays, trend and player layouts. `python -m tools.visual_smoke` uses a real browser and the actual ASGI stream with an **offline test worker** for draft replacement, Finish now, thread reuse, cancellation, PNG/method retrieval and reset. Inspection prompted clearer relay arrows and labels, a horizontal single-stat layout, shorter opening copy, more breathing room in display type and a smaller phone composer. Desktop and narrow-screen screenshots below use the shipped renderer, not design mockups.

Locked-environment regression: **665 Python tests passed** and **4 Node tests passed**. The first locked run exhausted the temporary RAM disk in five SQLite fixtures; repeating with a disk-backed `TMPDIR` passed without changing the application. Portrait integrity, per-image rights metadata, dimensional landmarks, template frames, scoped denominators, no-API preview and loopback/CSP restrictions have offline checks.

## Release boundary

The original history includes diagnostic traces and machine-specific material. The public source is an independent root, not the development branch: all implementation and tests, selected engineering and Wiki documentation, the attributed images and projections, and clean fixture/lookup captures. No private logs, operator databases or historical screenshot bundles. See [export and sync](../PUBLICATION.md).

[Desk](../screenshots/desk.png) · [Mobile](../screenshots/desk-narrow.png) · [Actual lookup](../screenshots/lookup.png) · [Player comparison](../screenshots/players.png) · [Fenway](../screenshots/parks.png) · [Tactics](../screenshots/tactics.png) · [Bilingual report](../screenshots/answer.png) · [Mobile report](../screenshots/answer-narrow.png) · [Synthetic stream & fallback](../screenshots/stream-narrow.png)
