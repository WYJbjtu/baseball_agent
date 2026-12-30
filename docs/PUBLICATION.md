# Public source snapshot

The designated remote is [WYJbjtu/baseball_agent](https://github.com/WYJbjtu/baseball_agent), `main`. The local V2 development line is **not** a suitable upstream Git history: the 198 commits reachable at baseline `0e38a4c` include evaluation transcripts, session captures and machine-specific notes. Deleting those files on the tip would leave their ancestors reachable. The first publication therefore starts with a reviewed, parentless commit in a **separate repository**, not a branch descended from that history. Local development history remains intact.

The implementation commit is `e53fffce3d02553c6914030608e571aea120ad8d`. The publication commit's **`Development-Revision:`** trailer identifies the exact subsequent development revision including documentation and captures. Use `git log -1 --format='%H%n%B'` on the initial public commit to see the public SHA and the corresponding private revision. A private SHA is an identifier, not a Git parent or a remote that collaborators need to fetch.

## Flexible research artifacts

This source update starts on public `2c01f0a0a3955e4e2b91a82750dcc524bd5455f2`. The [engineering guide](engineering/FLEXIBLE_RESEARCH_ARTIFACTS.md) describes the worker and its limitations. New modules are `ballagent/research_content.py` and `ballagent/knowledge_operations.py`. New synthetic checks are `tests/test_flexible_artifacts.py` and `tests/test_operational_knowledge.py`. Other changes are edits to existing source, tests and guidance. Keep the private harness, question manifest, answers, operational records, source data, sealed indices and usage ledger outside the export. The separate public commit identifies the development checkout through its trailer alone.

## Intent, delivery and presentation update

This reviewed source sync starts at public `60774eb44290c90f2683f6cf09f4791267197f17`. Additional public files are `ballagent/editorial.py`, `ballagent/populations.py`, `tests/test_editorial.py`, `tests/test_populations.py` and [the editorial review](engineering/EDITORIAL_REFINEMENT.md). Other differences are reviewed changes to tracked runtime, browser, tests, smoke checks and documentation. Keep private development history, run questions, replies, screenshots, operator scripts, fixture caches, usage records and serving files out of the public history. The separate public commit carries the exact local `Development-Revision:` trailer. Source publication does not establish product acceptance.

## Comprehensive audit update

This sync starts at public `7b2fb8f3e492b3e44d191d88db04cea887d56c26`. Export only reviewed differences on the separate public parent. New code includes the isolated DuckDB worker, grouped pivot validation, dated order and name support and the optional private name-index builder. New tests cover interruption, permission carryover, SQL projections, grouped extrema, web navigation, dated orders and aligned throws. New documents are [the audit](engineering/V2_COMPREHENSIVE_AUDIT.md), [workbench review](engineering/WORKBENCH_AUDIT.md), [retrieval review](engineering/RETRIEVAL_AUDIT.md) and [club and lineup guide](visual/LINEUPS.md).

Only UTF-8 source, synthetic tests and documentation are included. Club badges use project text and CSS. No new photographs, register exports, article text, sealed partitions, model outputs, questions from private runs, session captures, ledgers, environment settings or operational records are included. The public commit identifies the private source through its trailer alone. A public source sync makes no release-readiness or deployment claim.

## Dynamic visual answers update

The next reviewed sync is based on public `953dc902a7a89245c31ba1dbdd2e9e719622c310`. Use the new public commit’s `Development-Revision:` trailer for the exact source revision, not a private Git parent. In addition to changes to existing shareable files, the reviewed additions are `ballagent/{presentation,portraits,spatial}.py`, `tools/{portrait_population,prepare_affiliations}.py`, `tests/test_{presentation,spatial}.py`, `docs/visual/{SPATIAL,VERIFICATION}.md`, 13 cropped `docs/screenshots/live-*.png` component captures and 775 hash-named WebP derivatives with attribution. The supplementary affiliations contain selected club/year facts and public revision links, not article text. Roster responses, source thumbnails, review workspaces, private overlays, inference records and full browser turns are not export inputs. See [verification](visual/VERIFICATION.md) and [attribution](../ATTRIBUTION.md).

## Visual delivery follow-up

The follow-up starts from public `5f94ba651ad97c245bac3321321b6c9e393d0303`. New shareable files: `ballagent/visual_delivery.py`, `tests/test_visual_delivery.py` and [the delivery review](visual/DELIVERY.md). Other changes are to existing runtime, UI, test, verification tool and documentation files. No new captures, datasets, catalog assets, logs, local scripts or receipts. As before, the public commit identifies the reviewed source by trailer only.

## Semantic interpretation and adaptive investigation

The next reviewed update starts at public `37ceb63614d307de5834e1d1c8bc2ca5976cce74`. New shareable paths are `ballagent/semantic.py`, `tests/test_semantic.py`, `tests/test_partial_synthesis.py`, `tests/test_visual_scope.py` and the [engineering report](engineering/SEMANTIC_INTERPRETER.md). The remainder are changes to existing public code, synthetic tests, setup examples and documentation. The report summarizes observations and aggregate estimates; private comparisons, actual conversations, provider responses, runner scripts, diagnostics and operational records are not export inputs. The development revision belongs in the public commit trailer only.

## Investigation completion and editorial delivery

This reviewed update starts at public `2947a22dbfbc1cef46a087ced97ff196284557a4`. New shareable paths: `ballagent/identity.py`, `ballagent/sql_lineage.py`, `tests/test_identity.py`, `tests/test_investigation_completion.py`, `tests/test_player_profiles.py`, `tests/test_workbench_lineage.py` and the [investigation review](engineering/INVESTIGATION_COMPLETION.md). Other changes are to existing public runtime, browser, offline smoke-test and documentation files. No new packaged data or media. The reviewed report contains public baseball examples and aggregate verification observations, not request text, saved responses, traces, screenshots, methods from live sessions or account records. Export the reviewed changes only; the development revision is a trailer, not a Git ancestor.

## Analytical playbook and pitch-source review

This update starts from public `03a191857fa4b4670ad2eb3ccba105b4fb9c4d58`. New shareable paths: `ballagent/knowledge_assets/playbook.json`, `tests/test_analytical_playbook.py`, [the aggregate data profile](knowledge/PITCH_DATA.md) and [the research comparison](engineering/ANALYTICAL_PLAYBOOK.md). The other changes are edits to existing public product, browser, verification and documentation files. No new datasets, captures or private indices. The comparison describes the tasks and aggregate checks, not actual request text, saved responses, profiling or model logs, private scripts, connection information, account records or unreviewed history. Use a `Development-Revision:` trailer on the separate public history as before.

## Private multi-grain data foundation

This update starts from public `6bd621e4dd7ef1f35d8eacbf4e30a7a6347e6c68`. New shareable paths are `ballagent/foundation{,_catalog,_logs,_names,_reader,_store}.py`, `tests/test_foundation{,_guidance,_logs}.py`, `tools/{audit_foundation,check_edition}.py` and `docs/engineering/{DATA_FOUNDATION_UPGRADE,FOUNDATION_AUDIT,FOUNDATION_LOGS}.md`. Other changes are reviewed edits to existing runtime, browser, public guidance, example flags, visual smoke checks and documentation. The report contains aggregate checks and reproduction instructions, **not** the staged edition. No upstream ZIPs, private projections or registers, raw stores, serving files, SQLite databases, manifests, source receipts, operator paths, actual model messages, transcripts or evaluation scripts are export inputs. The publication commit points back by `Development-Revision:` only.

## Local serving selection

This update starts from public `4cc01b8dfcb61e5ce1cfdb6a6450a18232d87f3f`. The only new shareable path is `ballagent/serving.py`. Reviewed edits cover the launcher, product startup, loopback status, browser source text, synthetic tests, example comments and operator documentation. Do not export the operator file, prior settings, provider configuration, logs, status responses, turns, usage records, data or index. The separate public commit records `Development-Revision:` only.

## Research yield and statistical delivery

This review starts from public `6ab92bcc7ec44fd24155bab6fbb62ce0c1b8a0ed`. New shareable files: `ballagent/sql_release.py`, `ballagent/statistical.py`, `tests/test_{aggregate_release,research_yield,statistical_visuals,subject_discovery}.py` and the [engineering report](engineering/RESEARCH_YIELD.md). Other edits are to existing public runtime, browser, tests and documentation files. The report describes aggregate observations and costs, not actual conversations, model output, private scripts, screenshots, traces, databases, usage records or configuration. Publish only the reviewed paths from the committed revision on the separate public history, identified by the `Development-Revision:` trailer.

## Architecture, model and context study

This sync begins at public `a03491171a46d8fa3bdf4feaf1030e531b1dccb2`. Export the [engineering study](engineering/ARCHITECTURE_MODEL_CONTEXT_ABLATION.md), this note, `tools/ablation.py`, `tools/ablation_{single,decision,composition,scores}.py` and the four corresponding synthetic `tests/test_ablation_*.py` files. Keep private schedules, evaluation questions, keys, local configuration, source data, generated answers, images, traces, ledgers and development history out of the export. Record the source revision through the `Development-Revision:` trailer on the separate public parent. This publication leaves runtime and startup behavior unchanged. Independent product acceptance remains open.

## Evidence reliability and controlled provider study

This sync starts on public `658b16acbfc6fc19fb7063e3e7bd677ba47282bf`. The additions are `ballagent/{comparison,processing,providers,responses}.py`, `tools/provider_{smoke,reconcile}.py`, five synthetic test modules for comparison, local source scope, processing, OpenAI and study allocations, the [reliability review](engineering/EVIDENCE_COMPARISON_RELIABILITY.md) and the [provider study](engineering/OPENAI_PROVIDER_AND_CROSS_MODEL_STUDY.md). Other edits are to existing runtime, browser, tests, ablation utilities, README and this file. Preserve separate corrections, integration, experiment and follow-up commits on the public parent with development trailers. No new data or media. Never export local secrets, operator profiles, private schedules, grading packets, prompts, submitted SQL, provider responses, usage databases, account information or development ancestry.

## Local model substitution and evidence processing

This update starts on public `6fb1869d1545e2c39db7e1b5927f583f25bdab6d`. New shareable paths are `ballagent/sql_observation.py`, `tests/test_{research_hardening,retained_measurements,substitution_budget}.py` and the [engineering report](engineering/FULL_CAPABILITY_MODEL_SUBSTITUTION.md). Other changes cover existing product, test, study and documentation files. Preserve the provider, independent reliability, measurement, operational and follow-up changes as separate commits on the public parent with development trailers. The report contains aggregate findings and instructions. Omit private job schedules, prompts, answer keys, analysis code from investigations, figures, traces, independent evaluation scripts, receipts, settings, licensed source files and all ledger and account material.

## Interactive models and historical evidence

Start from public `4e558d07f05d9382294b321bd7e4a4786a8b1ffd`. The reviewed additions are `ballagent/interactive.py`, `ballagent/continuity.py`, `tools/offline_tests.py`, synthetic tests in `tests/test_{accounting_isolation,bound_delivery,conversation_archive,independent_analysis,interactive,measurement_recovery,scheduler_isolation}.py` and the [integration report](engineering/INTERACTIVE_MODELS_AND_ARTIFACT_CONTINUITY.md). Other changes cover existing public code, client, smoke and study tools, README and this procedure. Include the operator configuration code only. Exclude private configuration, permissions, paths, accounting data, data editions, local checks, responses, screenshots, traces and private ancestry. Use the exact source trailer for each public commit.

## Research efficiency and baseball decision quality

The reviewed sync starts on public `84763dd5e80d0b3a83617f06d636d119efbe0e4a`. Add only `ballagent/{credits,decisions}.py`, synthetic `tests/test_{data_credits,decisions,offline_tests,research_efficiency}.py` and the [engineering report](engineering/RESEARCH_EFFICIENCY_AND_DECISION_QUALITY.md) alongside reviewed changes to existing product code, playbook, tests, tools and documentation. The comparison includes aggregate totals and synthetic measurements only. Exclude private revisions as parents, credentials, operator settings, usage files, prompts and responses from investigations, replay payloads, evaluation material, source archives, captures, local test environments and generated assets. Preserve the separate changes on the public parent with one exact `Development-Revision:` trailer per commit.

## Defensive data and baseball knowledge

Start from public `aadf0bb9a009c1404502202ea7dad4028754b053`. The reviewed additions are `ballagent/{assignments,foundation_fielding,savant_catalog,savant_defense}.py`, `ballagent/wiki_assets/baseball.json`, `tools/check_fielding.py`, synthetic `tests/test_{assignments,baseball_guidance,fielding,savant_defense}.py`, the [engineering report](engineering/DEFENSIVE_DATA_AND_BASEBALL_KNOWLEDGE.md) and the [authorized import guide](engineering/SAVANT_DEFENSE.md). Other changes update existing product code, reference assets, synthetic tests and documentation. Publish only reviewed source and aggregate checks. Keep archives, manifests, registers, verified data, indexes, private probes, serving selections, comparisons, permissions and account records local. Use the separate public parent with a single `Development-Revision:` trailer.

## Offline component library

Start from public `cdeb82dfa28304176e4d59a2ef5bf2f890817730`. Reviewed additions are the three browser modules `scorecards`, `field` and `pitch` in `ballagent/ui`, their matching CSS and `-examples.js` files, `ui/assets/club-eras.json` within the package, `tools/prepare_clubs.py` and the [component guide](visual/COMPONENT_LIBRARY.md). Other changes cover existing browser assets, the loopback asset allowlist, documentation and offline checks. Examples use selected public game facts, existing project assets and synthetic data. No new images, official marks, private records, individual tracking rows, screenshots or investigation material. Use the separate public parent and one exact development trailer.

## Read-only artifact lifecycle audit

Follow public `cc05fe134d72df2607d7f5038eef90a19244ac8e` with the [audit](engineering/ARTIFACT_LIFECYCLE_AND_CONTRACT_AUDIT.md), `tests/test_artifact_lifecycle_audit.py`, README link and this note. Preserve the separate development trailer. The tests create synthetic records in the existing offline harness. Exclude actual traces, operator investigations, model transcripts, local data, account material and private ancestry. No change to research contracts or runtime behavior.

## Research desk, visual library and artifact lifecycle

Start from public `9a077dccc8f424f9827d8786922eaf84e3fff18a`. Preserve the three stages and a separate exact development trailer on each public commit. The reviewed additions are `ballagent/{marks,contributions,enrichment,observed_keys,position_lookup,recovery}.py`, `tests/test_{library_adapters,marks,bounded_views,contributions,position_lookup,research_recovery}.py` and the [architecture report](engineering/ARTIFACT_ARCHITECTURE_IMPROVEMENTS.md). Other changes cover existing runtime, presentation, browser modules, offline tests and documentation. Exclude private artwork and rights registers, operator configuration, records, ledgers, review scripts, trace files, data editions, browser captures and local development parents. Synthetic swatches are generated inside tests.

## Persistent data mart and database dictionary

Start from public `f2a5d1c6a724a9b9c3b82aa22de73c7135e2ee02`. Preserve four stages on that separate history with one exact `Development-Revision:` trailer per commit. The reviewed additions are `ballagent/{data_dictionary,mart,mart_build,mart_catalog,mart_check,mart_identity,mart_release,mart_schema,mart_sql}.py`, synthetic `tests/test_mart_{dictionary,serving,sql}.py`, the [operating guide](engineering/PERSISTENT_DATA_MART.md) and the [generated schema reference](engineering/DATA_DICTIONARY.md). Other changes cover existing runtime, tests and documentation. The documents include statistical definitions, aggregate verification findings and edition fingerprints. Keep private source archives, mappings, partitions, manifests, SQLite files, operational settings, receipts, temporary probes, ledgers, model requests and private ancestry out of the export.

## Shared research workspace

The reviewed update starts at public `036c41ad4c8629cb571533bf7be626450f5f94bc`. New shareable files are `ballagent/workspace.py`, `ballagent/metric_labels.py`, `tests/test_shared_workspace.py`, `tests/test_objective_progress.py`, `tests/test_metric_labels.py` and the [workspace guide](engineering/SHARED_RESEARCH_WORKSPACE.md). Other edits cover tracked runtime, presentation, tests and documentation. Keep archive ownership, workspace integration, visual semantics, inspection coverage and documentation as separate changes on the public parent with exact `Development-Revision:` trailers. Only aggregate synthetic measurements belong in the guide. Exclude live questions, private findings and evidence, intermediate files, replays, configuration, accounting, serving data, browser captures, credentials and development ancestry. Publication does not establish independent live acceptance.

## Research quality and evidence utilization

The reviewed source update starts on public `b6c66c232e9a8f5d82294b0162c33cea1546b1ac`.
It preserves bounded diagnostics, then updates statistical interpretation, SQL release checks,
research handoffs and decision recovery. New files are `ballagent/model_errors.py`,
`tests/test_model_diagnostics.py`, `tests/test_method_review.py`, `tests/test_release_recovery.py`,
`tests/test_cross_source_investigation.py`, `tests/test_research_handoff.py`,
`tests/test_decision_recovery.py` and the
[engineering review](engineering/RESEARCH_QUALITY_AND_EVIDENCE_UTILIZATION.md).
Other changes are reviewed text edits to existing application, browser, test and documentation
files. Keep stages separate with a `Development-Revision:` trailer on each public commit.
Only synthetic traces belong in the shared verification examples. Exclude operator records,
queries, provider responses, configurations, credentials, serving files, temporary probes,
browser packages and development history. The source sync makes no claim about live model performance.

## Detailed data processing

The reviewed base for this sync is public `main` at `484e90481f490c5c6ded90f258dec84085342213`. The first stage updates application text, the analytical playbook and regression tests. It removes the retired `ballagent/sql_release.py` and `ballagent/sql_observation.py` modules and adds `tests/test_detailed_processing.py` with synthetic provider requests. The second stage updates the README and documentation and adds `docs/engineering/DETAILED_DATA_PROCESSING_POLICY.md`. Both stages have separate development revision trailers.

Keep installed observations, source archives, the knowledge index, private settings, accounting, local probes, browser traces and development ancestry outside the public clone. Recheck the exported project with disposable fixtures.

## Full DeepSeek reasoning

Start from public `main` at `5899e1cb75dda25d052ff152874af5fa77ed718c`. The first stage updates role settings, spending preflight, the browser allowance warning, the composition stress utility and synthetic tests. The second updates documentation and commented configuration examples. The only new files are `tests/test_full_reasoning.py` and the [reasoning policy](engineering/FULL_DEEPSEEK_REASONING.md).

Use one exact `Development-Revision:` trailer per stage on the separate public history. Exclude private configuration, operator limits, actual requests, provider responses, account records, traces, test environments and serving data. Verify both trees with disposable offline fixtures.

## Repeat a reviewed export

From V2, use an empty staging directory and a committed revision. The following allowlist is the first export, **not** continuing approval for future additions inside these directories.

```bash
set -eu -o pipefail
umask 077
dev=$(git rev-parse --verify HEAD)
stage=$(mktemp -d)
git archive --format=tar "$dev" -- .env.example .gitignore README.md ATTRIBUTION.md \
  pyproject.toml uv.lock start-local ballagent 'tests/*.py' tests/client.test.cjs 'tools/*.py' \
  docs/ARCHITECTURE.md docs/DEVELOPER_SETUP.md docs/PUBLICATION.md \
  docs/engineering/WORKBENCH_SECURITY.md docs/engineering/VISUAL_PRODUCT_FOUNDATION.md \
  docs/knowledge/BASEBALL_WIKI.md docs/knowledge/SHARED_KNOWLEDGE.md \
  docs/visual docs/screenshots | tar -xf - -C "$stage"
```

1. Review every staged filename, added text, binary type and image/attribution. Never export operator configuration, private datasets, DBs, prompts containing private examples, ledgers, receipts, conversations, evaluation traces or dependency/cache directories. The code's role instructions and synthetic tests **are** part of the product. Historical campaign utility code is retained for inspection; private pins and clearance files are intentionally not supplied or reauthorized. The only packaged Parquet files are the three credited, digest-checked Retrosheet projections. Test the exported project independently.
2. For a **future** sync, clone the target's public `main` separately and compare it with the staged tree. Bring in reviewed changes, reconcile concurrent edits and explicitly inspect deletions. Never copy `.git`, pull private ancestors, or push from the unsanitized checkout. Commit on top of the public branch with the new `Development-Revision: <dev>` trailer. Do not overwrite collaborators' changes.
3. Verify the push URL and remote tip first. Review `git diff --cached`, author/signing identity, and all commits not yet public. Push only `HEAD:refs/heads/main` (no tags, force or mirror). Verify using `git ls-remote` and a separate clone or GitHub tree read. No public deployment or listener is needed.
