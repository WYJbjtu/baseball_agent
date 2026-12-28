# Baseball desk component library

Open **[the offline gallery](http://127.0.0.1:8765/gallery)** after running `./start-local --gallery` in the [web UI environment](../../README.md#start-with-the-offline-gallery). Use numeric loopback. The launcher owns port 8765. Stop the preview with Ctrl-C before starting the ordinary desk.

The default page compares the visitors and home club at Fenway. Follow the same game into **Plays** for the scoring sequence and **Research answer** for two graphics placed inside an authored explanation. Use the section links, browser history and **Back to sections** for navigation. The preview has no research API, key, ledger, model, private data edition or remote image dependency. Source and credit links open only on request.

**Scope of this review.** New component choices run only in the gallery. The browser receives deterministic display records and uses the same rendering and placement functions as an answer. Existing live selectors and diagnostic rules are unchanged. These examples test what can be displayed. They give no evidence about a model's choice of component or the success of an investigation.

## Inventory at the start and what changed

Inspection covered [browser rendering](../../ballagent/ui/visuals.js), [board geometry](../../ballagent/ui/boards.js), [style and responsive rules](../../ballagent/ui/style.css), [gallery fixtures](../../ballagent/ui/assets/fixtures.json), [the compiler](../../ballagent/presentation.py), [statistical bindings](../../ballagent/statistical.py), [lineup selection](../../ballagent/lineups.py) and [delivery](../../ballagent/visual_delivery.py). The starting gallery had five sections. Its synthetic boards, archive examples and staged answer covered only part of the available renderer.

| Section and requested capability | Starting assessment | Library treatment |
|---|---|---|
| [Clubs](http://127.0.0.1:8765/gallery#clubs) | Existing and satisfactory for dated badges and cards. Insufficiently reusable outside the server for historical names | Project the same dated directory locally, share contrast-aware marks and add all-club and historical examples. |
| [Player cards](http://127.0.0.1:8765/gallery#profiles) | Existing but insufficiently reusable. Measured players need particular bindings. Identity tags do not compare position experience or candidates | Shared portrait, sample, metric and club helpers now support name-only rows, standard files, measurements, alternatives, multiple teams and proposed clubs. |
| [Portraits & stats](http://127.0.0.1:8765/gallery#players) | Existing and satisfactory | Preserve the credited shelf, archive comparison, season trend, pitch mix, ranks and earlier links. Announce search counts separately. |
| [Scoreboards](http://127.0.0.1:8765/gallery#games) | Missing | Compact and expanded game identity, optional starters, line score, recap and both orders. |
| [Lineups](http://127.0.0.1:8765/gallery#orders) | Partially implemented. The native single nine works. It has limited recorded positions and no paired layout | Keep the native hypothetical order. Add paired and compact sheets with optional assignments, measured rows and unresolved slots. |
| [Changes](http://127.0.0.1:8765/gallery#changes) | Existing card arrangement required redesign. Explicit substitutions were missing | Compare membership separately from role and slot. Show the entire order for a reorder. |
| [Defense](http://127.0.0.1:8765/gallery#defense) | Partially implemented by teaching markers | Named assignments, changes, open roles, duplicate assignments and scoped workload beside the field. |
| [Ballparks](http://127.0.0.1:8765/gallery#parks) and [Tactics](http://127.0.0.1:8765/gallery#boards) | Existing and satisfactory | Preserve 30 schematic 2025 fields, park references, illustrative relays, baserunning and targets. |
| [Plays](http://127.0.0.1:8765/gallery#events) | Existing but insufficiently reusable. A teaching board cannot assert recorded movement | Three distinct views for recorded participants, illustrative stages and measured coordinate pairs. |
| [Pitch locations](http://127.0.0.1:8765/gallery#pitch) | Existing and satisfactory for checked aggregates. Individual crossing and categorical Gameday maps were missing | Interactive solid points, personalized bounds, mirrored perspective, 13 source regions, optional rates and a separate legacy binned scatter. |
| [Sequences & movement](http://127.0.0.1:8765/gallery#sequences) | Sequence strip missing. Movement partially supported in measured summaries | One plate appearance or plan, explicit gaps and per-pitch diagrams. Paired movement means or observations with table and reference axes. |
| [Spray charts](http://127.0.0.1:8765/gallery#spray) | Missing | Source chart coordinates, outcome symbols, class filtering and separate direction distributions. |
| [Comparisons](http://127.0.0.1:8765/gallery#charts) | Existing and satisfactory for trends, grouped bars, ranks and scatter. Native range display missing | Extend the existing chart with supplied bounds and optional subject header. Preserve exact rows, definitions, samples, rank and zero baselines. |
| [Research answer](http://127.0.0.1:8765/gallery#report) and [Live states](http://127.0.0.1:8765/gallery#states) | Existing and satisfactory | Retain the bilingual example and stream simulation. Add a second authored answer using request-bound placement. |

### Reading conventions

The desk keeps its Newsreader headings, Source Sans text, condensed tabular figures and light paper. Dark rules separate comparisons. Primary club colors anchor identity, while secondary colors form short stripes. Text, position codes, symbols and tables supplement color. Keyboard-operable details hold credits, methods and source values. Orders stack in narrow containers. Pitch strips turn vertical. The line score scrolls horizontally with its club column pinned. A missing measurement may be omitted or shown as a dash. A supplied zero stays zero. A blank photo uses the existing anonymous illustration.

## Display records and integration

[Scorecards](../../ballagent/ui/scorecards.js), [field views](../../ballagent/ui/field.js) and [pitch views](../../ballagent/ui/pitch.js) expose functions of `(spec, rows)` returning DOM elements. [Scorebook](../../ballagent/ui/visuals.js) supplies the shared catalog and helpers, resolves each key in `spec.refs` against the **item's own** records and invokes the renderer. The version remains 1. A bad item can return the unavailable node. `Scorebook.place` skips it, reports the failure and keeps valid siblings and text. A preview limitation cannot remove a finding from storage.

A minimal example to try in the gallery console is

```js
await Scorebook.load()
const item = {
  after: 1,
  spec: {v: 1, kind: "profile", compact: true, refs: ["a"]},
  records: {a: {name: "Casey Ellis"}}
}
document.querySelector("#exhibit").prepend(Scorebook.render(item.spec, item.records))
```

For multiple components the native envelope is `{request, presentation:{v:1,request,items}}`. Each item has its own records. The one-based `after` selects a prose block. See the second example in [gallery.js](../../ballagent/ui/gallery.js). Executable fixtures are [scorecardExamples(catalog, archive)](../../ballagent/ui/scorecards-examples.js), [fieldExamples()](../../ballagent/ui/field-examples.js) and [pitchExamples()](../../ballagent/ui/pitch-examples.js). Each returns section keys mapping to examples with a gallery heading, optional caption, spec and records. The captions and section names are unnecessary to render a component.

**Composer today.** [The live contract](PRESENTATION.md) describes the actual suffix. For example, `{"kind":"team","team":"ATH","year":2024,"display":"badge"}` can select a dated badge. Native `identity`, `players`, `lineup`, `trend`, `chart`, `mix`, `locations`, `park` and `board` continue to use their existing checks. `presentation.selectors` supplies offers, `selection` parses choices, `compile_views` binds eligible references and `pages` limits the packet. `visual_delivery` separately tracks requested scope, compilations and terminal coverage. Browser insertion and PNG decoding are local receipts. [Delivery review](DELIVERY.md) explains why a requested missing graphic can still produce a partial disposition in the existing product.

**A possible later integration.** A selector could request a kind below, the appropriate already-authorized reference or references, optional variant and placement. An adapter would map those references to display records and attach the relevant source and scope. For example, a game summary, two orders and an independently supported position table could contribute to one scoreboard. A personnel comparison needs stable selection keys across two snapshots. No requirement follows for how an upstream decision is stored. An editor should not supply scores, measured coordinates, arbitrary URLs, styles, names to impersonate a record, or computed statistics. The server would still own evidence selection, authorization, disclosure, compatibility and citation. Activating choices, adding approved adapters and deciding their delivery diagnostics are future decisions. **The new kind names below are browser interfaces only.** No additional suffix, research tool, schema or endpoint was activated.

### Identity, games and decisions

| Kind | Display input | Optional details and fallbacks |
|---|---|---|
| `directory` | One record with `year`. The catalog joins a stable club code to atlas ID, display name, abbreviation and palette | Existing `team` card per supported club. Shows earlier editions. Use `team` with `display:"badge"` for one compact identity. |
| `profile` | One to ten records with `name`. Multiple refs compare or list candidates | `compact`, optional MLBAM `player`, `year`, `period`, `filters`, `role`, `position`, `experience`, `bats`, `throws`, `candidate`, `source`, `metrics`. Supply dated `team` for a scoped sample or `clubs` for multiple affiliations. `proposed:true` distinguishes a scenario and uses neutral imagery. Without an explicit club the existing season directory may establish one or several dated clubs. |
| `scoreboard` | One game with `mode`, `away` and `home`, each with `team`. Use stable keys and `year` for a dated display | `compact` omits detail. `date`, `park`, `competition`, `status`, `inning`, `summary`, `source` and each side's `starter`, `runs`, `hits`, `errors`, `innings`, `order` are independent. Supply inning entries from the first, null for an unknown half and an explicit X only for a documented unplayed half. Neither totals nor finality are inferred. |
| `orders` | One record per side with `mode` and ordered `order` entries. Supply `slot` and `name` where known | `side`, `team`, `year`, `title`, `scope`, `source`. Entries may carry `player`, `position`, `metrics` and `unresolved`. Empty names show an open slot. `compact` removes portraits. Only include recorded assignments established separately from batting slots. |
| `changes` | One `mode`, `before` and `after`. Each list uses unique stable `key` and display `name` | `slot`, `position`, `metrics`, `scope`, `tradeoff`, `source`. Differences of keys yield outgoing and incoming groups. Shared keys show changes where both values exist. `display:"order"` compares supplied slots, with a grouped fallback for ambiguous keys of the batting order. No inferred replacement pairs or player rankings. |

Game and decision modes are `recorded`, `proposed`, `hypothetical` or `synthetic`. Labels describe the record supplied. They cannot verify it. The native metric dictionary accepts built-in keys such as `pitch_speed` or `m0` through `m5` with `label, unit, places, value` and optional `n`, exact count operands and column names. The fixture with no statistics still shows the pinch hitter.

The scoreboard uses [MLB Gameday 777537](https://www.mlb.com/gameday/yankees-vs-red-sox/2025/06/13/777537/final/box), the [starting positions](https://statsapi.mlb.com/api/v1/game/777537/boxscore) and [a box-score cross-check](https://www.baseball-almanac.com/box-scores/boxscore.php?boxid=202506130BOS). Selected public facts and original recap only. The two totals match the ten innings. The park example uses the same recorded 4–6–3. The 2003 matchup, alternative candidates and assignments are illustrations. In the local edition, `logs.runs` repeats per participant and gives a team final after reduction by game and team. `games.last_*_score` is the last observation. Neither supplies a complete line score. Absent a reviewed inning source, omit the line. No live score service is present.

### Fields, contacts and charts

* **`event`** accepts one record per panel with a mode. In `recorded`, use `participants:[{position,name,note}]` and `ordered:true` only for a documented sequence. The diagram ignores custom positions and routes. In `illustrative`, optional `at:[x,y]`, `bases`, `occupied` and `steps:[{action,points,text}]` support throw, move and run. Use feet from home, positive toward right and center, or named endpoints. `2B` denotes the bag, `F4` the fielder. Supply the next origin explicitly. In `measured`, use `frame:"home-ft"` and `points:[{x,y,label}]`. Unsupported chart frames cannot supply surveyed feet. Missing or off-drawing points are counted separately.
* **`alignment`** uses `recorded` or `proposed` plus `assignments:[{position,name}]`. Optional stable `player` supports conflict detection and `compare:true` between successive records. Only proposals take `at`. Include `outs` with `period` for exposure. Open and conflicting roles stay visible. There is no OAA, FRV or defensive run estimate.
* **`spray`** takes `mode:"directions"` with supplied `groups` for left, center, right and optional unclassified. Supply total `n` for shares. For `chart` or `sample` supply `points:[{x,y,type,outcome}]` and `frame:{width,height}`. Optional `home`, `guides` and `diamond` use the same top-left chart frame, right and down positive. Filtering changes both the denominator and plotted count. Symbols distinguish outcomes. The chart omits missing or out-of-frame marks and retains a readable list. It does not calibrate a diagram against a wall.
* Field records can add `title`, `scope`, `source`, `synthetic:true` and a matching numeric `venue` and `year`. Only a matching atlas edition supplies a park. Otherwise the drawing is generic. No chart coordinate implies a physical landing point, clearance, movement or timing.
* **`chart`** preserves the native grouped rows, `metrics`, periods, source keys, sample and scope conventions in [Statistical views](PRESENTATION.md#statistical-views). Optional `subject:{name,team,year}` adds a header and a mark for a matching atlas edition. For lines, `interval` describes the supplied range. Each bounded value may add finite `low` and `high` bracketing it. Whiskers expand the scale and both endpoints appear in details. No distribution or confidence level is inferred.

### Pitch records

All individual observations here are synthetic or proposed. No provider, table export, individual-point compiler or additional release path is involved.

| Kind | Inputs and interpretation |
|---|---|
| `strikezone` | One scoped record with `mode` and `pitches`. Plot finite `plate_x,plate_z` in feet. Only the selected pitch's valid `sz_bot,sz_top` supply a box. Missing location leaves the list entry usable. Optional `sampleOf` names the larger population. `selected` is a zero-based index. `view` defaults to catcher. The pitcher toggle mirrors horizontal placement while the reported numbers remain in source coordinates. |
| `sequence` | One plate appearance or proposed strategy with strictly increasing `pitch_number` in supplied order. Missing numbers within the sequence show gaps. Flag `truncated` if incomplete. Only supply `result` if known. Speed, count before the pitch, outcome and per-pitch zone are optional. |
| `zones` | One categorical record with `cells:[{zone,n,swings,whiffs,contact,baselineN}]`. Only the selected metric's operands are needed. Add `n` for total, `unclassified`, `baselineTotal` and `baselineScope` where known. `compact` folds the table. `metric` can be count, share, swing, whiff, contact or change. |
| `movement` | One or two scoped records in the same mode and `form`, either `means` or `points`. Each pitch row carries paired `pfx_x,pfx_z` in catcher-view feet. Use common observations for means. Optional `n` and `release_speed`. Incomplete pairs remain in the table. Overlapping marks can obscure one another. |

Pitch records support `mode` of synthetic, proposed or recorded, plus optional `year`, `scope`, `pitcher`, `batter` and `stand`. Pitch attributes include `pitch_type`, `release_speed` in mph, `balls`, `strikes` and `outcome`. Use a single MLB season per crossing record. Positive x points right in catcher view, positive z up. The [Savant CSV reference](https://baseballsavant.mlb.com/csv-docs) distinguishes plate crossings from movement. MLB changed the plate plane and zone definitions in [2026](https://baseballsavant.mlb.com/changelog/2026-02-19-new-strike-zone-images). The display distinguishes front through 2025 from middle since 2026. Keep earlier adjusted PITCHf/x speeds and [tracking transitions](https://www.mlb.com/news/2020-statcast-update-includes-pose-tracking-capabilities) in view when comparing years. Movement here does not describe total drop or reconstruct a flight path.

The [Gameday zone diagram linked by Savant](https://baseballsavant.mlb.com/sections/statcast-search-new/images/zones.png) numbers the inner grid 1–9 across rows starting at upper left. The four L-shaped exterior regions are 11 upper left, 12 upper right, 13 lower left and 14 lower right in catcher view. There is no zone 10 in this diagram. Display supplied IDs only. Do not classify a location by reading pixels from this schematic. Share uses all scoped pitches including unclassified. Swing rate uses zone pitches. Whiff and contact rates use swings. Change subtracts baseline share in percentage points. Counts scale to the observed maximum, percentages to 100 and changes symmetrically around zero. Missing operands and zero denominators show a dash.

The separate [checked spatial aggregate](SPATIAL.md) uses its own 3 × 3 coarsening and 108 bins. The example of 62 located pitches has 40 inside and 59 in the window. Circles represent bin mass. Neither source zone IDs nor individual locations can be recovered from this plot.

## Assets, verification and remaining decisions

The [MLB legal notice](https://www.mlb.com/official-information/legal-notices) and [terms](https://www.mlb.com/official-information/terms-of-use) did not establish permission to redistribute official artwork. All marks are original type treatments with approximate editorial colors. There are no logo downloads, scraped headshots or image hotlinks. A historical badge uses the dated name with the directory palette, without claiming historical uniform accuracy. The [atlas](PARKS.md) supplies stable IDs, colors, geometry and provenance. [Dated names](LINEUPS.md) come from `teams.edition`. Run `python3 -m tools.prepare_clubs` to regenerate the bounded browser projection. The existing [892 licensed portraits](PORTRAITS.md) keep their per-image source and attribution. A picture cannot establish tenure, position or statistical scope.

```bash
python3 tools/offline_tests.py
node tests/client.test.cjs
python3 -m tools.prepare_parks --check
python3 -m tools.visual_smoke
```

The browser suite uses an isolated offline worker with port 8765 free. It checks the gallery at 320, 390, 768 and 1400 CSS pixels, including navigation, insertion in an answer, overflow, all clubs and parks, missing data, image fallback, orientation, zone operands, position changes and filters. It also exercises the original desk and receipts. Browser automation does not prove tactical accuracy, full assistive technology support or live selection quality. Review still needed for new selector activation, source-specific adapters and measurement permissions, additional historical park editions and any licensed artwork. No internal artifact redesign belongs to this library.
