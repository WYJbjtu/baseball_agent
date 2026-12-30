# Developer setup: local backend and data editions

Start with the packaged Wiki. It needs **no key, network, Statcast archive or database server** after installation. Add the pitch sources, sandbox and paid services independently. Neither application startup nor a code upgrade builds, downloads or refreshes your data.

## 1. Install from the project root

Use Bash on Linux (including WSL2), Python 3.11+ and SQLite with FTS5 and JSON support. Use a private local filesystem, not a shared checkout, for data and state.

```bash
umask 077
uv sync --locked --python /usr/bin/python3 --extra webui --extra knowledge --extra postgres --extra analytics --extra test
source .venv/bin/activate
python -c 'import sqlite3; c=sqlite3.connect(":memory:"); c.execute("CREATE VIRTUAL TABLE t USING fts5(body)"); c.execute("SELECT * FROM json_each(?)", ("[]",))'
```

Without `uv`, create and activate a venv with `/usr/bin/python3 -m venv .venv` and `source .venv/bin/activate`, then `python -m pip install -e '.[webui,knowledge,postgres,analytics,test]'` (not a locked resolution). The `visual` extra is for asset/browser tooling and optional pinned-photo recovery; neither the offline gallery nor normal serving requires it. For Wiki-only development `.[knowledge,test]` suffices.

## 2. Reproduce a Wiki edition offline

Use a new directory so a trial build cannot replace an installed edition. Run the following in the same shell:

```bash
export OPENBLAS_NUM_THREADS=1 BASEBALL_PG_ENABLED=0 BASEBALL_WEB_ENABLED=0
stage=$(mktemp -d "$HOME/baseball-edition.XXXXXXXX")
export BASEBALL_KNOWLEDGE_DB="$stage/knowledge.sqlite3"
python -m ballagent knowledge build
python -m ballagent knowledge audit
python -m ballagent knowledge status
python -m ballagent knowledge coverage
python -m ballagent knowledge snapshots
python -m ballagent knowledge search '2023 ALCS Game 7 final score' --club TEX -k 1
python -m ballagent knowledge resolve 'イチロー' --year 2012
python -m ballagent knowledge inspect 'rule:timer:2024'
python -m pytest -q tests/test_baseball_wiki.py
```

For these assets expect `valid: true`, **6,806 active records** (`baseball-kb-3`), a first generation and hit `game:retro:HOU202310230`. `coverage` reports represented seasons, not completeness or current status. Record the code and dependency versions, `status` fingerprint, pack digests and `model_sha256`. Compare revision lists as well as fingerprints across machines: the numerical encoder is part of the fingerprint. Audit checks local integrity, not source accuracy or rights.

### Where to make changes

The seasonal Wiki is **input to Shared Knowledge**, not a separate service, web search, agent or conversation store. [Runtime architecture](ARCHITECTURE.md) describes the seven product roles and how their access differs. Under `ballagent/`:

- `knowledge_data.py` adapts `knowledge_assets/` (base notes, bilingual labels, field semantics, catalog snapshot) and the metric contracts in `domain.py`. `knowledge_wiki.py` adapts `wiki_assets/` and checksum-pinned `retrosheet_data/` Daily Logs for 2017, 2023 and 2026. Keep Retro IDs distinct from MLBAM IDs. Review new editions, projection hashes, attribution and permissions before changing `retrosheet.py`.
- In `wiki_assets/seasons.json`, use a `YYYY` key, ISO `reviewed` date and only supported facts. `world` is `[winner, opponent, losing_games, MVP]`; award entries are AL/NL pairs of `[club, person, position]` (omit position for managers). Use an integer from `players.json` or a sourced name, never an inferred ID. Follow existing `notes` for dated events: stable `id`, collection, title, aliases, original text, source URL and scoped attributes. `affiliations.json` holds inclusive playing seasons, `sections.json` shared notes/rules with effective years, `metrics.json` methods and denominators. Adding a definition does not implement a calculation.
- `knowledge_build.py` stores canonical JSON revisions (`id@sha256`) separately from active IDs, alias/year/person/club indexes and FTS5. `knowledge.py` combines structured and BM25 retrieval with local LSA vectors for base/reference records only. `search_assets/zh_sections.json` is keyed to source text; review glosses after edits. Search guidance and translations are not evidence.
- `knowledge_runtime.py` enforces request and source scope. `hints` supplies context; `gather` spends an acquisition and registers versioned `pN` passages for Judge review. A rank, alias or miss is not a finding. Neither chat nor Web Research writes back. Add a bounded adapter, provenance checks, permission review and regression tests for a new source, not a directory of scraped text.

