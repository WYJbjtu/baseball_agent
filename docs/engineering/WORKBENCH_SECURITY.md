# Workbench security: operator checks

The normal deployment is a **single trusted operator on loopback**, not a public notebook. A browser question, model-generated program, retrieved page, result cell and proposed MLBAM ID are all untrusted. Only the runtime chooses destinations, opens source files and assigns artifact handles.

| Boundary | What crosses | If a check fails |
|---|---|---|
| Model → SQL engine | One parsed, allowlisted SELECT over named logical relations. The runtime renders the checked tree, applies source/year scope and enforces result bounds. The PG connection verifies its fixed reader role; DuckDB has no external I/O. | Return a bounded tool error; narrow/repair the query. Never execute the original SQL string as a fallback. |
| Application → generated Python | Selected JSON tables on stdin. An isolated system interpreter with fixed library mounts, seccomp and resource limits returns bounded JSON or a validated PNG. No model/DB credentials, project tree, network or host interpreter fallback. | Return unavailable/timeout/error. Use `BASEBALL_PRODUCT_PYTHON=0` to opt out. Do not grant extra capabilities or mount home directories to make a script work. |
| Local data → model processor | Logical field semantics, eligible knowledge records, identity candidates and bounded previews or requested pages of authorized observations and summaries. Visual roles may receive a revalidated PNG from a registered Python result as an inline data URL; no model-supplied image URLs, filesystem paths, uploads or external images. Composer additionally requires an admitted result. A selected original must have the appropriate source and model-processing permissions. | Leave data local. A useful search title is not a factual excerpt; a verified directory match is not proof of a relationship. |
| Search → publisher | Public search terms and bounded lead metadata. An exact approved host, safe path, public address, robots/policy checks and specific processing/quotation grants are required for an original. | Stop on holds or restrictions; do not change identity, route or address to get around them. Operator overrides are not evidence of underlying permission. |
| Web Research → DeepSeek tools (opt-in) | Fixed POST paths and public terms; Fetch requires a discovered ref, a distinct provider-content authorization and a successful robots preflight. No chat-managed browsing. | Refusals and holds still stop access. A provider excerpt is not an original, and cannot substitute for one or enter source memory. [Details](../DEVELOPER_SETUP.md). |
| Backend → browser | Admitted artifacts for that cookie, thread, producing request and reference. Local operator can inspect method/rows. No client-provided history or cross-thread artifact listing. | Missing/expired/wrong-session handles do not return data. Never expose port 8765 or forward it to an untrusted user. |

### Sealed Parquet bindings

The [edition builder](DATA_FOUNDATION_UPGRADE.md) is offline operator code, not callable by a role. Verify hashes offline, keep the root trusted, immutable and outside the checkout, and restart on a new edition. A digest is an integrity check, not a signature. At runtime the directory listing is not proof: `archive.relation_file` opens bounded regular files relative to a checked directory descriptor with no final symlink traversal. For marked editions it checks the sealed catalog, relation, partition stamp and physical schema. `foundation_reader` binds only a closed field list over those handles; no model-supplied paths, globs, source-discovered columns or hidden prose. SQLGlot gates access to logical relations only, not underlying Arrow registrations. Each arm is year-filtered before joins. M1 disables PostgreSQL and native DeepSeek search. A compatible schema does not confer permission to process its contents.

Private names and linked logs are separate opt-ins. Name lookup yields bounded identity candidates and labels. The scoped `player_identities` relation exposes a season projection. The underlying register remains private. Linked logs additionally require the existing Retrosheet source checks. Their dependencies retain the source restriction across SQL, Python and conversation reuse. Never assume a current source grant from an older table. Review authorization for the specific local files and model processing independently of code availability.

### Read-only analytical execution

The SQL compiler validates each scope and regenerates a single query. It rejects writes, DDL, attachments, extension commands and arbitrary file access. The DuckDB worker binds trusted Arrow inputs in memory, disables external access, automatic extension loading and disk spill, then locks the configuration. Query time, memory and result limits apply to individual records and summaries alike. Python receives selected tables as JSON in a separate namespace with read-only library mounts and private temporary storage. It cannot open the production files.

### Who can inspect a result

The [detailed data processing policy](DETAILED_DATA_PROCESSING_POLICY.md) permits bounded model access to installed analytical observations for the operator’s personal research. A single recorded pitch, a window over a sequence and a grouped calculation all use the same result registry. Analytics may inspect a result or reuse it in SQL and isolated Python. Judge reviews the actual method and scope. Composer receives selected evidence with citations. Statistical bindings help interpret results and validate visual components.

Processor and source restrictions follow each input. A genuinely restricted `local_only` table has an opaque inventory entry. Its rows and methods stay out of model context, citations, figures and conversation reuse. Grouping it or computing a Python derivative grants no new access. For shared research, the runtime checks grants before serialization and verifies the outgoing envelope before reservation. An oversized result needs a narrower query or stable pagination. A context limit can reduce a preview without changing the registered table or its permissions.

See [detailed result tests](../../tests/test_detailed_processing.py), [source checks](../../tests/test_processing.py) and [artifact reuse](../../tests/test_workbench_lineage.py).

### Operator checks

`./start-local` should serve only `http://127.0.0.1:8765/`. Read `/api/status` in the desk first. A verified sandbox status is a successful **startup self-test**, not certification against hostile tenants. PG min/max dates are not a completeness guarantee; a permitted index does not prove that a publisher can be read. Diagnostic traces can contain user questions, methods, scoped rows, leads and excerpt references; keep them local and review before sharing. Daily accounting is not a prompt log. Never paste credentials or non-public information into a search query.

See [implementation limits](../ARCHITECTURE.md), [source policy](../../ATTRIBUTION.md) and [browser/API controls](../visual/PRESENTATION.md). The existing campaign holds and retired evaluation permissions are not development credentials.
