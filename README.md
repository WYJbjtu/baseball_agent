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

## Start with the offline gallery

Use Python 3.11+ on Linux or WSL2. From the project root:

```bash
uv sync --locked --extra webui
source .venv/bin/activate
./start-local --gallery
```

Or use `python3 -m venv .venv`, `source .venv/bin/activate` and `python -m pip install -e '.[webui]'` before the same launcher. Open **[127.0.0.1:8765/gallery](http://127.0.0.1:8765/gallery)**. No key, live browser API, external imagery, network requests to providers or database required. Stop with Ctrl-C before changing mode. No npm build; the UI is packaged HTML, CSS, JavaScript, JSON, SVG, WOFF2 and WebP. For CJK text install a suitable OS font such as Noto CJK or WenQuanYi.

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

Once configured, just run **`./start-local`** from the project root. The local desk reads `~/.baseball-agent-product/serving.json` on each start; no per-terminal edition exports are needed. Check the startup banner or **Sources & usage** for the edition and observed dates. Stop with Ctrl-C before switching, then start a fresh conversation.

Open **[http://127.0.0.1:8765/](http://127.0.0.1:8765/)**. Only the numeric loopback host and same-origin desk are supported. This is a trusted single-operator tool, not a public service; **never expose it through a tunnel or reverse proxy**. Use **Sources & usage** to inspect actual coverage and the last model send. A refresh does not buy a probe. By default live questions and eligible evidence go to DeepSeek. This normal local profile has **no daily spending cap**. Standalone Search and Fetch require separate billing authorization. Chat-native DeepSeek research is off by default. The local defaults use Pro for Semantic Interpreter, Planner and Web Research, Flash for the other four roles. No browser key entry.

The [model switching guide and study](docs/engineering/FULL_CAPABILITY_MODEL_SUBSTITUTION.md#local-switching) explains the shared `research` policy. With permission to send the described evidence to both processors, run `export BASEBALL_PRODUCT_PROCESSING=research` once in the shell. Then use e.g. `BASEBALL_PRODUCT_MODEL=gpt-6.2-sol ./start-local` or `BASEBALL_PRODUCT_MODEL_ANALYTICS=gpt-6.2-sol ./start-local`. The optional [restricted study](docs/engineering/OPENAI_PROVIDER_AND_CROSS_MODEL_STUDY.md#operator-guide) uses `common` for Daily Logs alone. Both shared policies enforce cumulative model limits. See the [source and comparison review](docs/engineering/EVIDENCE_COMPARISON_RELIABILITY.md) for changes to evidence handling.

- Type a question or edit a suggestion. Send with the button or Ctrl/Cmd+Enter. The progress area distinguishes provisional samples and draft text from the final. **Finish now** stops new work and requests a checked answer from completed work. **Cancel** aborts the turn; work already sent can still cost money. **New conversation** drops prior context. The visible index is tab-local; there is no transcript database. Server context expires after 15 minutes idle or a restart.
- Read the analysis first. Expand exact evidence, scoped rows, retained query/code and **Execution and resources → Research inspector** for detail. The inspector's export can contain search terms, titles and locators: keep it private. A local citation is not a live publisher visit. Measurements reflect available rows, not official totals. A successful turn is not a guarantee of factual completeness.
- `./start-local --archive-only` disables live questions and requires a trusted `BASEBALL_ARCHIVE`. **Exact lookup** runs the native measurement without changing conversation memory. `python -m ballagent lookup 'Logan Webb' 2022 pitch_speed --pitch SI` uses the same scope with `BASEBALL_ARCHIVE` exported. PostgreSQL is optional; legacy installations may depend on it for recent seasons and batter identities. Generated Python needs a supported isolated Linux sandbox and never falls back to in-process execution.

## Build a private baseball data edition

The [data foundation guide](docs/engineering/DATA_FOUNDATION_UPGRADE.md) covers offline recovery, full daily corrections, multi-season verification, source permissions, measured research checks and operator-controlled rollback. The reference local installation selects `edition-20261223-r2` and `knowledge-20261223-r2.sqlite3`, with PostgreSQL off. It exposes 117 logical pitch fields, ordered decisions, plate appearances, appearances, games, player/team seasons and optional identity and Daily Logs links. **Neither the data nor an operator selection ships with the repository.** Statcast covers 2015 through **September 14, 2026**, not the whole season. Daily Logs through October 28 cannot supply missing pitches. The earlier 26-field sources remain a separate rollback option.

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
env -u DEEPSEEK_API_KEY -u POSTGRES_PASSWORD -u BASEBALL_WEB_ENABLED BASEBALL_PG_ENABLED=0 python -m pytest -q
node --test tests/client.test.cjs
python -m tools.prepare_parks --check
python tools/prepare_portraits.py coverage
# Optional browser QA: install Chromium once, then leave port 8765 free.
python -m playwright install chromium
python -m tools.visual_smoke --screenshots /tmp/baseball-previews
```

The full Python suite builds many isolated SQLite fixtures. Allow several GB of temporary space or set `TMPDIR` to a private disk-backed directory. The browser check runs the real desk and loopback stream with an offline test worker. It never pays for inference. The old campaign launchers are historical, fail-closed utilities, **not** startup or test instructions. Private campaign clearances, transcripts, captures and evaluation ledgers are intentionally excluded. The last historical formal product grade was 5/9; the visual work is not a model re-evaluation.

[Public snapshot and future synchronization](docs/PUBLICATION.md) · [GitHub](https://github.com/WYJbjtu/baseball_agent)
