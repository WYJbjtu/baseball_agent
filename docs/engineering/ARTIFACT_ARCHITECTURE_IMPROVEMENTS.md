# How the desk keeps and revises research

The [lifecycle audit](ARTIFACT_LIFECYCLE_AND_CONTRACT_AUDIT.md) describes the previous release. Its [six synthetic probes](../../tests/test_artifact_lifecycle_audit.py) now check the revised outcomes. This change keeps the existing seven roles, workbench and conversation store. No warehouse migration, additional relation, new service or mandatory research form is involved.

## Before

```mermaid
flowchart TD
    A[Native execution] --> N[Normalize]
    N -->|Outside limits| X[Tool error]
    N --> W[Worker registry]
    W --> J[Judge and outcome ledger]
    J -->|Whole artifact defect| Z[Withdraw descendants]
    J --> M[Small analytical memo]
    M --> H[History and browser views]
    W --> P[Role previews and inspections]
    P -->|Fit context| C[Composer]
    J -->|Factual closure| C
    C --> B[Specialized bindings and selectors]
    B -->|Missing decision input| D[Partial delivery with no outstanding factual request]
```

A large dependency chain could be lost before it reached the archive. Fitting the final prompt could erase a successful inspection. A supported factual outcome could coexist with a missing decision and no request to continue it.

## Now

```mermaid
flowchart TD
    A[Execute and normalize] -->|Accepted result| W[Worker registry with native origins]
    A -->|Cannot register| R[Receipt and narrowing advice]
    R --> P[Planner and authorized tools]
    P --> A
    W --> V[Bounded role views and requested pages]
    V --> J[Judge assesses contributions by outcome]
    J --> D[Separate output defects where independence is proven]
    D --> J
    J --> E[Versioned findings and optional descriptions]
    E --> O[Orchestrator]
    O --> C[Composer]
    C -->|One material dependency signal| O
    O -->|Reassess| J
    O -->|Targeted work if feasible| P
    C --> T[Supported answer and outstanding obligations]
    C --> G[Optional compatible graphics]
    J --> K[Retain complete eligible chains]
    K --> H[Bounded conversation archive]
    K --> M[Smaller automatic memo]
    K --> B[Cited browser pages]
    H -->|Checked retrieval and fresh handles| W
```

### What counts as an artifact

A native SQL or Python result, an archive measurement, a sourced passage and a supported conceptual finding retain their own representations. An assessment can associate several of them with one request. Subjects, period, scope, methods, measurements, evidence, findings, selections, assumptions and uncertainty are useful when material. A definition need not have a number. An aggregate need not identify a game. A player selection need not have a corresponding picture.

The runtime issues request-local handles, associates trusted methods and inputs, records source and processing information, and computes native table digests. It owns assessment IDs, previous-turn origins, visibility and dependencies. Only native tools can supply measurement bodies. A retained `request:tN` identifies an origin. A displayed `hN` addresses a specific history view. Retrieval restores eligible inputs with fresh `tN` handles, retaining the mapping to the original method's inputs.

### Enrichment, corrections and decisions

Judge can add up to six [optional annotations](../../ballagent/enrichment.py) in a verdict. Each describes a reference under a short topic and can link up to six additional assessed references. For example, an offensive result and independent fielding evidence admitted for the same selection may be associated under a topic such as `position_usage`. A later description with `replace` supersedes the prior entry on that target and topic. The runtime assigns the revision, authorship and origin links. The original rows, SQL, digest and prior assessment remain intact. A new calculation receives a new handle.

Descriptions are bounded plain text, treated as Judge interpretations. They confer no authority to run code, change provenance, release a source or support a finding. A missing common assessment, dispute, private basis or missing access can suppress a description. Cross-turn retention is intentionally narrow. It requires the complete eligible table-only exposure to fit and be recheckable. The window is at most eight entries and 8,192 compact bytes per target, within the worker packet limit. Linked origins must be authorized and visible again. Up to four current notes fit into unused role space. Mixed-source annotations can remain request-local. Corrections never restore a superseded note just because the correction cannot be projected.

The existing decision history records delivered choices, their supporting refs and subsequent amendments. An amendment can preserve individual selections and change only assignments. Supersession of a finding uses the assessment delta and replacement evidence. Describing a correction alone cannot withdraw a defect or make an incomplete decision playable.

## Six losses and their remedies

