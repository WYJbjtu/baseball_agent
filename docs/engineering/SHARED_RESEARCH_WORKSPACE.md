# Shared research in the conversational Research Desk

The ordinary Research Desk creates a [workspace](../../ballagent/workspace.py) in each [Run](../../ballagent/runtime.py). [Agent orchestration](../../ballagent/agent.py) uses it during the investigation. [ConversationStore](../../ballagent/stores.py) takes custody of the eligible subset when a turn commits. This is a local, in-memory service. The reviewed application uses the existing worker process, model clients and browser.

A measurement answers a question about a population. Deciding what to do with it can take more work. For example, comparing a count of decisions with a count of recorded speeds can identify missing measurements. That comparison alone cannot establish how the unmeasured pitches would change a velocity estimate. The Desk can keep both counts, a recommendation about which sample to use, a competing hypothesis and different assessments of those two interpretations.

## Cognitive architecture

```mermaid
flowchart TD
    U[User and conversation scope] --> I[Semantic Interpreter]
    I --> O[Orchestrator]
    O <-->|Choose or revise approach| P[Planner]
    O <-->|Scoped assignment| A[Analytics]
    O <-->|Scoped assignment| W[Web Research]
    O <-->|Assess or reassess| J[Judge]
    O <-->|Synthesize or flag a gap| C[Composer]
    D[Sealed observations and curated relations] --> A
    K[Shared Knowledge and dictionary] --> R[Authorized role reads]
    S[Workspace and evidence references] --> R
    R --> P & A & W & J & C & O
    A & W --> S
    J --> T[Requirements, objectives and assessments]
    I & P & O --> T
    T --> R
    C --> V[Answer and optional native visuals]
```

These edges describe access and decisions. A direct explanation, focused measurement or knowledge lookup can skip unnecessary work. Orchestrator can request a revised plan, target a missed association on existing evidence or finish with a limitation. A seven-call sequence, dedicated compression agent and mandatory final approval would all spend requests on paths that do not need them.

* The [persistent mart](PERSISTENT_DATA_MART.md) supplies exact observations and curated facts. The [dictionary](DATA_DICTIONARY.md) and [baseball guidance](DEFENSIVE_DATA_AND_BASEBALL_KNOWLEDGE.md) supply definitions, grain, coverage and methods. A background hint does not establish a measured fact. The reference M1 installation keeps sixteen relations and 465 documented fields. No new data store, acquisition, build or PostgreSQL dependency was added.
* Semantic Interpreter establishes the user's intended result and constraints. The original request remains authoritative. Orchestrator owns continuation and completion. Planner chooses methods and supporting needs. Analytics and Web Research can share findings as part of their existing tool decisions. Judge identifies support and defects at the relevant scope. Composer explains the answer using admitted material and can return a specific gap.
* Resource limits, local execution policy, processor authorization, source restrictions, cancellation and provider accounting remain runtime responsibilities. Models cannot create a native object by describing it.

## Ownership and migration

| Information | Owner during a turn | What survives a commit |
| --- | --- | --- |
| Analytical relation, method, inputs, origin, source permissions and optional raster | Workspace tables, registered by the existing SQL, isolated Python or lookup path | Complete eligible result and dependency sets in the conversation archive |
| Typed outcomes and selected source passages | Workspace results and passages with runtime origin links | Validated, rights-filtered observations, operands and passages in conversation memory |
| Specialist findings and revisions | Workspace entries with runtime author, revision and links | Eligible analytical histories in the corresponding archive packet |
| Assessment scope and judgments | Task assessment ledger, with a workspace index into its reviews | Retained reference dispositions, eligible review history and terminal obligations |
| User requirements, supporting goals and progress | Task, assignment state and scheduler | Anchored unresolved user obligations, source scope and continuation context |
| Delivered editorial choice | Composer delivery and checked references | Eligible decisions, supporting origins and disclosure dependencies under the existing continuity policy |
| Working notes, attempts and unselected text | Role working sets and authorized execution services | No general transcript or private working set |

