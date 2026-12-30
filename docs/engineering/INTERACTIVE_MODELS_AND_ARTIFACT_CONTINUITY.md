# Interactive models and artifact continuity

The desk now selects models per question. **Standard · Medium** is the starting point. Independent product acceptance remains open.

## Checkout and local operation

Private development continued from `74c159d`, the source revision identified by the trailer on public `4e558d0`. All 1,214 files on that public revision matched the corresponding development objects. The earlier provider review (`8e8d7cb`) and post-freeze fixes (`c355e3d`) were already ancestors. These supplied the two provider adapters, scoped shared processing, the seven roles, sealed serving selection, comparison bindings, short-term assessed measurements and pitch disclosure guards.

Recovery found a separate local development clone outside the registered worktrees. Its 16 commits through `9d9b43a` contained the profile and effort implementation, accounting, historical index, recovery and presentation work, and synthetic tests. Its uncommitted README, publication note and report draft were recovered as well. The canonical product branch `product/interactive-research` includes those private commits and follow-up corrections. The recovery preserved historical branches, the original clone and all surviving worktrees. Two earlier temporary checkout directories were already absent. Their branch tips remained intact. No public Git ancestry was imported. The reviewed runtime and tests are at private `1a26b44`.

Use the original **`baseball_agent_v2` project root** for development and serving. The standalone recovery clone is a checkpoint. The normal launch command is

```bash
./start-local
```