### Why CLI and live searches differ

- CLI searches can inspect private records. Models can use `editorial` and `contract` (400 records here). Another 6,375 packaged `retrosheet` records require `BASEBALL_WEB_ENABLED=1`, `BASEBALL_RETROSHEET=1` (default), eligible request scope and no applicable hold. Set `BASEBALL_RETROSHEET=0` to opt out even with web enabled.
- Archive, daily-cache and PG knowledge records stay local; `Run(knowledge_local=True)` disables model calls. Separately authorized Analytics results have their own boundaries.
- `BASEBALL_KNOWLEDGE_ENABLED=0` disables runtime retrieval, not the CLI. `BASEBALL_WIKI_ENABLED` concerns external Wikipedia, not this Wiki.

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

### Publish or undo an update

Keep an independent, verified backup. With writers stopped, stage a consistent private copy (SQLite backup for a live database). Target it explicitly with `python -m ballagent knowledge --db /absolute/private/copy.sqlite3 COMMAND`:

| Command | Effect on the copy |
| --- | --- |
| `season 2025` | Replace that pack **and** shared reference; omitted members are withdrawn. `season reference` updates only shared material. |
| `season all` | Apply all packaged keys, including cross-year identity changes, preserving private inputs and the encoder. Omitting an entire pack does not delete it. |
| `update` / `reindex` | Rescan base, Wiki and private inputs; `reindex` forces rebuilding. Repeat **all** original input flags; omitted inputs can disappear or the command can refuse. |
| `snapshots 1` / `inspect 'id@sha256'` | Read a saved manifest and exact refs / one immutable revision. Substitute the actual generation or ref. |
| `restore 1` | Rebuild from retained refs and encoder, appending a generation without deleting subsequent history. Not recovery from a lost file. |

Writers lock, stage and atomically replace the target. Check `audit`, `status` (`last_update`, rejections), `coverage` and representative searches before selecting the approved absolute `BASEBALL_KNOWLEDGE_DB` and restarting with a fresh thread. The default is `~/.local/share/baseball-agent/knowledge.sqlite3`.

## 3. Supply trusted pitch data (optional)

**Parquet.** Prepare authorized data outside the repo; there is no downloader. Set `BASEBALL_ARCHIVE` to an absolute, non-symlink directory with one regular `mlb_statcast_YYYY.parquet` per year. Prefer a [sealed offline edition](engineering/DATA_FOUNDATION_UPGRADE.md) for ordered and situational analysis. It retains missing tracking, automatic awards and source game types; **do not require plate coordinates at ingestion**. The legacy coordinate-retained, schedule-enriched format still works. Verify dates, joins and duplicate keys before export. These samples are not official totals.

- Use date/timestamp `game_date`, integer `game_pk`, positive integer MLBAM `pitcher` and `batter`, Arrow **string** `player_name` (pitcher, `Family, Given`), string `game_type` (`R` regular; `F/D/L/W` postseason), `pitch_type`, `stand`, `p_throws`, and terminal `events`.
- Preserve numeric `plate_x`, `plate_z`, `release_speed` and `launch_speed` (speeds in mph), `release_spin_rate` (rpm); encode missing measurements as null, not zero or NaN. See `knowledge_assets/fields.json` for further dimensions. `archive.season_file` caps files at 192,000,000 bytes, 1,500,000 rows, 120 row groups and 128,000,000 uncompressed bytes per group.
- Keep a private preparation manifest: source edition/rights, filters and schedule version, schema, row and non-null counts, date ranges by competition, file hashes. Legacy archives need no sidecar. Sealed editions require their own `catalog.json` and `READY`; run offline `verify` before activation. The runtime listing checks metadata, not contents.

