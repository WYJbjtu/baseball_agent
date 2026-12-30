# Flexible research artifacts in the conversational Desk

This describes the implemented worker. The [earlier workspace report](SHARED_RESEARCH_WORKSPACE.md), [lifecycle audit](ARTIFACT_LIFECYCLE_AND_CONTRACT_AUDIT.md) and [research quality study](RESEARCH_QUALITY_AND_EVIDENCE_UTILIZATION.md) document earlier versions. The [detailed processing policy](DETAILED_DATA_PROCESSING_POLICY.md) governs observations.

## Audit of the running path

The ordinary streaming request enters [api](../../ballagent/api.py), takes an interactive profile and effort snapshot, and enters [delivery](../../ballagent/delivery.py). The worker calls [agent.ask](../../ballagent/agent.py). Every turn owns one [Run](../../ballagent/runtime.py) and one [Workspace](../../ballagent/workspace.py). Run.tables, results and passages refer to the workspace's native collections. The model proposes actions. Only tools register measurements. The object store, assessment ledger and individual working sets share a worker and have separate responsibilities.

| Former control point | Change and reason |
|---|---|
| Understanding discarded unfamiliar deliverables. Semantic instructions prescribed a taxonomy and derived baseball choices. | Intent, desired result, depth, subjects, material scope, assumptions, objectives and delegation can describe an unfamiliar task. Optional deliverables accept free descriptions. The interpreter still anchors requested results and continued obligations to actual user text. |
| A Contribution had short text and up to eight short string decorations. Only a specialist could edit its own note. | Revisions can hold any bounded JSON tree. Four roles can publish changes with a normal response. Old text, details and corrections use the same log. |
| Broad review and positive admission controlled all Composer visibility. | Judge can assess a visible path on a particular version. Composer can consider explicitly unreviewed research, including proposals, without granting it factual authority. A native defect still propagates through its actual dependencies. |
| A late OrderChoice, select_order, permutation, name choice or position repair contract could consume a complete decision call, then lose the decision on a missing selector. | Removed the mandatory selector and repair path. Researchers can make or revise decisions whenever useful. Composer writes the answer and may supply display arguments. No optimizer chooses a lineup or a strategy. |
| An order label could force extra Analytics work even after a successful measurement. | Removed that intervention. Exposure, positional scarcity, eligibility and workload remain available as methodological advice. Other advisory labels can affect guidance, the fast path and optional editorial checking. |
| A checked component supplied information needed for final delivery. | A supported choice can be communicated with ordinary cited prose or a Markdown table. Identity, slot, duplicate, rule and experience checks remain at relevant presentation and continuity boundaries. Missing display fields do not invalidate native evidence or reopen an objective. |

### Architecture

~~~mermaid
flowchart TD
  U[Desk request and selected history] --> S[Semantic Interpreter]
  S --> O[Orchestrator]
  O --> P[Planner]
  O --> A[Analytics]
  P --> A
  P --> W[Web Research]
  O --> C[Composer]
  A --> N[Native evidence registry]
  W --> N
  O <--> F[Versioned research objects]
  P <--> F
  A <--> F
  W <--> F
  N --> J[Judge]
  F --> J
  J --> L[Requirement and objective state]
  J --> R[Revision and path reviews]
  L --> O
  R --> F
  F --> C
  N --> C
  L --> C
  K[Shared Knowledge] --> V[Role-specific views]
  V --> O
  V --> P
  V --> S
  V --> A
  V --> W
  V --> J
  V --> C
  C --> T[Article and citations]
  C --> B[Optional checked display adapters]
  T --> D[Desk reply]
  B --> D
~~~

The arrows show possible exchanges. Coordination can send a self-contained explanation straight to writing, delegate a measurement or knowledge lookup, or ask for a plan. Evidence may need a new association instead of another query. One specialist can request help from the other. Earlier revisions, feedback and unmet obligations inform a changed plan. Role-local navigation, recent tools, retrieval caches and working context stay separate. There is no transcript broadcast.