Open [the local desk](http://127.0.0.1:8765/). The launcher uses the existing private serving file and verifies the sealed edition and matching knowledge database. Keep the listener private. A restart ends conversations.

Review the [current processing policy](DETAILED_DATA_PROCESSING_POLICY.md) before opting in. The earlier study used narrower permissions. Shared research now allows bounded access to authorized individual observations and summaries, public identity labels, approved knowledge, scoped web evidence and methods across all three profiles. Database files, archives and private directories stay local. SQL, isolated Python, identity resolution, visual components and separately authorized Search and Fetch remain independent of allocation. PostgreSQL and native DeepSeek research remain disabled for M1.

## Model and effort controls

The selectors sit beside the composer. During a run the active settings stay visible and changes are labeled for the next turn. The browser stores only two preference strings under `baseball.research.preferences.v1`. Reset them from **Sources & usage**. Invalid stored values fall back to defaults. A new conversation preserves preferences. The interface uses English and the existing conversational language policy governs answers.

| Profile | Model allocation | Description |
|---|---|---|
| Light | DeepSeek Flash on all seven roles | Fast answers and everyday baseball questions. |
| Standard | Pro for Semantic Interpreter, Planner and Web Research. Flash for Orchestrator, Analytics, Judge and Composer | Balanced performance for general baseball research. |
| Expert | `gpt-6.2-sol` on all seven roles | Advanced analysis and complex research. |

Flash and Pro resolve to `deepseek-flash` and `deepseek-v4-pro`. The [full DeepSeek reasoning policy](FULL_DEEPSEEK_REASONING.md) supersedes the original adaptive settings. All seven roles keep thinking enabled on Light and Standard.

| Preference | Light and Standard | Expert |
|---|---|---|
| Low | `low` throughout | Low throughout |
| Medium | `high` throughout | Medium for Analytics, Judge and Composer with existing low-effort exceptions |
| High | `max` throughout | High for Analytics, Judge and Composer with the same exceptions |

Sol keeps low effort for Semantic Interpreter, Orchestrator, Planner and Web Research. Its existing feedback, formatting, finalization and editing rules can lower effort on the other roles. Effort does not change source permissions, projection limits, deadlines, tool counts or workflow. A preference cannot guarantee a particular reasoning token count.

### Authority and isolation

* The desk accepts only the three named profiles and effort levels alongside the question and optional thread. The server resolves all seven role records and passes a frozen snapshot to a fresh worker. The child verifies processing compatibility and activates its own role settings. No request changes server environment variables. The completed turn metrics retain the resolved allocation, generation policy and processing profile. Per-send receipts show the requested provider effort. The page, menus, status and preference changes dispatch no inference.
* Explicit server model, provider or generation pins hide the ordinary selects. Requests attempting to override pinned selections are rejected. Role pins outrank shared pins, which outrank allocation defaults. Operator limits, image and context controls still apply. Recovery supports `same` and `off`. No fallback model is selected after a denial. The restricted `common` environment remains available to controlled experiments.
* An explicit server processing setting takes precedence over the private research opt-in. Without either, original DeepSeek permissions apply. Switching models never authorizes a processor. Missing permissions, keys, holds and unavailable allowance can prevent a turn without clearing its thread.
* Use [private credentials](OPENAI_PROVIDER_AND_CROSS_MODEL_STUDY.md#execution-boundary) or the existing shell credentials. File defaults are `deepseek.key` and `openai.key` in the operator-owned, mode 0700 directory `~/.baseball-agent-product`. Private files must be single-link regular files with mode 0600. The browser never receives keys. The local CLI writes `interactive.json` by atomic replacement and leaves serving, standalone tool and ledger files intact.

### Interactive expenditure

Run `./start-local --usage` to inspect USD estimates and outstanding exposure. With the server stopped, `./start-local --setup` asks whether to authorize shared research, then takes **cumulative US cents** for each provider or `keep` to preserve that provider’s existing allowance. Restart normally after setup. To extend an allowance, set the new cumulative amount. Setup never resets spending. A shared launch without an interactive policy has zero interactive allowance. The original unconfigured DeepSeek-only desk has no local monetary cap. Choosing `keep` during migration from that desk retains its original DeepSeek policy and the zero OpenAI allowance. No study credits are transferred. An operator who wants a local DeepSeek cap can enter a number even when declining shared processing.

Interactive request membership, study membership and provider-wide limits are separate. The ledger counts priced interactive calls and every unresolved provider bound, including historical reservations. Unpriced pre-catalog DeepSeek sends retain their token bounds and use the highest catalog peak rates as a conservative estimate. Standalone tools count against DeepSeek. An explicit `BASEBALL_OPENAI_LIMIT_CENTS` also limits cumulative OpenAI use across campaigns. Old campaign budgets do not authorize the desk. An unknown balance or a local allowance says nothing about account credit.

Admission checks credentials, holds and obvious shortfalls. Each wire send must separately fit the serialized upper bound and finalization reserve under the SQLite writer lock. For example, an all-Sol start needs more than 80 cents beyond outstanding exposure for the finalization cushion, plus room for the first request. Later sends can still hit the limit. If Expert is unavailable, inspect the private key, research authorization, holds and remaining interactive and explicit account limits before changing an allowance. Only the operator can choose a new ceiling. Missing accounting blocks dispatch. No ambiguous send gets replayed or automatically released. The server commits completed conversation state before awaiting an optional usage summary. A failed summary is reported separately from the completed answer.

## Research continuity

Recent assessed snapshots and the browser artifact cache serve immediate use. The cache holds pages for up to three turns with analytical tables. A separate bounded index in the existing conversation store keeps up to 12 entries, 32 focused references and 4,000,000 serialized bytes, including dependencies. It expires with the session after 15 idle minutes or a restart. Under pressure a large entry may be omitted. Browser pages and projected tables can disappear while a method and its operands are still retained. Expiration and eviction remove state. A later definition can supersede an earlier choice for the current question without invalidating the original population.

* Each entry links to the earlier request on continuation and preserves the original user scope, analytical focus, usage assessment, method, version, inputs and measured values. An imported table retains its original identity through local handle changes. Invalidations follow dependency edges. A replacement has its own method and assessment. Current invalidations reach older dependent artifacts before a new inspection. A restored method maps identifiers in the original program to current handles, retaining the originating user scope. Equal cells computed with distinct methods or inputs can count as progress.
* The delivered editorial choice travels separately from a candidate population. Eligible excerpts include the beginning and end of long answers, native mentioned or displayed identities, delegated decisions, assumptions and links to cited operands. An existing targeted edit may identify a selection, recommendation, hypothesis, assumption or definition in the middle of the article. Its quote must occur uniquely in the delivered copy. A mention alone cannot establish selection. The separate verified batting-order path preserves slots through intervening discussion. Initial interpretation stays distinct from an adopted decision. An explicit earlier choice can accompany the more recent excerpt so routine updates do not bury it. Current user instructions take priority and roles are asked to explain material revisions.
* At most two eligible choice excerpts are projected. Restricted, invalidated, transient web, mixed passage or unresolved material can prevent excerpt reuse. No complete decision extraction is guaranteed. Explicit approvals and revisions are carried through user wording and context. There is no permanent fact status for editorial recommendations.
* Orchestrator, Planner, Analytics and Judge can request turn-local `hN` handles after initial interpretation. Reuse restores eligible dependencies as `tN` handles under current scope and provenance checks. Composer gets admitted evidence and can inspect those tables. A previously unassessed historical candidate still needs the normal evidence path. A rejected operand does not authorize its descendants or cancel independent findings.
* **Execution and resources → Evidence references** separates availability, offered handles, actual retrieval, projected tables and methods, verified serialized values on shared transports, executed inputs, Judge dispositions, Composer access, cited references and visual bindings. These are bounded observations. A serialized handle proves availability at that boundary. Only a subsequent operation or delivered claim can show the result was used, and correctness still needs independent checking.

## Statistical, editorial and operational recovery

Comparison metadata retains grain, fixed scope, years, roles, definitions and weighting where established. Verified count ratios use their actual operands. Differences use second minus first in displayed key order. Rate gaps use percentage points. Rank badges bind to the ranked measure, with separate checks for ties and display scale. Method cues flag cross-role totals, repeated team credits, unequal join grains, averages of ratios, sign interpretation and ambiguous rankings. These prompts support inspection and correction. Novel methods remain available.

Judge can distinguish an independently supported correction in the same assessment from a finding still dependent on the defective operand. Planner can commission an independently anchored local measurement while an external prerequisite remains open. Both serialized Planner contracts now include the optional independent outcome reference. An explicit research-first dependency, overlapping current-state obligation or source restriction still applies. Orchestrator retains completion authority. No additional mandatory approval call was added.

The existing editorial check can compare questionable point gaps and displayed rows with the admitted evidence. It can repair a short span or request a focused rewrite. A malformed secondary comparison can leave a partial answer with the supported paragraphs intact. Eligible visual alternatives compile locally before optional model repair. Sibling components survive. Separate scoped panels and actual browser delivery remain distinct from successful compilation.

Provider-specific holds apply to the affected provider. Legacy unscoped restrictions and real shared safety stops remain global. Writers wait up to ten seconds for an immediate ledger transaction and recheck the acquisition window before reserving. Checked SQLite opens avoid closing unrelated file descriptors that would drop a sibling thread’s process-owned locks. Reservation IDs become visible to the meter only after commit. A provider restriction in error headers survives interruption of the response body. An unfunded tool operation leaves no in-flight source lease. Low storage blocks dispatch while settlement remains possible. Workers preserve received answers and assessed checkpoints. The study runner syncs claims and records individual interruptions separately. If accounting cannot be summarized, a terminal result can be stored separately from a reconciled receipt. Missing mandatory receipts remain a shared safety failure.

## Verification and remaining limits

| Check | Observed evidence |
|---|---|
| Canonical regression | 1,587 Python tests and seven client tests passed. A first full run exposed a setup test that leaked a processing override into later tests. The clean rerun followed isolation of that override. The separate public source export also passed all 1,587 Python and seven client tests after a process interruption and fresh run. |
| Intercepted model requests | The [interactive suite](../../tests/test_interactive.py) examined all seven role requests plus an Analytics repair for each of nine combinations. The HTTP mock verified model IDs, reasoning parameters, absence of inappropriate provider parameters and temporary ledger settlement. Separate cases exercised both Planner schemas. |
| Browser and operator desk | Chromium 153 submitted all nine combinations to a synthetic worker at each of 320, 390 and 1,280 pixels. It also checked preference restore, mid-turn changes, Finish Now, cancellation, rendered artifacts and visual fallbacks. Against the actual local server, a separate browser check at 320, 390 and 1,400 pixels blocked research POSTs and exercised one model-free exact measurement on desktop. The home page was reachable from WSL and the Windows host. |
| Local data | The launcher verified the existing sealed edition and matching knowledge index. Read-only SQLite integrity checks passed for knowledge and usage. With the original standalone source opt-in, every profile and effort combination read the same row counts on a single season across seven relations, inspected a knowledge record and ran isolated Python over local SQL results. No external source acquisition was needed. |
| Historical use | In the [archive tests](../../tests/test_conversation_archive.py) a deliberate initial omission was recovered later by Planner, Analytics or Judge. One case measured the difference using two historical SQL inputs, then verified the resulting row and citation. A Light-to-Expert follow-up selected the previously chosen identity from a broader table and used its ID in an executed query. Separate cases rejected revoked permissions and invalid descendants while keeping independent results. |
| Statistical and narrative repair | [Measurement tests](../../tests/test_measurement_recovery.py) and [delivery tests](../../tests/test_bound_delivery.py) checked conditional denominators, signs, units, ties, ranking columns, checked chart rows, partial answers and correction without loss of independent visuals. [Dependency tests](../../tests/test_independent_analysis.py) retained a separately supported result when an external fact remained unavailable. |
| Fault injection | [Concurrent workers](../../tests/test_accounting_isolation.py) exercised process loss, interrupted error bodies, competing SQLite writers, failed inserts, cancellation and Finish Now. [Scheduler cases](../../tests/test_scheduler_isolation.py) distinguished local interruption from shared holds. No test used an operator billing record for its synthetic sends. |

The recorded model sends all predate the recovered product work. Additional OpenAI usage across this implementation campaign was **zero requests, USD 0.00 priced and USD 0.00 new exposure**. No paid DeepSeek verification, standalone acquisition, live benchmark or billing change was performed. Historical costs and unresolved bounds remain on the private ledger. Live quality, provider availability and credit were not tested.

### Disposable storage

Use `python tools/offline_tests.py` and `node tests/client.test.cjs` from the project root. The [Python runner](../../tools/offline_tests.py) checks free space on the working filesystem, the temporary filesystem and the Windows backing volume on WSL (default `/mnt/c`, override with `BASEBALL_WSL_HOST_DRIVE`). It requires 1 GiB free before starting and monitors a 512 MiB reserve. Successful test databases are discarded per test. A unique temporary root is cleaned on normal completion, test failure or a handled interruption. Preserve console output for diagnosis. A hard kill or power loss can still leave a directory. Check ownership, live processes and contents before any cleanup.

Three verified abandoned pytest trees occupied 11.8 GiB and were removed after checking their locations, process locks and contents. The successful canonical rerun sampled a 201.8 MiB peak and the public rerun sampled 202.8 MiB. The earlier failing run reached a sampled 744.6 MiB. Its fixtures and the interrupted public run’s 139 MiB directory were removed. Sampling every two seconds can miss short peaks. The existing private serving edition, knowledge database, historical work, ledgers and source caches were preserved.

### Acceptance

The targets remain **80% fully satisfactory** and **90% useful** on independent first answers. These results establish exercised software behavior. They provide no new estimate of model-backed answer quality. No paid acceptance campaign or deployment occurred. Projection and actual citation still cannot certify a free-form interpretation, a causal argument or every possible statistical method. An ambiguous subject, a missing historical dependency, an unsupported article claim or a discretionary editorial decision can still require clarification or further research.