The old worker collections on Run now resolve directly to the workspace objects. Existing native executors can register results without changing their safety or normalization semantics. The in-flight assessment checkpoint is a transfer snapshot. Its restricted subset cannot determine whether a current worker result exists.

Previously the small analytical memo and the browser could hold independent table bodies. The memo now indexes eligible request IDs and table handles. The browser indexes the three most recent analytical packets. Both resolve against the archive, including eviction and retraction checks. An automatic view is reconstructed at read time. Neither cache can restore an expired measurement. Browser permission to page a retained table never grants access to all its parents.

The existing [continuity service](../../ballagent/continuity.py) still checks permissions, follows prior decisions, rebinds dependencies and propagates invalidations. A retained table may appear under several live handles or in snapshots of different turns. Its request-qualified origin, method and dependency links identify the original measurement. There is no new statistical database. The older optional Judge annotations remain scoped descriptions attached to assessed evidence. The new specialist revisions can exist before assessment and have their own identities.

## Creation, update and retention

```mermaid
flowchart LR
    X[Authorized operation] --> N{Native result fits bounds?}
    N -->|No| E[Failure receipt and narrower retry]
    N -->|Yes| B[Register exact evidence]
    B --> F[Optional authored contribution]
    F --> D{Author and base revision current?}
    D -->|No| L[Local conflict receipt]
    D -->|Yes| H[Append revision and references]
    H --> J[Assess this revision and its basis]
    J --> R[Read by handle under current permissions]
    J -->|Eligible complete basis| A[Bounded conversation archive]
    A -->|Reauthorize and rebind| T[Prior hypothesis for fresh assessment]
    A -->|Expiry, reset or eviction| Z[Remove dependent views]
```

Use a descriptive topic, scope, comparison, interpretation, assumption, alternative, recommendation or uncertainty where helpful. The content is open-ended text with optional bounded string details. For example, an Analytics reply that already needs to finish can include the following fields.

```json
{
  "tool": "finish",
  "input_artifacts": ["t0", "t1"],
  "updates": [
    {
      "topic": "recommendation",
      "text": "Use the measured subset for velocity and report coverage separately.",
      "evidence": ["t0", "t1"],
      "details": {"limitation": "Missing speeds could change the estimate."}
    }
  ]
}
```

The runtime allocates a new finding such as `f0`, separate from `tN` tables, `rN` typed observations and `pN` passages. Web Research can use `wN` to refer to a window block kept on that very reply. Only a successfully resolved block becomes a passage link. An unlinked hypothesis can inform planning. It cannot become cited support. Content is inert, cannot set provenance or permissions, cannot mutate a measurement and cannot be executed as a SQL or Python input.

[Contribution and review inputs](../../ballagent/domain.py) accept up to eight independent changes per response. A malformed optional item can be skipped without voiding the valid tool action. An unavailable basis or an invalid edit produces a bounded local receipt. Different findings can cite the same evidence.

| Operation | Behavior |
| --- | --- |
| `add` | Creates a new identity, optionally linking up to twelve existing evidence references |
| `extend`, `qualify` | Add evidence or text, merge detail keys and retain the previous revision |
| `correct`, `supersede` | Store a replacement interpretation or decision with its correction basis and explicit current evidence |
| `withdraw` | Retire the authored finding with a reason, preserving native measurements |

For example, `{"op":"qualify","target":"f0","base":1,"text":"Apply only to the sampled period."}` creates revision 2. A second change against revision 1 fails. A different role can offer an independent interpretation. It cannot rewrite the first author's claim. A different measurement requires a new execution and evidence handle.

The worker applies changes serially in response order. Concurrent native lanes feed the existing ordered registration path. The overlap test submits two proposals made against the same base. There is no distributed locking or cross-worker merge. Limits include 64 changes per workspace, eight revisions per finding, eight detail keys, a 4,096-byte item ceiling and an approximately 65.5 kB live content budget.