To index private projections on your **staged** edition:

```bash
export BASEBALL_ARCHIVE=/absolute/private/statcast
export BASEBALL_KNOWLEDGE_DB=/absolute/private/staged-knowledge.sqlite3
python -m ballagent lookup 'Logan Webb' 2022 pitch_speed --pitch SI  # choose a covered pitcher/year
python -m ballagent knowledge update --archive "$BASEBALL_ARCHIVE"
python -m ballagent knowledge audit
python -m ballagent knowledge status  # partitions: filename → sha256, rows, year
```

The archive reader does not require this index. `--daily-cache` additionally needs matching archive partitions and reviewed sample days; `--legacy-players` accepts only a pinned seed. Neither is needed for a public build.

**PostgreSQL.** Provision separately on `127.0.0.1:5433`, database `baseball_analytics`. Use a separate owner/loader for ordinary tables `public.player_dictionary` and `public.statcast_pitches`. [pg_catalog.json](../ballagent/knowledge_assets/pg_catalog.json) lists `[column, type, table]`, not data or a migration. Dictionary keys are `player_id`/`player_name`; pitch IDs are `pitcher_id`/`batter_id`. Exact archive batter lookup uses this dictionary unless an enabled sealed local name directory resolves the batter uniquely; missing partitions can fall back to PG for lookup, not rank.

Give login `baseball_readonly` only CONNECT, schema USAGE and SELECT on those tables. Check inherited PUBLIC grants: no database/schema CREATE, table/column writes, ownership, role memberships or elevated role flags. `pg.py` verifies the role, read-only defaults/transaction and `pg_catalog` search path on connection.

For the **legacy** reader, use a clean shell without **any** `PG*` variables; inject only the reader's `POSTGRES_PASSWORD` privately and set `BASEBALL_PG_ENABLED=1`. Check for `reader verified` at startup. Legacy startup defaults PG on; keep `0` when unused. Live startup defaults it off for a foundation archive and rejects enabling it alongside that edition. The Wiki build reads the packaged catalog without connecting.

## 4. Analytics and live startup

Review the [detailed data processing policy](engineering/DETAILED_DATA_PROCESSING_POLICY.md) when configuring model access. Light, Standard and Expert can receive bounded results from permitted analytical relations, including a single recorded pitch. Source archives, private index files and credentials stay outside model prompts. The operator's authorization covers personal research and inference. Source-specific restrictions and attribution still apply.

`analytics` pins SQLGlot 30.18.0 and DuckDB 1.5.4 for checked SELECTs over logical `pitches`, inspected edition relations, PG `players` and request tables (`t0`, …). Generated Python additionally needs x86-64 Linux, `/usr` system Python, `/usr/bin/bwrap` (bubblewrap), `/usr/bin/prlimit` (util-linux), user namespaces and `/usr/lib/x86_64-linux-gnu/libseccomp.so.2`. Check `python -c 'from ballagent.sandbox import health; print(health())'` for `verified isolated interpreter`. If unsupported set `BASEBALL_PRODUCT_PYTHON=0`; never run generated code in-process. See [workbench security](engineering/WORKBENCH_SECURITY.md).

