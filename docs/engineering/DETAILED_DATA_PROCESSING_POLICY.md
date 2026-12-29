# Detailed baseball data in personal research

The operator authorizes the Research Desk to use installed baseball observations and curated statistics for personal research and inference with the configured model processors. The unit of analysis follows the question. For example, one recorded pitch can establish its measured velocity. Estimating a pitcher's typical velocity requires a defensible population and attention to missing measurements. Judge assesses those claims separately.

This authorization governs application behavior. It changes no third-party license and grants no redistribution rights. Keep source attribution, source-specific terms and private installation files intact. See [attribution](../../ATTRIBUTION.md) and the [workbench security guide](WORKBENCH_SECURITY.md).

## What changed

The previous SQL Release policy required the application to recognize an aggregation and its lineage before many successful results could leave local storage. Even an accurate measurement could become inaccessible after an unrecognized join or grouping. The following paths have been retired.

* Removed `sql_release.py`, `sql_observation.py`, the native and intermediate result blockers, aggregation witnesses and the complementary-sample ledger. The runtime no longer compares successive queries to suppress a difference of one observation.
* Removed SQL declassification through `aggregate_input` and `aggregate_release`, along with singleton suppression in native measurements, rankings and aggregate tools. Reconstructing an authorized observation from permitted samples has the same processing status as reading it directly.
* Removed aggregation repair instructions, automatic hiding of detailed methods and the requirement for a recognized grouping key or statistical binding. Direct projections, row selection before reduction, DISTINCT, CTEs, subqueries, joins, UNION, conditional calculations, windows, ranking, ordering and limiting can all yield usable evidence.
* Kept calculation and display metadata in [SQL lineage](../../ballagent/sql_lineage.py). Missing bindings leave the original columns, values and method available for review. A detected mismatch between a pivoted statistic and its qualifying count raises a methodological warning. An incompatible chart can be skipped independently.

The [earlier quality review](RESEARCH_QUALITY_AND_EVIDENCE_UTILIZATION.md) describes behavior at the revision it audited. Its aggregation remedies are historical. Offline edition activation in `mart_release.py` is a separate operation.

## Source and processor permissions

The ordinary shared `research` configuration applies one set of source and processor checks to Light, Standard and Expert. Light uses DeepSeek Flash. Standard uses DeepSeek Pro for Semantic Interpreter, Planner and Web Research, and Flash for the remaining roles. Expert uses GPT-6.2 Sol. The seven roles, three effort levels, cache boundary, usage settlement and existing account limits are unchanged. The legacy `existing` DeepSeek configuration also permits detailed measurements under its grants. The narrower `common` evaluation configuration still limits access to Daily Logs without linked identifiers.

* The runtime binds only available relations for the request's source and years. Identity predicates still require grounded identifiers. Retrosheet coverage, credits and linked-log permissions, identity lookup and the season identity projection retain their checks. The private register and underlying archives are outside the SQL catalog. Optional defensive sources require their own verified processor permissions.
* Model-eligible Shared Knowledge, permitted originals, search metadata and scoped Fetch content retain their individual controls. Permission to use a measured pitch conveys no permission to send another source's text.
* Restrictions follow dependencies through SQL, isolated Python, figures and conversation reuse. A genuine `local_only` input stays restricted after grouping. Its inventory entry can identify the restriction without transmitting cells or methods. A revoked grant can block retrieval entirely.
* [Processor checks](../../ballagent/processing.py) validate shared projections and their origins before dispatch. They check requested rows and methods against registered tables and verify the serialized provider envelope before reservation. Current permissions and conversation ownership apply again to historical evidence.

## Read-only execution

[SQL tools](../../ballagent/sql_tools.py) parse and validate each scope and render one allowlisted read query. Writes, schema changes, attachment, COPY, arbitrary file readers, secrets, extension commands and extra statements are outside the grammar. The trusted adapter opens verified, read-only Parquet descriptors, checks sealed partitions and schemas and binds year-filtered Arrow data. Temporary views and intermediate calculations live in an in-memory DuckDB connection. External I/O, replacement scans, extension autoload and installation, and disk spill are disabled. The worker locks configuration and enforces time and memory bounds.