## State and authority

[Task](../../ballagent/state.py) owns the question and original user spans, source and period constraints, verbatim outcome IDs (oN), supporting goals (gN), job registry (j0 for the investigation and jN for assignments), outstanding material dependencies and assessments (aN). An objective describes the intended result. It cannot grant access or rewrite user text. Planner can add or retire gN goals. Orchestrator can flag a missing dependency even with successful intermediate measurements. A later direct association must resolve that gap before it can be cleared. The existing evaluators update state from evidence and role decisions. A successful computation, object of a particular shape or compatible graphic cannot establish correctness.

Each fN has a non-reused turn-local ID, a revision starting at 1 and an ordered log. The first entry identifies creation. Each snapshot records author, operation, topic, optional description and basis, task and requirement associations, and native evidence. Runtime side tables retain permission dependencies and assessment metadata. Links pin the versions of other objects and their transitive dependencies. Last operation determines whether an object is current or withdrawn. Only the latest live version is projected. A proposal need not cite a measurement or claim to satisfy any requirement. Runtime-provided IDs are validated in association fields. A similarly named field under content carries no authority.

### Lifecycle

~~~mermaid
stateDiagram-v2
  [*] --> Working: add
  Working --> Working: append, set, merge, remove or link
  Working --> Reviewed: assess visible revision or path
  Reviewed --> Working: edit or replace
  Working --> Working: stale proposal refused, refresh
  Reviewed --> Reviewed: further assessment
  Working --> Withdrawn: withdraw
  Reviewed --> Withdrawn: withdraw
  Working --> Article: provisional context
  Reviewed --> Article: assessed scope
  Reviewed --> Checkpoint: eligible authorized closure
  Checkpoint --> Working: rebind in selected conversation
  Article --> Display: optional compatible selector
  Article --> [*]
  Withdrawn --> [*]
~~~

## Authoring and reading

[Contribution and ResearchReview](../../ballagent/domain.py) are the wire definitions. Analytics, Web Research, Planner and continuing Orchestrator responses accept an optional updates array. The model chooses topic, keys, language and shape. The following synthetic fragments are parts of three normal responses. Assume the first receipt returned f0 at revision 1 and the first edit succeeded.

~~~json
{"updates":[{"topic":"broadcast notes","content":{"segments":[],"working_title":null},"requirements":["o0"]}]}
~~~
~~~json
{"updates":[{"op":"append","target":"f0","base":1,"path":["segments"],"content":{"angle":"late change","confidence":"tentative","checks":[false,null]},"evidence":["t0"]}]}
~~~
~~~json
{"updates":[{"op":"set","target":"f0","base":2,"path":["segments",0,"checks",0],"content":true,"evidence":["t1"],"basis":"Checked the period against the original records."}]}
~~~

An author can replace that angle entirely, compare different choices or keep an incomplete collection. The runtime does not require a count, a vocabulary or a shape for any topic.

| Operation | Behavior |
|---|---|
| add (default) | New handle. Omit target and base. Explicit null counts as content. |
| append | Add a single JSON value to an existing list. |
| set | Insert an object field, replace an existing list element, or replace the tree at an empty path. |
| merge | Shallow update of an existing object. Each supplied key replaces the corresponding value. |
| remove | Delete a field or list element. Deleting an element shifts later review paths along with the remaining items. |
| link | Associate existing evidence or version-pinned fN dependencies. Cycles are refused. |
| extend, qualify | Add text, decorations or references to a note. |
| correct, supersede | Replace the whole snapshot with a basis and the intended associations. |
| withdraw | Last editor can retire the whole version with a basis. Historical snapshots and native facts remain intact. |