Use the [persistent local edition](#persistent-local-edition) for data defaults. The **server shell** can supply explicit overrides; `.env` files are not loaded. Keep `~/.baseball-agent-product/` operator-owned (0700), files private (0600, regular, single link). Inject `DEEPSEEK_API_KEY` from a secret manager or use `deepseek.key` there as fallback. Never commit credentials, ledgers, databases, traces or private data. The local profile records usage in `usage.sqlite3` but has **no daily spending cap**.

- **Model allocation** follows `role_settings.py`. The local Standard profile assigns Semantic Interpreter, Planner and Web Research to `deepseek-v4-pro` and the other roles to `deepseek-flash`. Light uses Flash throughout. Expert uses `gpt-6.2-sol` throughout and requires shared processing authorization. Flash and Sol support image slots for Analytics, Judge and Composer. `BASEBALL_PRODUCT_MODEL=deepseek-flash` overrides defaults. Per-role pins such as `BASEBALL_PRODUCT_MODEL_WEB_RESEARCH` take precedence. The `cloud` deployment profile defaults to Flash with tighter budgets and keeps the loopback listener.
- **Thinking effort** applies to all seven DeepSeek roles. Low, Medium and High send `low`, `high` and `max` respectively. See the [full reasoning policy](engineering/FULL_DEEPSEEK_REASONING.md) for output limits, finalization allowances, recovery and Expert behavior.
- **Semantic Interpreter** defaults to Pro on Standard, with thinking enabled, 8,192 output tokens, 24,000 bytes of projected data and no images. Medium sends `reasoning_effort=high`. Use the role suffix `SEMANTIC_INTERPRETER` for operator overrides such as `BASEBALL_PRODUCT_OUTPUT_SEMANTIC_INTERPRETER`. Each send uses the ordinary meter. An unusable reading can fall back to the original question. Provider denials stop generation. Generation recovery accepts `same` or `off` only. Remove any obsolete `direct` recovery pin before starting.
- **Research:** keep `BASEBALL_WEB_ENABLED=0` for no web research (live chat still sends model requests). Set it to `1` to restore the product default, keyless Mwmbl absent overrides. Public queries leave the machine. `BASEBALL_WEB_PUBLISHERS` filters original hosts; `BASEBALL_WEB_DOCUMENT_RIGHTS` separates processing, quotation and conversation reuse. Respect robots, refusals and holds. A locator grants no rights.
- **Extra-cost standalone tools:** with web enabled, a key and billing approval, set `BASEBALL_SEARCH_INDEX=deepseek` and `BASEBALL_DEEPSEEK_TOOLS=1`, or use private local `deepseek-tools.json` containing `{"standalone_tools":true}` without conflicting overrides. Search can request page content; Fetch needs an eligible discovered target and robots preflight. Provider content is not an independent visit or permission to ingest.
- **Portraits:** all bundled photos work offline. See [review, private cache and opt-in recovery](visual/PORTRAITS.md) before setting `BASEBALL_PORTRAIT_CACHE` or `BASEBALL_PORTRAIT_RESTORE`. No key is needed for the catalog. Recovery can make separate Wikimedia media requests, not research calls.
- **Chat-native search:** leave `BASEBALL_DEEPSEEK_NATIVE_SEARCH=0`. This separate first-discovery option is off by default and incompatible with the default Pro research role.

```bash
# Pick one; stop with Ctrl-C before switching.
python -m ballagent serve --gallery       # offline fixtures only; no API
python -m ballagent serve --archive-only  # requires a listed archive; no live questions
python -m ballagent serve                 # credential required; pitch sources and Wiki optional
```

### Persistent local edition

After one-time setup the normal command from the project root is **`./start-local`**. Use **http://127.0.0.1:8765/** only; never tunnel or proxy it. The launcher uses the active virtualenv, then the existing `~/.virtualenvs/baseball_agent` environment if present, otherwise `python3`. Keep the existing private credential source. No edit to shell profiles or project `.env` is needed.

Local `serve` (including `--archive-only`), `ask` and `chat` read **`~/.baseball-agent-product/serving.json`** before configuring the sources. Order: explicit process environment → private JSON defaults → legacy defaults (including the launcher's sibling archive fallback). The file must be private, operator-owned, regular and single-link, with the six string settings in [the activation procedure](engineering/DATA_FOUNDATION_UPGRADE.md#explicit-activation-and-rollback--operator-only) and an optional index hash pinned by [mart activation](engineering/PERSISTENT_DATA_MART.md). Use absolute paths, not shell syntax. The file cannot set keys, billing authorizations, web policy, models or budgets. `--gallery`, offline `lookup`/`rank`, data builders and `knowledge` commands do **not** load this file. In particular, target the active index explicitly with `knowledge --db` when auditing it.

When the file exists, startup verifies the sealed serving files and checks the enabled index's pitch-file hashes against them. An invalid selection stops startup rather than falling back to older data. For a one-launch restriction, e.g. `BASEBALL_FOUNDATION_LOGS=0 ./start-local`, the file stays unchanged. Override both paths together for another verified pair. Keep standalone tool consent in `deepseek-tools.json` or the existing environment, never in `serving.json`.

Check the banner and **Sources & usage**, or from a second terminal:

```bash
curl -fsS -H 'X-Baseball-Desk: 1' http://127.0.0.1:8765/api/status
```

Inspect `capabilities.serving` for the edition, seal, knowledge fingerprint, observed spans, logical field count, common relations, directory size and native-search switch. Check `postgres.enabled`, `shared_knowledge`, `workbench`, `llm.roles` and `web.channels` under `capabilities` for the effective policy. These are local diagnostics, not a paid model or publisher probe. A channel can still be unavailable for a particular request. Always stop the old process and start a new conversation after [switching or rolling back](engineering/DATA_FOUNDATION_UPGRADE.md#explicit-activation-and-rollback--operator-only).


## Checking a local research desk

Open **Execution and resources** on the affected answer. A failed model call shows the provider, role, model and HTTP status when available. A provider can also return an error inside an HTTP 200 response. Only recognized error codes and types are displayed. An unavailable code can mean the provider omitted it, the error body was unreadable, or the identifier was withheld. Connection failures, timeouts and other transport failures have separate labels. Source HTTP requests have their own entries.

The private `usage.sqlite3` ledger stores these details in `turn_metrics.metrics` under `model_sends` as `failure_kind`, `http_status`, `provider_code` and `provider_type` when available. The new fields exclude headers, messages, request data and exception text. Older records containing only `failure=http_status` cannot establish the numeric status. A separate endpoint probe cannot identify it either. Unknown usage continues to count at the reserved bound.

For computed tables, `local_only` under **Evidence references** identifies processing restrictions. The corresponding `analysis_result` records a short reason without SQL or values. For an unregistered result, check `result_unregistered` for capacity or normalization limits. A reduced or omitted inspection concerns the role’s context. The full registered result may still be available by reference. Visual delivery and subsequent provider failures are reported separately.

Read the [comprehensive audit](engineering/V2_COMPREHENSIVE_AUDIT.md) before treating regression results as a release decision. The audited source snapshot missed its answer-quality gate. For a local evaluation keep the worker and parent on the same revision. Compare actual prose, visual records and coverage with independent aggregate checks. Confirm settlement before starting another turn after a failed request. The default adaptive writer can spend low reasoning effort on numerical exercises, scoped synthesis and optional comparison checks. A fixed effort pin overrides that policy and can exhaust the output allowance before producing text.

Use `./start-local` with the intended private serving selection. Check the startup banner and the status endpoint above before spending any model allowance. For the fully enabled M1 installation, check for `edition-20261229-m1`, `knowledge-20261229-m1.sqlite3`, all sixteen relations, the Daily Logs date range, disabled PostgreSQL and disabled native model search. The public project supplies neither that private edition nor operator keys. Standalone Search and Fetch depend on the existing permissions. Keep the retired database disabled.

For broader historical player coverage, operators who already hold the exact licensed register can use the [offline name-index instructions](visual/LINEUPS.md#optional-broader-identity-coverage). The optional index stays outside the source checkout and sealed edition. Source and attribution checks still apply. The frontend needs no third-party club images.

Run `python tools/offline_tests.py` and `node --test tests/client.test.cjs` on the development checkout and again in the separate public staging project. For a product check, inspect the actual article and disclosures, links, card order and labels in a narrow and wide browser. Test Finish Now after a measurement and Cancel in another session. Use the local usage summary to check sends and settlement before any further model experiment. Never replay a send with unknown billing. Keep question text, per-turn observations, restricted document representations, API traces, rendered pages and meter records private. The [audit](engineering/V2_COMPREHENSIVE_AUDIT.md) describes the acceptance method and unresolved risks.