### Continuity and disclosure

* A conversation expires 900 seconds after its last commit, subject to the active-work guard. Reset removes that conversation's state. The analytical archive holds at most twelve packets, 32 focus references and 4,000,000 serialized bytes. The automatic measurement view has a separate 2,000,000-byte limit. Current work can exceed what will survive. Retention prioritizes complete dependency sets.
* A finding history has a separate 16,000-byte checkpoint allowance inside the archive. Free text is eligible only with a fully retained, authorized analytical basis. Mixed source exposure, previous conversation exposure, unretained inputs, disputes and restricted evidence can prevent carryover. This deliberately limits reuse of even sound findings. Existing passage-specific rights still apply. Web navigation and private transcripts do not become historical finding text.
* A history handle such as `h0` is stable within the receiving turn. Long-lived identity inside the session comes from the original request and reference. Earlier findings return only when their complete analytical disclosure basis is live again. They get fresh local references, an origin link and unreviewed status. Old citations cannot qualify the next answer.
* Acquisition, registration, retention, discovery, current authorization, projection, explicit inspection and later use are distinct events. An address in inventory does not mean the role saw all rows. Inputs record reuse in calculations. Author links, Judge associations and delivery citations record declared uses. No receipt can prove the model's private reasoning.

## Working contexts and information exchange

```mermaid
flowchart LR
    subgraph Private[Role-local work]
        A[Analytics attempts and inspected pages]
        W[Web document window and kept IDs]
        P[Planner retrieval and guidance]
        J[Judge review and specific inspections]
    end
    A & W -->|Published changes| S[Shared workspace]
    P -->|Goals| T[Research state]
    J -->|Scoped assessments| T
    S & T --> F[Filter by role, grants and capacity]
    F --> A & W & P & J
    F --> O[Orchestrator brief]
    F --> C[Composer evidence and findings]
```

[Prompts](../../ballagent/prompts.py) builds a fresh role payload. Each role has its own last visible revisions, local guidance cache and operational feedback where needed. Analytics keeps the current tool sequence and sampled handles. Web Research retains a bounded inspection window. The runtime continues to share source constraints, catalog indexes and concise progress diagnostics. It does not forward an entire role exchange to the next role or collect hidden reasoning.

| Need | Existing reply or access mechanism |
| --- | --- |
| Discover | Current task view, native inventory, finding summaries, overflow handles and eligible history index |
| Inspect | Orchestrator `inspect` with refs, Planner `retrieve.artifacts` or `retrieve.assessments`, Analytics `inspect_artifact`, Web Research `compare` |
| Assess | Judge may inspect a table, historical operand or finding before responding. `findings` maps outcomes to native support. Optional `reviews` ties status and basis to an exact visible finding revision |
| Revise | Analytics and Web Research include `updates` on normal actions. New evidence is registered by the tool path |
| Synthesize | Composer can request one bounded inspection, for example `INSPECT f0:0` or `INSPECT t2:64`. Citations always refer to native evidence |

A [permitted individual observation](DETAILED_DATA_PROCESSING_POLICY.md) uses the same table handles as a summary. Analytics can read a preview, filter by column values or inspect an exact page and its SQL. Judge can check pitch order and missing measurements. Composer can retrieve a cited page after assessment. A missing statistical or chart binding leaves those rows available. The workspace retains the complete bounded table independently of these selections. On reuse the runtime checks current source and processor permissions and the active dependencies.

An explicit read takes priority over automatic suggestions. Fitting can reduce rows with offsets, omit redundant method text with a marker or report an omitted page by reference. Composer must have the full citation basis for an inspected finding. A missing basis produces a capacity diagnostic. A general assessment ID cannot expose the protected finding via a copied review. Before reservation, the model path rechecks projected finding versions, permissions and Composer citations. An intervening edit invalidates a stale view.

## Progress, assessment and recovery