A text-only note can start a tree using a root merge or append. An explicit null is an existing value and needs set before collection edits. All edits require target and base. A path is a list of exact object keys or nonnegative zero-based indices relative to content. [Tree operations](../../ballagent/research_content.py) cannot touch the envelope. Updates commit in order on the single writer. The first successful edit advances the revision. Even disjoint stale edits must be resubmitted against the current value. There is no implicit rebase. A failed mutation leaves other accepted operations and the tool request intact. The writer receives bounded receipts with version or error and, on conflict, current revision. Malformed optional operations are isolated during parsing. A link that already points to rejected work is refused before commit. The complete enclosing tool call must still be valid JSON.

Native evidence uses tN for tables, rN for native observations and pN for retained passages. Web can associate wN from blocks retained on that action. Explicit nested ref or $ref handles must also occur in evidence or links. Other strings are inert descriptions. An authored statistic never overwrites an observation or serves as a SQL operand, Python input, browser record or authoritative citation. For identity and scope, prefer matching dictionary terms such as player_id, retro_id, team, game_pk, gid, season, game_type, game_date and position where relevant. Other useful optional concepts include sample, population, denominator, uncertainty, alternatives and unresolved issues.

The worker allows eight mutations per response, 256 accepted versions per turn, 64 versions per object, 96 KiB per snapshot and about 2 MiB of serialized history. Trees are limited to 16 levels and 8,192 nodes. Strings have a 4,096-byte bound. There is no expression evaluation. Native limits and full methods remain separate. Roles automatically receive fitted current objects and overflow handles. For a large tree the page interface returns exact path/value pairs with next_offset, in insertion and list order. A role may inspect a complete small object or a page using its normal tool. Existing role call limits can constrain paging.

| Role | Discovery and inspection |
|---|---|
| Semantic Interpreter | Receives compact guidance alongside scope and selected continuation context. No mutable prior workspace or new tool authority. |
| Orchestrator | Inspect refs and an optional offset on continuation. Preserve material gaps and update choices with the same decision. |
| Planner | retrieve.artifacts maps handles to offsets. retrieve.assessments inspects assessments. Add updates with a retrieval or assignment. |
| Analytics | inspect_artifact with input_artifacts, offset or individual pages. Attach updates to a calculation, help request or finish. The incoming action can cite only already registered results. |
| Web Research | compare with optional compare_offset. Attach updates while retaining authorized evidence. The public search query is separate. |
| Judge | inspect maps handles to offsets. reviews can name id, revision, optional path, status and basis alongside native findings. |
| Composer | INSPECT with handles and offsets, for example INSPECT f0:0 t0:64. Use citations associated with admitted evidence and preserve partial scope. |

### Assessment and failure isolation

[Assessment](../../ballagent/assessment.py) checks native availability and dependency defects. [Answer](../../ballagent/answer.py) updates the requirement ledger with accepted associations, qualifying notes, withdrawals and coverage. Judge can support, qualify, identify partial support, mark tentative, unsupported, incorrect, unresolved or superseded, and explain why. A review must match a revision actually projected to Judge. On a paged tree it can address a visible leaf. A new revision loses whole-object endorsement. Disjoint path reviews can survive a path edit and carry their original revision and assessment ID. Whole replacements, a changed linked object or a shared defective measurement require reconsideration. A bad explanation does not retract a good measurement.

For Composer, uncited or unreviewed content is context for judgment. A positive review cannot promote a missing native citation. A rejected whole object is withheld. Scoped exceptions stay visible with the object and can downgrade its assessment. A current supported or partially supported interpretation with admitted references can supply a citation_insert. This expands to a verified set of appendix numbers only. It never substitutes authored measurements. The runtime cannot prove the truth of arbitrary natural-language claims.

An author should keep independently sourced conclusions separate when they need independent retraction. A whole native dependency is deliberately conservative. The code does not infer all dependencies between different keys in arbitrary prose. Link the relevant object when deriving another conclusion. A stale linked version makes a dependent object unavailable until replaced. Duplicated work, stale updates, tool rejection, incorrect interpretation, missing evidence, exhausted resources, source restrictions, and display failures have different events and remedies. The optional general late review request remains available for a material missing association. There is no mandatory review after every edit.