| Audit mechanism | Behavior and boundary |
| --- | --- |
| Different output aliases changed the decision | Tagged branches use the proved participant column. Direct projected keys follow the native field through aliases. A label such as `position` alone grants nothing. |
| Join or regrouping lost the statistical adapter | [Observed dimensions](../../ballagent/observed_keys.py) travel together by source instance through supported SQL projections, CTEs, joins and groupings. A retained input requires exact typed tuple membership and its original digest and ordinal. Unchanged dimensions can survive even when an aggregate needs separate methodological review. |
| The automatic memo limited later access | A selected table and its eligible inputs are packed before deriving the smaller automatic view. Available history slots can expose dependency operands for fresh review. |
| Final fitting discarded inspected values | Requested pages precede automatic samples. Preserve offset, whole rows or addressed values, continuation and citation information where possible. An omitted page keeps its handle and a capacity diagnostic. |
| One defect withdrew every contribution | A scoped defect quarantines the mixed result. A provably independent projection can still be assessed. Shared or uncertain dependencies remain withdrawn. |
| Execution succeeded but registration failed | A normalization receipt identifies the stage and a safe correction. No result handle or finding is issued. A smaller operation can succeed without repeating the failed one. |

### Native facts, statistical meaning and display

Execution, registration, availability, interpretation, support for an inference and compatibility with a graphic are separate checks. A repeated join can inflate a sum while preserving the identities and positions actually observed together. Key tracing cannot validate that sum. Judge still evaluates filters, populations, weighting, comparisons and applicability. Ambiguous origins, independent sides of self-joins, computed constants, unsupported branches and private inputs cannot supply inferred pairings. Existing stricter metric, date, game, measurement and chart bindings continue to apply.

For an incorrect application of a sound observation to one outcome, Judge can mark that association irrelevant or incomplete. For a defective measurement or interpretation confined to named outputs, [the runtime](../../ballagent/contributions.py) checks the native single-source aggregate and rejects ambiguity, overlapping calculations and improper targets. The mixed result remains available as provenance with affected outputs identified. An existing or fresh full-row projection of sound columns must use one input and match the original typed row multiset. Filters on the bad value, reordered calculations that change membership, combined sources and opaque transformations cannot establish this independence. Population, method, identity, permission and unresolved defects withdraw the full affected chain. Historical retractions propagate to prior decisions, dependent handles and browser pages. A derived page with evicted dependencies is conservatively dropped on a retraction.

This is deliberately narrower than universal cell lineage. More complex sound results may need a fresh independent calculation. No successful SQL statement certifies its own meaning.

## Ownership, access and inspection

| State | Where to look |
| --- | --- |
| Stored | The worker registry during execution. At commit, the existing conversation archive owns the retained research packets, including authorized ancestors. |
| Discoverable | Current inventory and a bounded history index. Direct handles come first. Spare slots can address eligible earlier inputs. |
| Accessible | Retrieval checks the current session, source, processing scope, invalidations and dependencies. An inventory description grants no access. |
| Retrieved | Explicit history imports and inspections. A dependency may be available as a method only. Access to a derivative never grants its private parent. |
| Projected | The role's final byte-bounded payload. The projection event distinguishes handles, metadata, values and methods. A requested page can still need a narrower inspection. |
| Used | Assessed mappings, inline citations, components and recorded choices supply different evidence of use. They cannot establish which tokens a model considered. |

[Closure fitting](../../ballagent/artifacts.py) reserves 65,536 bytes for packet metadata within the 4,000,000-byte compact UTF-8 history budget. It keeps complete eligible input chains and excludes local-only bodies. The conversation holds up to 12 packets with up to 32 focus references in total. The automatic current memo is derived separately under its existing conservative 2,000,000-byte JSON budget. The existing bounded earlier-measurement carryover remains separate. The browser retains cited focus tables for up to three requests and 4,000,000 bytes. A closure can still exceed available space or be evicted. A worker omission records `retention_omitted`. Neither previews nor method references become substitutes for the omitted population.

[ConversationStore](../../ballagent/stores.py) still owns per-conversation isolation, deletion and the 900-second idle expiry. Restarting the process clears in-memory conversation data. No permanent research database or private intermediate archive was added. The existing source restrictions and processor checks remain active, including for reuse and visual compilation.

[Planner](../../ballagent/planning.py), [Judge and Composer](../../ballagent/prompts.py) prioritize requested native pages when fitting context. A wide row may yield a resumable path/value sample. The response identifies omitted methods or values. Unavailable access, an omitted projection and an empty query result have different meanings. Role limits and the Sol prompt cache protocol are unchanged.

## How recovery works

