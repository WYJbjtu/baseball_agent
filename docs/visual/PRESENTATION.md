# Desk presentation contract · v1

The cognitive runtime does **not** emit a layout or run UI code. The desk reads the existing terminal response, and a small adapter creates component specifications in the browser. The offline gallery calls the same renderer with a separate map of example results. No model calls, new roles, history endpoint, or mutation of `Run`, assessment or conversation memory are involved.

## Wire boundary

- `POST /api/ask` takes `{question, thread}`; `thread` is null initially. Match the cookie, exact numeric loopback Host, same origin, JSON content type and `X-Baseball-Desk: 1`. Request `Accept: application/x-ndjson`. `start` supplies `thread` and `request`; `progress`, `sample` and `draft` are nonfinal. A draft is a replacement snapshot, not a token delta. Only a matching `terminal.result` becomes the answer. `POST /api/finish` sends that same pair; **keep reading** the original stream. Cancel aborts it. Threads expire after 15 minutes idle or restart. The browser index is only DOM navigation, not durable history.
- Terminal `answer` is inert prose plus a small Markdown subset. `citations` provides eligible HTTPS links with local/provider/original distinctions. `observations` is the server's published `Observation.native()` projection, **not** all computations. `analysis_tables` names retained `tN` and figure handles. `/api/artifact` resolves `(cookie, thread, request, ref, offset)` or `format=png` on demand. Inline PNGs are attached near a matching citation, deduplicated by digest. Expired or wrong-session handles do not expand access. Execution, resource detail and the Research inspector remain disclosures, not evidence.
- Model-free `/api/lookup` uses the same observation adapter. `/api/rank` already emits compatible records, but has no separate gallery-to-live dispatch. There is no endpoint accepting browser-authored observations, HTML, arbitrary formulas, dynamic URLs, SVG paths or model code.

## Render, then bind

`await Scorebook.load()` reads the allowlisted same-origin catalogs once per page. `Scorebook.render(spec, records)` returns a DOM node; it does not attach to the document or issue queries. The following runs on an open gallery page using its small aggregate examples:

```js
const rows = await Scorebook.read('fixtures');
const view = Scorebook.render({v:1, kind:'players', refs:['fried','snell'],
                              metrics:['pitch_speed','usage_pct']}, rows);
```

| Kind | Spec and data | Shipping use |
|---|---|---|
| `players` | `refs` (1–10 keys), optional `compact`, optional ordered `metrics` subset. Each row selects its own measurements by default. `rank` adds a position. Repeated MLBAM IDs with different scopes compare seasons. | **Live**: 1–6 eligible observations; compact beyond two. Missing or larger sets keep the underlying answer/evidence. Expanded, ranked and multiple-period fixtures. |
| `mix` | Single reference with pitch-only `breakdown` of `{pitch,rows,usage_pct}`; bars show all scoped rows including unclassified, not only non-null speeds. | **Live** for compatible grouped observations; skipped for multi-dimensional or non-pitch groupings. Also in the gallery. |
| `trend` | Ordered references to the same player, period and filter, different years; `metric` selects a common finite value. Point labels and sample sizes, vertical scale spanning observed values. | Gallery; no inference from arbitrary SQL columns. |
| `park` | `team` and `venue` are numeric catalog IDs, verified against the club association. Dated team, field, dimensions, site and notes. | Atlas, 2025 reference. |
| `board` | `view: 'field'` or `'zone'`, optional field `venue`, `mode`, `title`, optional `text`, `legend: [{ink,label}]`, `marks` **or** a measured `ref`. | Gallery only, including one measured aggregate grid. No inferred real positions or movement. |

A **record** for a player has `player` (positive MLBAM ID), display `name`, `role`, `year`, `period`, `filters`, `source`, `metrics: {key:{value,n}}`, optional `note`, `rank`, `breakdown`. Values are finite numbers or explicit null (dash, not zero). Supported keys/units are in `visuals.js`: observed event counts, `pitch_rows`, `pitch_speed`, `pitch_spin`, `exit_velocity`, `usage_pct`. Each metric's `n` is independent; usage uses the scoped pitch population, speed/spin use their measured samples. Live records derive these from `scope`, `player_id`, `samples`, `value`, `source` and, if present, `ranking.position` and `breakdown`. The browser uses array offsets only **within this terminal projection**. They are not `rN` and cannot be reused across requests. Do not parse figures out of a narrative or pass model-written numbers as artifacts.

**Assets** stay separate. Portraits are selected only by MLBAM ID and a local content-addressed filename. Absent or failed images use an anonymous illustration. The pre-existing Wiki's `players.json` supplies names and `affiliations.json` supplies dated context, with five additional 2022 entries in `season-clubs.json`. No club is displayed on ambiguous spans. A club is a season annotation, not a team filter on the sample, and photo uniforms are not evidence. `parks.json` has the dated franchise/team and venue links, not a live team feed. See [portraits](PORTRAITS.md) and [parks](PARKS.md).

## Spatial vocabulary

`templates.json` defines field, bases, illustrative positions, zone, marks and fixed palette. `boards.js` draws the base first and a separate annotation layer. +x is toward first base/right field; +y toward center; feet from home. Pitch locations use the catcher's view, normalized from bottom-left `(0,0)` through top-right `(1,1)`. A 3×3 `heat` array runs **top row first, left to right**. The measured example uses pitch centers, not personalized zones, calls or paths. Counts are for half-open bounds −17/24 ≤ x < 17/24 ft, 1.5 ≤ z < 3.5 ft.

```js
const teach = {v:1, kind:'board', view:'field', venue:3, mode:'illustrative',
  title:'Relay option', marks:[
    {type:'marker', at:[-55,143], label:'SS', ink:'navy'},
    {type:'arrow', points:[[-64,158],[-92,217]], ink:'brick'}
  ], legend:[{ink:'brick',label:'Possible coverage'}]};
const heat = {v:1, kind:'board', view:'zone', mode:'measured',
              title:'Four-seam pitch centers', ref:'snellZone'};
```

`schematic` has an empty `marks` list. `illustrative` supports `marker`, `point` and `label` (`at`); `area`, `line`, `arrow` and `cloud` (`points`); and `heat` (`cells`). `ink` is one of navy, brick, gold, blue. A `measured` spec cannot supply marks. It resolves a **separate input record** with matching view/venue, source and point/cloud/heat marks only. It cannot supply a measured trajectory, tactical arrow or quote. Runtime checks bound counts, dimensions, finite coordinates, links and labels; fail closed to an unavailable note or the original answer. The fixture adapter is trusted code, not an external protocol or permission for a model to create the record map. The renderer builds elements, attributes and text; it never evaluates content. CSP disallows script injection, remote assets and inline handlers.

## Next integration boundary

A future selector would need request-scoped validated **references**, not model-produced result bodies: stable publication IDs for observations, admitted `tN` column/unit/denominator mappings, direction and comparison baselines, dates, coordinate frame and calibration, explicit measured vs illustrative status, permitted captions and placement anchors. Verify filtered/tied groups, multi-club seasons and source authority server-side. Do not send local-only artifacts, private directories or portraits back to the processor. Preserve plain responses and the existing Figure/Context lifetimes. No automatic chart choice, Semantic Interpreter, role-policy or research lifecycle changes in v1.