## Shared Knowledge and presentation

[Operational knowledge](../../ballagent/knowledge_operations.py) is a versioned in-memory extension of [Shared Knowledge](../../ballagent/knowledge_runtime.py). Existing baseball guidance, playbook, reviewed statistical methods and the [M1 dictionary](DATA_DICTIONARY.md) remain available. M1 uses the sealed edition and its paired index. There is no operational database copy, indexing process or migration of production records.

* k0 describes the update and review interfaces derived from the Pydantic definitions. k1 suggests vocabulary. k2 catalogs the live selectors, placement and fallback. Individual pages derive required and optional parameters and nested types from presentation.SPEC. Conditional requirements and adapter behavior have reviewed descriptions. The last page identifies additional renderer layouts without direct live selectors.
* The version includes a digest of the serialized pages. A change in the live selector set requires a catalog review. Tests compare selector fields and browser exports. Prompt fitting gives shared work and evidence priority over supplemental pages. On ordinary eligible calls the role receives a compact orientation. Composer can also receive the catalog and relevant detail directly.
* Planner can request a guidance key in retrieve.method, Analytics and Web through retrieve_context, Orchestrator through refs, Judge and Composer through inspection. Guidance grants no access to observations. The active source and processing policy still governs retrieval. Set BASEBALL_OPERATIONAL_KNOWLEDGE=0 at startup to disable the extension. Unset it to reactivate. The sealed data and index selections remain unchanged.
* [Composer](../../ballagent/product_composer.py) receives the question, assessed scope, relevant current trees and available references. It can give a short answer, a comparison, a proposal, a narrative, a qualified partial answer or an illustrated explanation. If a particular selector needs row numbers or player IDs, its optional [presentation adapter](../../ballagent/presentation.py) can dereference a supported integer array by artifact, revision, path and optional member field. The full array must have been shown to Composer and cite the relevant table. Identity, sample, measurement, duplicate and applicable role checks remain at binding time. No arbitrary JSON tree is passed through as a rendered record.
* [Visual delivery](../../ballagent/visual_delivery.py) separates requested and delivered scope. An incompatible optional component may be omitted, and a bad optional metric can be dropped where the same identity and scope bind. Supported narrative survives. A requested missing graphic is a delivery limitation. A compiled payload and a browser rendering receipt are different evidence. See [presentation](../visual/PRESENTATION.md).

## Access, retention and migration

Only the runtime assigns metadata. The permission basis conservatively includes accessible native inputs at write time even if an author omits a citation. Read checks revisit that basis, the current processing mode, explicit references, link versions, defects, source constraints and any imported closure. Authorizations are rechecked against the exact projected trees before model reservation. This lets a user-defined field be called rows, id or author without converting it to a native table or system metadata. [Processing](../../ballagent/processing.py) checks native views and the serialized request independently. For external documents with facts-only permissions, the worker remembers document window coordinates even when a role retains no passage. The delivery check compares proposed wording and authored visual labels with those windows. This lexical safeguard can catch copied spans and quotations. It cannot establish whether a paraphrase is accurate. Neither a visual reference nor a model claim authorizes file access, SQL writes, source retrieval, raster bytes or executable code.

The [conversation store](../../ballagent/stores.py) and [history checks](../../ballagent/continuity.py) keep bounded, session-local history. A conservative subset of assessed, native-only objects can be retained when the entire exposure basis is retained and reauthorized. Links and embedded handles that cannot safely travel are omitted. The runtime rebinds a retained object to current evidence handles, removes old job and requirement associations and makes a deep copy in the new turn. The researcher can revise that copy from the imported revision. Previous warnings travel with the affected paths. The current revision needs a fresh whole-object assessment for Composer, including through links. A local edit or withdrawal cannot change the earlier conversation. Imported copies are excluded from new checkpoints. A later turn may need to consult the source conversation or recompute a comparison. Reset and expiration still apply. Turn logs are in memory. There is no distributed writer, permanent cross-session object graph or unrestricted historical search.