[Generated Python](../../ballagent/sandbox.py) receives selected JSON tables. A separate Linux interpreter runs in isolated namespaces with a cleared environment, read-only runtime mounts, private temporary storage, seccomp and resource limits. It has no production mounts, host credentials or network access. An unavailable sandbox disables this execution path. Data maintenance, acquisition and activation remain offline operator tasks. M1 keeps PostgreSQL and native DeepSeek search disabled.

## Storage, inspection and assessment

The [Shared Research Workspace](SHARED_RESEARCH_WORKSPACE.md) registers bounded tables with their column names, native values in the existing scalar representation, method, inputs, source relations, selected years, version and available edition seal. SQL dates use ISO strings. Decimal expressions use the existing floating-point conversion. Use integer operands or a text projection when a decimal representation must be preserved exactly. The [dictionary](DATA_DICTIONARY.md) supplies units, coverage, grain and aggregation semantics.

Analytics can choose curated season data, game and fielding records, plate appearances, ordered pitches, custom SQL, isolated Python or an existing artifact. The updated instructions and analytical playbook preserve warnings about denominator choice, missing data and joins that multiply observations. The playbook is versioned separately from the installed knowledge index.

Analytics receives a preview and can inspect selected columns, filtered rows and pages by handle. Judge can inspect the underlying rows and SQL before assessing a conclusion. Composer can inspect cited evidence during synthesis. Contributions and their revisions, assessment scope, requirement and objective states, recovery and role-local contexts continue to use native references. A role need not copy the table into a finding. A successful query alone establishes no conclusion about scope, significance or causation.

| Limit or diagnostic | What the Desk does |
| --- | --- |
| SQL result capacity | Up to 40 output columns, 2,048 rows, 512,000 serialized row characters and 300 characters per text cell. Overflows produce a capacity receipt without registering a partial result. Select columns or use a stable, uniquely ordered LIMIT and OFFSET. |
| Normalization | Incompatible cells or ambiguous output names need a suitable cast or distinct aliases. Execution errors and post-execution registration failures have separate diagnostics. |
| Model context | The default preview fits up to ten rows within its size budget. Explicit table inspections can request up to 64 rows at a time. Roles have separate budgets. Shortened pages carry offsets or omission information. The full bounded table remains available in the workspace. |
| Retention | The conversation archive has a 4,000,000-byte and 32-table budget with dependency checks. Large groups, expiry, eviction, reset or restart can require a fresh query. |
| Execution and resources | Processing restrictions, capacity and normalization receipts, reduced projections, skipped visual components and provider failures are distinguishable. HTTP status reporting and provider accounting remain in place. |

## Verification and limits

* On `edition-20261229-m1`, deterministic read-only queries returned one row from each of the 16 relations. The paired `knowledge-20261229-m1.sqlite3` passed a read-only audit of 15,620 active records. The generated 465-field dictionary matched the checked-in document. A three-relation join reproduced a complete seven-pitch plate appearance in order with a previous-pitch window. Ranking, a derived speed conversion and a separate summary agreed. Isolated Python independently reproduced the converted peak from the registered sequence and retained its dependency. A 2,049-row result hit capacity. One scan timed out during concurrent testing and passed on retry with the same limits.
* [Intercepted HTTP requests](../../tests/test_detailed_processing.py) exercised a single pitch and the last row of a 120-row synthetic result under each profile. The Analytics, Judge and Composer requests contained actual values. The tests also checked historical inspection after a profile change, grant withdrawal, separate conversations, an unsupported chart and mock accounting.
* Negative controls covered SQL mutations, arbitrary files and attachment, Python writes and credential access, invalid sources, output limits and stale references. Sealed serving files and the paired knowledge index were verified again after the local queries. Source archive metadata and accounting were compared before and after.
* The development checkout and isolated public export each passed all 1,938 Python checks with `python3 tools/offline_tests.py` and eight JavaScript checks with `node --test tests/client.test.cjs`.
* Chromium checks on both copies used a disposable fixture for interactions, including cancellation, Finish Now and follow-ups. The ordinary loopback Desk was checked without submitting a question. No paid OpenAI or DeepSeek inference was used.

The SQL dialect and resource bounds still limit some analyses. Role selection, statistical judgment and live answer quality cannot be inferred from intercepted requests. Native visual components retain their own requirements for units, grain and provenance. A result without a compatible visual remains available for evidence-based prose and further analysis.