```mermaid
flowchart TD
    U[Original requirements oN] --> T[Task]
    G[Planner supporting goals gN] --> T
    N[Native evidence and authored findings] --> J[Judge associations and reviews]
    J --> T
    T --> O{Orchestrator decision}
    O -->|Material gap| R{Evidence available?}
    R -->|Already acquired| I[Inspect or reassess]
    R -->|Further work feasible| P[Targeted retrieval or calculation]
    P --> N
    I --> J
    O -->|Sufficient or bounded stop| C[Compose]
    C -->|One feasible material review| O
    R -->|No productive path| B[Partial answer and continuation obligation]
```

[Task](../../ballagent/state.py) separates the original anchored requirements from Planner's optional `supporting` goals. Planner can retire `gN` entries without removing `oN` user obligations. At most eight supporting goals are active. Orchestrator can indicate `unresolved` outcomes and specify a focus even after a factual success. Clearing a hold with `addressed` requires a fresh explicit direct association or focused reassessment that still stands. An unrelated success cannot close it. Proposals, attempts, budgets, changed evidence, pending assignments and stop reasons remain part of the execution state. Repeated work on unchanged inputs is bounded.

Judge can support, qualify or reject one version independently of its native basis. A bad inference leaves sound inputs intact. A new revision needs its own review. For a shared population, identity or method defect the runtime follows affected dependencies. For a narrow output defect the [independence checks](../../ballagent/contributions.py) can preserve an exact projection of unaffected outputs. An opaque transformation may require a separate calculation. No general cell-level lineage is claimed.

The [six lifecycle probes](../../tests/test_artifact_lifecycle_audit.py) continue to exercise alias handling, joined observations, omitted or dependent results, final page fitting, local defects and post-execution normalization failure. The [earlier fixes](ARTIFACT_ARCHITECTURE_IMPROVEMENTS.md) remain active. Missing chart bindings do not prevent use of an authorized native measurement. Registration failure records a remedy without exposing unchecked cells. Analytics can retry with selected columns, a stable ordered page or a different representation. Planner can distinguish a limited projection from absent coverage, check Shared Knowledge or use a curated lookup before requesting new work. No extra classification call is required.

[Late recovery](../../ballagent/recovery.py) lets Composer signal a material problem such as `REVIEW o0 identity` before publishing. Orchestrator can reassess the existing basis or organize a focused extension within the remaining allowance. The same opportunity cannot recurse. Interruption checkpoints preserve newly unresolved objectives. When continuation is infeasible, the original evidence, temporal and source requirements travel with eligible outstanding work. Optional layout failures do not trigger research.

## Answer and visual delivery

```mermaid
flowchart LR
    U[Request and scope] --> C[Composer]
    F[Assessed findings and qualifications] --> C
    E[Native evidence and citations] --> C
    C --> A[Answer and reasoning]
    C --> S[Optional visual selection]
    E --> B[Check identities, values and scope]
    S --> B
    B -->|Compatible| V[Native visual components]
    B -->|Unsupported| L[Fallback or explicit graphic shortfall]
    A & V & L --> D[Research Desk delivery]
```

[Composer](../../ballagent/product_composer.py) can use supported and partially supported interpretations with current admitted references and explicit qualifications. It can explain the decisive contrast, assumptions and tradeoffs in the user's language. A later disagreement does not erase an independent comparison. Short explanations and direct measurements retain their own paths.

The [metric display service](../../ballagent/metric_labels.py) derives standard labels from checked operations and reviewed fields. A count of rows remains a row count. A mean of rates remains a mean of rates. SQL expressions and technical column names remain inspectable through the method and table. Custom labels can be supplied on eligible selectors. Unusable optional decorations are ignored. A supported single-table finding may nominate exact columns through `details.metrics`. Explicit choices, coherent small sets and the proven ranking criterion take precedence over arbitrary column order. See [presentation](../visual/PRESENTATION.md) for applicable component rules and multiple-table support.