Upgrade by restarting the application with the code and the selected serving pair. There is no conversion of persistent data or accounting. Existing note fields still work on the new writer. Older engineering reports describe the retired contracts for historical comparison. The seven cognitive responsibilities, provider selection, effort policy, generation budgets, finalization reserves, cancellation and Finish Now remain in the normal worker. No active model receives hidden reasoning from another call.

## Verification

Run the bounded suite with `python3 tools/offline_tests.py`, the client checks with `node --test tests/client.test.cjs` and the installed Chromium fixture with `python3 -m tools.visual_smoke`. The tests include [arbitrary trees and incremental decisions](../../tests/test_flexible_artifacts.py), [role request interception and knowledge synchronization](../../tests/test_operational_knowledge.py), [native and authored history](../../tests/test_shared_workspace.py), [detailed processing](../../tests/test_detailed_processing.py) and [provider controls](../../tests/test_full_reasoning.py). Browser fixtures and intercepted requests do not measure live judgment. Operator test manifests, model answers, payloads, costs and method traces remain outside the public export.

### Operational observations

The released operational pages have version `operations-1:2cab91cce412a8ba`. The integration checks exercised both activation and disabled operation against the same serving selection. Independent read-only checks matched the 16 reviewed relations and 465 field names and types across the installed M1 years. A time-qualified analytical input can use exact field names and reviewed statistical credit labels without designating a publisher. The [source tests](../../tests/test_source_handoff.py) include separate explicit publisher restrictions. This is a narrow disambiguation. Other ambiguous phrases can still be misunderstood.

For visual requests, a generic instruction can accept a compatible plot, including a delivered Python figure. An explicit graphic family, subject binding or required panel still has its own checks. Pixels alone cannot verify a season or identify a player. An incorrect semantic interpretation can produce a missing-component receipt even when the reader can see a useful figure. Review the native delivery and the browser receipt separately.

For the live evaluation, questions, profile, effort, code identity and rubric were frozen before paid use. Development, held-out and independent correction checks used the normal streaming API, separate conversations except for explicit follow-ups, live DeepSeek Standard with Medium effort, local read-only tools and active accounting. Independent numerical checks used the sealed data separately. Reviewers counted interrupted and unsuccessful turns. Private records preserve delivered text and component payloads. The evaluation did not exercise paid Web acquisition.

| Batch | Attempts | Fully satisfactory | Useful including fully satisfactory | Unsuccessful |
|---|---:|---:|---:|---:|
| Development | 2 | 1 | 1 | 1 |
| Held out | 6 | 1 | 4 | 2 |
| Independent checks after corrections | 4 | 1 | 2 | 2 |
| All versions | 12 | 3 | 7 | 5 |

The sample missed both reference targets. The final version received only one of these turns. No production success rate follows from this experiment. Eleven new objects were recorded, nine with structured content. Five objects received twelve edits. A model developed a provisional proposal during ongoing analysis. In another case, one role preserved the useful comparisons, described a denominator error and handed the same object to a second role for correction. A later review covered the revised object and Composer received it. On a separate investigation, failed updates left other accepted changes intact.

One development worker failed during a source change. Restart the parent and workers together after installation and avoid editing a running checkout during evaluations. Two investigations lost their evaluation process before terminal delivery. A false publisher constraint blocked another investigation and propagated to its follow-up. That routing defect was corrected and a fresh measurement succeeded. Live follow-up quality remains unestablished. Tests cover the revised conversation copy and source isolation.

Remaining risks include long waits for inference, malformed structured replies, failure to maintain an object, incorrect use of a limited result as a population, artificial rank differences due to floating point, and statements inconsistent with a correct table. The runtime supplies checks and local context. It does not verify every expression of professional judgment, tactical feasibility or statistical interpretation. Broader independent testing and more complete detection of contradictory prose are future work.