* For optional or inapplicable details, keep the supported answer. Skip or simplify the graphic. A display shortfall has its own delivery status.
* For a partial projection, inspect the existing handle, method, narrower column set or next offset. For an earlier table, consult the history index and recover its authorized inputs before repeating work.
* For missing identity or scope, use the directory, linked lookup, another admitted source or a better scoped calculation. The catalog and observed fields help distinguish an unqueried relation from unavailable coverage. A missing binding alone cannot establish absence.
* For failed execution use the tool diagnostic. For a completed operation outside normalization limits, `result_unregistered` reports the tool, stage and a bounded remedy. Narrow the output, aggregate, cast unsupported cells or omit an oversized figure. Identical cached attempts do not rerun. The existing 2,048-row, 40-column and 512,000-character encoded result checks remain. No unchecked cells or partial measurement are published. There is no spool for paging a failed registration.
* When permission or coverage excludes a source, respect that restriction and use independent eligible results. When the issue remains genuinely unresolved, preserve the original request anchor and useful partial results. This triage uses existing evidence, deterministic events and role judgment with no per-artifact classification call.

### A factual verdict and a finished decision

Planner retains the original requirements and can add scoped research work. Judge assesses evidence. Orchestrator controls further acquisition and completion. Composer normally delivers the result directly. At an eligible sufficient-evidence handoff with remaining planning, time, tool and provider capacity, Composer can signal one material dependency for a specific outcome. A complete control line such as `REVIEW o0 method` is held out of the stream. A failed experience-based order can also report missing defensive coverage after ordinary corrections.

The [recovery path](../../ballagent/recovery.py) hands that signal to Orchestrator. It may stop, ask Judge to reassess existing evidence, or send Planner the gap. Composer has no independent acquisition loop. For a named outcome, a focused reassessment must explicitly associate direct support, or a new assessment must contribute direct evidence for that outcome. An unrelated new table cannot resolve it. A playable order must actually be completed and delivered. An unfinished decision persists as an anchored obligation independently of the supported observations. Direct fast paths and exhausted budgets may end with a partial result. There is no extra approval step on every answer.

## Local identity and position lookup

Analytics can use [lookup_positions](../../ballagent/position_lookup.py) on the permitted linked edition. For example, a previously measured batting cohort can supply the ID set.

```json
{"tool":"lookup_positions","years":[2025],"input_artifacts":["t0"],"query":"fielding"}
```

Use one unambiguous verified MLBAM key or supply up to 32 IDs through `player_ids` under the ordinary identity checks. An explicit subset must belong to the cohort. Membership filtering prevents duplicated input rows from multiplying workload. The generated SQL follows the same source rules, receipts, review, credits and caching as other workbench queries.

* The grouping keys are MLBAM and Retrosheet IDs, season, competition, club and position. Display names depend on available authorized mappings. A missing label can leave a stable ID.
* Fielding shows distinct games, team starts, disagreements with reported starts, defensive outs and the share of outs within that player, ID mapping, season, competition and club. The share is null when total outs are zero. A player can appear at several positions in one game. Use the stated workload basis when describing relative use. No unconditional primary or secondary label is assigned.
* Set `query` to `logs` for separate DH games and original lineup participation. A DH appearance establishes no defensive assignment. Workload supplies no grade, permanent eligibility, OAA or FRV.

A proposed order can combine batting candidates with independently admitted position evidence. An identity-only binding from observed pitch or plate-appearance batter keys carries the source row while omitting unsupported metrics, team, matchup and season claims. An explicit lineup year filters experience by observed year, game date or a single matching source year. Without an explicit year, the intended period, competition and team scope require methodological review. Distinct players, position coverage and the applicable DH or pitcher rule remain structural checks for playable proposals. Pure rankings and batting sequences retain their separate semantics.

## Verification and limits

Run `python3 tools/offline_tests.py`, `node tests/client.test.cjs` and `python3 -m tools.visual_smoke` in the prepared environment. The [bounded view](../../tests/test_bounded_views.py), [contribution](../../tests/test_contributions.py), [recovery](../../tests/test_research_recovery.py) and [position](../../tests/test_position_lookup.py) tests include synthetic negative controls, real local query execution and scripted role replies. The browser tests use an isolated worker. They check mechanics and permissions. They do not estimate live model decision quality.

See the [component library](../visual/COMPONENT_LIBRARY.md) for installed mark coverage, available Composer adapters and gallery-only examples. A visual is an optional projection of authorized facts or a clearly described proposal. It cannot supply missing evidence.
