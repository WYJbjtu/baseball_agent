# Baseball Agent V2

A local, conversational baseball research desk. Ask a history question, compare seasons, or inspect a pitch measurement and follow its sources. The repository includes the full Python research runtime, seven cognitive roles and their prompts, the browser client, offline visual library, seasonal Wiki builder, acquisition tools and tests. It does **not** include private services, credentials, user histories or production datasets.

![Baseball Agent research desk](docs/screenshots/desk.png)

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".** See [data, photographic and font credits](ATTRIBUTION.md), including separate per-image licenses.

## Visual answers in real conversations

The Composer can place a player or club nameplate, measured profile, comparison, trend, repertoire, park profile or newly drawn teaching diagram beside the analysis, or answer with just prose. Nameplates require an established identity, not a query for unrelated statistics. Measured series keep their role, scope and sample sizes separate. Measured zone grids, density plots and binned scatter use checked pitch-center aggregates, **not generated points or trajectories**. Open **Execution and resources → Visual delivery** to compare requested graphics with the available evidence, Composer choices, rejected components, terminal packet and browser result. Missing a recognized explicit request means incomplete delivery, even when the measurements are sound. [Diagnosis and live checks](docs/visual/DELIVERY.md) · [Earlier browser examples](docs/visual/VERIFICATION.md). The gallery below is a separate offline demonstration.

![Measured four-seam and slider locations against right-handed hitters](docs/screenshots/live-heat.png)

[Player comparison](docs/screenshots/live-players.png) · [Phone](docs/screenshots/live-players-narrow.png) · [Trade year](docs/screenshots/live-trade.png) · [Fenway relay](docs/screenshots/live-relay.png) · [Personalized zone](docs/screenshots/live-scatter-narrow.png)