The existing lineup and defensive checks continue to distinguish a batting order, historical experience, qualifying workload and a playable proposal. Identity and position lookups can use curated player and fielding facts independently of the offensive selection. No lineup-specific research form was introduced. No frontend redesign was required.

## Engineering references

These are source and documentation reviews. The Desk adds no framework dependency and takes no performance claims from those systems.

* [Anthropic’s engineering article](https://www.anthropic.com/research/multi-agent-research-system) describes independent contexts, scoped assignments and iterative synthesis. Its appendix recommends storing certain outputs separately and passing references to the coordinator. The Desk adopts that handoff for evidence. The article provides no basis for inferring Anthropic's internal storage schema, permission model or revision protocol.
* In Open Deep Research, [state definitions](https://github.com/langchain-ai/open_deep_research/blob/1b7d2e80db9faa586165c60e09096dbbfd483a64/src/open_deep_research/state.py#L55-L96) distinguish researcher messages and tool iterations from supervisor messages, brief and notes. [Supervisor tools](https://github.com/langchain-ai/open_deep_research/blob/1b7d2e80db9faa586165c60e09096dbbfd483a64/src/open_deep_research/deep_researcher.py#L225-L345) collect compressed findings while accumulating raw notes separately. [Compression and report generation](https://github.com/langchain-ai/open_deep_research/blob/1b7d2e80db9faa586165c60e09096dbbfd483a64/src/open_deep_research/deep_researcher.py#L511-L657) show where summarization and the final use of notes occur. The Desk uses compact findings with inspectable native sources. It skips the dedicated compression call and keeps local tool transcripts out of the shared findings.
* GPT Researcher’s [topic draft](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/memory/draft.py) and [report state](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/memory/research.py) separate review feedback from the assembled report. The [researcher](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/agents/researcher.py) collects selected evidence and the [editor](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/agents/editor.py#L64-L103) gathers independently researched sections. The [reviewer](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/agents/reviewer.py) can request changes and the [reviser](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/agents/reviser.py#L55-L82) retains the previous draft when a replacement is unusable. The [writer](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/agents/writer.py#L204-L213) applies targeted section changes and the [publisher](https://github.com/assafelovic/gpt-researcher/blob/4ba90d3d7280a5696f562b0bb24da476171c432f/multi_agents/agents/publisher.py#L106-L117) omits review excerpts from the delivered state. The Desk applies this separation to revisable contributions and delivery, without requiring a report outline or a reviewer loop for every question.
* Stanford STORM’s [information table](https://github.com/stanford-oval/storm/blob/fb951af7744dab086e34962e9bc6fe878e145f83/knowledge_storm/storm_wiki/modules/storm_dataclass.py#L58-L145) groups snippets by URL and retrieves a subset for [each section](https://github.com/stanford-oval/storm/blob/fb951af7744dab086e34962e9bc6fe878e145f83/knowledge_storm/storm_wiki/modules/article_generation.py#L33-L51). Its [article merge](https://github.com/stanford-oval/storm/blob/fb951af7744dab086e34962e9bc6fe878e145f83/knowledge_storm/storm_wiki/modules/storm_dataclass.py#L174-L207) maps local citations to article references. The Desk uses targeted evidence views and consistent source identities across projections. It needs neither an embedding index over private results nor per-section model calls.
* LangGraph’s [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) distinguishes shared channels, private channels and partial updates with per-key reducers. Private channels alone do not guarantee stream privacy. The [concurrency guide](https://docs.langchain.com/oss/python/langgraph/errors/INVALID_CONCURRENT_GRAPH_UPDATE) illustrates ambiguous parallel writes. The Desk uses explicit merge rules for additions and guards revisions against stale updates. The [persistence overview](https://docs.langchain.com/oss/python/langgraph/persistence) and [checkpointer guide](https://docs.langchain.com/oss/python/langgraph/checkpointers) distinguish thread snapshots, pending task writes and durable stores. The Desk keeps bounded conversation continuity separate from long-term knowledge. It has no durable mid-turn replay engine.

## Offline verification and cost of the handoff

The comparison used the preceding public source `036c41ad4c8629cb571533bf7be626450f5f94bc`, synthetic observations, disposable settings and interrupted network dispatch via mock transports. Both versions used the same actions. The [Analytics wire test](../../tests/test_research_efficiency.py) runs two independent aggregates, explicitly inspects both operands and joins them. The Expert / Medium replay measured the serialized HTTP request body and the compact UTF-8 JSON in the final user message separately.

| Measurement | Previous | Current |
| --- | ---: | ---: |
| Four complete request bodies, bytes | 76,619 | 81,015 |
| Dynamic user data, bytes | 28,685 | 26,541 |
| Automatic repeated pages | 1 | 0 |
| Repeated pages explicitly requested | 2 | 2 |
| SQL executions / inspection batches / model requests | 3 / 1 / 4 | 3 / 1 / 4 |

The final join produced identical rows. Analytics keeps the newest feedback, replaces earlier successful previews with available handles and uses compact schema guidance between successful steps. Dynamic data shrank by 7.5 percent. The expanded static instructions and schema outweighed that decline in the complete envelopes, which grew by 5.7 percent. The existing Sol developer-prefix breakpoint, policy-scoped cache key, variable user message and accounting path remain intact. The replay measures neither a cache hit nor billed tokens.

A second replay used the [recommendation handoff fixture](../../tests/test_shared_workspace.py) without a discretionary inspection. The table shows compact serialized role data immediately after prompt construction, excluding instructions and transport. Each column took eight calls and the same pair of SQL measurements. No acquisition had to be repeated.

| Role data in bytes | Previous | Current without updates | Current with two findings and reviews |
| --- | ---: | ---: | ---: |
| Semantic Interpreter | 115 | 115 | 115 |
| Orchestrator opening | 2,657 | 2,657 | 2,657 |
| Planner | 3,053 | 3,053 | 3,053 |
| Analytics, two calls | 5,296 | 5,281 | 5,281 |
| Judge | 2,828 | 2,831 | 3,257 |
| Orchestrator continuation | 4,583 | 4,444 | 4,969 |
| Composer | 2,187 | 2,190 | 2,527 |
| Total | 20,719 | 20,571 | 21,859 |

The extra 1,288 bytes relative to the current no-update path convey a supported recommendation, a rejected interpretation and the corresponding assessments. Composer receives only the supported one. An explicit Composer inspection adds a bounded follow-up by design. The counts are observations of these fixtures. They cannot predict how often a real model will publish useful findings, choose to inspect evidence or reach the right recommendation.

Other checks include [archive invalidation](../../tests/test_conversation_archive.py), [objective recovery](../../tests/test_objective_progress.py), [independent outputs](../../tests/test_contributions.py), [metric semantics](../../tests/test_metric_labels.py) and [the original audit](../../tests/test_artifact_lifecycle_audit.py). They exercise stale edits and permissions, synthetic source restrictions, incorrect identities and populations, calculation failures, capped storage, expiry, visual fallbacks and interruption. The [bounded runner](../../tools/offline_tests.py) isolates fixtures and removes provider configuration. The [Chromium smoke test](../../tools/visual_smoke.py) uses a loopback fixture worker.

## Limits and acceptance

The implementation provides scoped evidence exchange and recovery. It cannot guarantee sound statistical judgment, prove every causal claim, establish arbitrary Python dependencies, infer every custom label or keep all private intermediate work for a later turn. The archive is process-local. A reset, expiry, eviction or restart can require a fresh inquiry. Authored updates are optional, so an investigator can still produce only tables. The existing three research profiles and three effort levels remain available with unchanged allocations.

No paid OpenAI or DeepSeek inference, Search or Fetch was used for this campaign. Mock responses test control flow and data preservation. Independent live acceptance remains open for real research decisions, answer quality, visual relevance, latency, cache behavior and provider cost.