The [local photo library](docs/visual/PORTRAITS.md) contains **892 credited photos of 761 players**. On the December 22, 2026 offseason census, 545 of 1,192 identities had a photo; 198 had a verified roster-club match. These are different coverage measures. A dated uniform never determines analytical scope. Unresolved cards use a silhouette. [Acquisition and opt-in recovery](docs/visual/PORTRAITS.md#acquire-a-missing-player-or-variant-on-demand) are independent of the answer worker.

[Club cards and batting orders](docs/visual/LINEUPS.md) support all 30 MLB clubs, dated names, compact badges and larger cards. The monograms are original text designs. For a recorded order, ask for one club and a specific game. For a proposal, describe the pool and the matchup. A card can show checked numbers for each batter. A hypothetical order has no official roster or availability status.

See the [comprehensive product audit](docs/engineering/V2_COMPREHENSIVE_AUDIT.md) for delivered-answer findings, verification and unresolved limits.

## Start the research desk

On a configured installation run `./start-local` and open [Research](http://127.0.0.1:8765/). Ballpark Atlas and Visual Library share this listener and keep the active desk in the tab. A reload starts a fresh browser conversation. Use the gallery-only option below for isolated preview development.

## Start with the offline gallery

Use Python 3.11+ on Linux or WSL2. From the project root:

```bash
uv sync --locked --extra webui
source .venv/bin/activate
./start-local --gallery
```

Or use `python3 -m venv .venv`, `source .venv/bin/activate` and `python -m pip install -e '.[webui]'` before the same launcher. Open **[127.0.0.1:8765/gallery](http://127.0.0.1:8765/gallery)**. No key, live browser API, external imagery, network requests to providers or database required. Stop with Ctrl-C before changing mode. No npm build; the UI is packaged HTML, CSS, JavaScript, JSON, SVG, WOFF2 and WebP. For CJK text install a suitable OS font such as Noto CJK or WenQuanYi.

The [component guide](docs/visual/COMPONENT_LIBRARY.md) maps the 16 sections, sample records, permissions and limitations. The normal desk also supports selected evidence-backed layouts described there.

- Start with [Scoreboards](http://127.0.0.1:8765/gallery#games), [Clubs](http://127.0.0.1:8765/gallery#clubs), [Player cards](http://127.0.0.1:8765/gallery#profiles), [Lineups](http://127.0.0.1:8765/gallery#orders) and [Changes](http://127.0.0.1:8765/gallery#changes).
- Compare [Defense](http://127.0.0.1:8765/gallery#defense), [Plays](http://127.0.0.1:8765/gallery#events) and [Spray charts](http://127.0.0.1:8765/gallery#spray).
- Explore [Pitch locations](http://127.0.0.1:8765/gallery#pitch), [Sequences and movement](http://127.0.0.1:8765/gallery#sequences) and [Comparisons](http://127.0.0.1:8765/gallery#charts).
- [Players](http://127.0.0.1:8765/gallery#players): archive comparison, pitch repertoire, season trend, ranks, searchable portrait index.
- [Ballpark atlas](http://127.0.0.1:8765/gallery#parks): 30 club profiles and distinct home fields, **2025 regular season**, not surveys or a current schedule.
- [Tactics & pitches](http://127.0.0.1:8765/gallery#boards): possible relays, running decisions and pitch targets versus measured pitch-center counts.
- [Bilingual answer](http://127.0.0.1:8765/gallery#report) and [streaming and missing states](http://127.0.0.1:8765/gallery#states): authored examples using the actual answer renderer. The stream is simulated; no claim of a live investigation.

[Desktop comparison](docs/screenshots/players.png) · [Phone](docs/screenshots/desk-narrow.png) · [Real archive lookup](docs/screenshots/lookup.png) · [Atlas](docs/screenshots/parks.png) · [Tactics](docs/screenshots/tactics.png) · [All captures](docs/screenshots)

## Start the live desk

Install the full environment and configure server-side resources per [Developer setup](docs/DEVELOPER_SETUP.md) and [.env.example](.env.example). The launcher inherits exported variables, then applies optional [private serving defaults](docs/DEVELOPER_SETUP.md#persistent-local-edition). It does not read a project `.env`, install packages or import datasets.

```bash
uv sync --locked --extra webui --extra knowledge --extra analytics --extra postgres --extra test
source .venv/bin/activate
# Inject DEEPSEEK_API_KEY privately for live chat. See the guide before enabling billed research.
./start-local
```

Open [127.0.0.1:8765](http://127.0.0.1:8765/) on the same machine. Keep this single-operator desk on numeric loopback. Never expose it through a tunnel or reverse proxy.

The composer starts on **Standard · Medium**. Light uses Flash, Standard uses a mix of DeepSeek Pro and Flash, and Expert uses GPT-6.2 Sol. On Light and Standard, [all seven roles use thinking](docs/engineering/FULL_DEEPSEEK_REASONING.md). Low, Medium and High request `low`, `high` and `max` respectively, including during editing and recovery. Preferences apply to the next question, including follow-ups. Change profiles without restarting. **Sources & usage** shows local accounting and includes the preference reset. **Execution and resources** shows the models, effort and evidence references for each answer.

All three profiles can use [authorized detailed data](docs/engineering/DETAILED_DATA_PROCESSING_POLICY.md) for personal research. Analytics can read a single pitch, join an ordered sequence to its game or compare curated season statistics. Judge and Composer can request exact evidence by reference. The Desk sends bounded selections under the configured source and processor permissions.

For Expert, review the [evidence permissions](docs/engineering/DETAILED_DATA_PROCESSING_POLICY.md#source-and-processor-permissions), configure private provider keys, then run **`./start-local --setup`** once with the desk stopped. This asks for shared research authorization and cumulative interactive limits in US cents. Enter zero to prevent spending on a provider, or `keep` to preserve its current limit. Earlier unresolved reservations still count. Use **`./start-local --usage`** to inspect them. Without setup the original DeepSeek-only configuration retains its existing uncapped local policy. Shared processing has no interactive allowance until configured. Search and Fetch require their own opt-in.

Expert can reuse a static Analytics instruction and tool schema within one turn. The [OpenAI prompt cache](https://developers.openai.com/api/docs/guides/prompt-caching) charges for writes and discounts reads. Questions, tool results and evidence stay outside the explicit cache boundary. Responses use `store=false`. Separate [retention rules](https://developers.openai.com/api/docs/guides/your-data) apply to cache state and abuse monitoring.

See [research efficiency and decision quality](docs/engineering/RESEARCH_EFFICIENCY_AND_DECISION_QUALITY.md) for historical operands, lineup revisions, offline comparisons and the limits of the cache estimates.

For subsequent starts run **`./start-local`**. The launcher preserves the private serving selection. See the [interactive guide](docs/engineering/INTERACTIVE_MODELS_AND_ARTIFACT_CONTINUITY.md) for permissions, limits, overrides, history, verification and outstanding restrictions.

- Type a question or edit a suggestion. Send with the button or Ctrl/Cmd+Enter. The progress area distinguishes provisional samples and draft text from the final. **Finish now** stops new work and requests a checked answer from completed work. **Cancel** aborts the turn; work already sent can still cost money. **New conversation** drops prior context. The visible index is tab-local; there is no transcript database. Server context expires after 15 minutes idle or a restart.
- Read the analysis first. Expand exact evidence, scoped rows, retained query/code and **Execution and resources → Research inspector** for detail. The inspector's export can contain search terms, titles and locators: keep it private. A local citation is not a live publisher visit. Measurements reflect available rows, not official totals. A successful turn is not a guarantee of factual completeness.
- `./start-local --archive-only` disables live questions and requires a trusted `BASEBALL_ARCHIVE`. **Exact lookup** runs the native measurement without changing conversation memory. `python -m ballagent lookup 'Logan Webb' 2022 pitch_speed --pitch SI` uses the same scope with `BASEBALL_ARCHIVE` exported. PostgreSQL is optional; legacy installations may depend on it for recent seasons and batter identities. Generated Python needs a supported isolated Linux sandbox and never falls back to in-process execution.

## Build a private baseball data edition

The [persistent data mart guide](docs/engineering/PERSISTENT_DATA_MART.md) covers local builds, corrections, verification, activation and rollback. The reference installation pairs `edition-20261229-m1` with `knowledge-20261229-m1.sqlite3`. Eight materialized relations add identities, player and club seasons, game summaries and recorded starters to the eight [D2 relations](docs/engineering/DEFENSIVE_DATA_AND_BASEBALL_KNOWLEDGE.md). The [data dictionary](docs/engineering/DATA_DICTIONARY.md) describes all 465 fields, including 117 pitch fields.

**Data and operator settings stay outside the repository.** Statcast covers 2015 through **September 14, 2026**. Retrosheet records extend through October 28 without supplying missing pitches. PostgreSQL is disabled and no advanced Savant leaderboards are installed. See the [data foundation guide](docs/engineering/DATA_FOUNDATION_UPGRADE.md) for source permissions, recovery and earlier editions.

## Build the Wiki without a model

```bash
umask 077
stage=$(mktemp -d)
export BASEBALL_KNOWLEDGE_DB="$stage/knowledge.sqlite3"
python -m ballagent knowledge build
python -m ballagent knowledge audit
python -m ballagent knowledge search '2025 年国联赛扬奖得主是谁？' -k 2
```

For analytical guidance without an installed index, try `python -m ballagent knowledge methods 'plate appearances'` or `python -m ballagent knowledge methods '配球策略'`. The optional [playbook](docs/knowledge/SHARED_KNOWLEDGE.md#analytical-playbook) suggests methods, not results or a list of permitted calculations. See [pitch-source observations](docs/knowledge/PITCH_DATA.md) and [matched research checks and costs](docs/engineering/ANALYTICAL_PLAYBOOK.md).

Use a durable **private** directory for real operations. Installation alone never changes an existing edition. [Seasonal Wiki, schema, update and rollback](docs/knowledge/BASEBALL_WIKI.md) · [Shared Knowledge and Retrieval](docs/knowledge/SHARED_KNOWLEDGE.md) · [Reproducing private inputs](docs/DEVELOPER_SETUP.md).

## Inspect and extend

The [flexible research artifact guide](docs/engineering/FLEXIBLE_RESEARCH_ARTIFACTS.md) covers current behavior. The Desk can keep and revise a partial decision as structured data across research calls. Composer can use the accumulated work directly. A graphic has its own optional binding step.

The [artifact lifecycle audit](docs/engineering/ARTIFACT_LIFECYCLE_AND_CONTRACT_AUDIT.md) traces the six original failure cases. The [revised lifecycle](docs/engineering/ARTIFACT_ARCHITECTURE_IMPROVEMENTS.md) covers checked retrieval, incremental enrichment, scoped corrections, late decision recovery and the local player-position lookup. The synthetic cases now check the revised behavior.

The [shared research workspace](docs/engineering/SHARED_RESEARCH_WORKSPACE.md) explains how the conversational Desk retains native evidence, exchanges findings and assessments between independent role contexts, tracks unfinished decisions and selects meaningful statistical labels and visuals. It includes the offline request-size comparison and remaining limits on cross-turn reuse.

The **Semantic Interpreter** reads the user's intent, expected depth and constraints separately from choosing how to investigate. The seven roles are not seven mandatory stages: an explanation can go straight from coordination to writing. For investigations, Planner revises what is feasible, Judge assesses the evidence, and Composer can report a useful partial result without treating an indirect measure as the requested one. See the [semantic handoff report](docs/engineering/SEMANTIC_INTERPRETER.md), [investigation and presentation review](docs/engineering/INVESTIGATION_COMPLETION.md) and [research yield and statistical delivery review](docs/engineering/RESEARCH_YIELD.md) for real-turn comparisons, costs and limitations.

| Area | Start here |
|---|---|
| Semantic Interpreter, Orchestrator, Planner, Analytics, Web Research, Judge, Composer | [Architecture](docs/ARCHITECTURE.md), `ballagent/semantic.py`, `agent.py`, `planning.py`, `lab.py`, `research.py`, `assessment.py`, `product_composer.py`, `prompts.py`, `role_settings.py` |
| Runtime, artifacts, context, memory and retrieval | `runtime.py`, `state.py`, `stores.py`, `artifacts.py`, `knowledge_runtime.py`, `delivery.py` |
| SQL/Python and web permissions | [Workbench security](docs/engineering/WORKBENCH_SECURITY.md), `sql_tools.py`, `sandbox.py`, `access.py`, `web.py`, `deepseek_web.py` |
| Browser, live wire and fixtures | `ballagent/api.py`, `ballagent/ui/`, [presentation contract](docs/visual/PRESENTATION.md), [spatial measurements](docs/visual/SPATIAL.md), [live checks](docs/visual/VERIFICATION.md), [original foundation](docs/engineering/VISUAL_PRODUCT_FOUNDATION.md) |
| Asset maintenance | [Portrait workflow](docs/visual/PORTRAITS.md), [stadium geometry](docs/visual/PARKS.md), `tools/prepare_visual_examples.py` |

For a full development environment use `uv sync --locked --all-extras`. Run offline regressions from the repository root:

```bash
python tools/offline_tests.py
node --test tests/client.test.cjs
python -m tools.prepare_parks --check
python tools/prepare_portraits.py coverage
# Optional browser QA: install Chromium once, then leave port 8765 free.
python -m playwright install chromium
python -m tools.visual_smoke --screenshots /tmp/baseball-previews
```

The offline runner checks filesystem capacity and uses a private disposable directory. On WSL it locates the [registered virtual disk](https://learn.microsoft.com/en-us/windows/wsl/vhd-size) through read-only Windows PowerShell and checks its backing volume. If automatic detection is unavailable, set `BASEBALL_WSL_HOST_DRIVE` to the verified Linux mount point for that volume. Keep test output for diagnostics. The runner removes its own fixtures even after failures. The browser check runs the real desk and loopback stream with an offline test worker. It never pays for inference. The old campaign launchers are historical, fail-closed utilities, **not** startup or test instructions. Private campaign clearances, transcripts, captures and evaluation ledgers are intentionally excluded. The last historical formal product grade was 5/9; the visual work is not a model re-evaluation.

[Public snapshot and future synchronization](docs/PUBLICATION.md) · [GitHub](https://github.com/WYJbjtu/baseball_agent)
