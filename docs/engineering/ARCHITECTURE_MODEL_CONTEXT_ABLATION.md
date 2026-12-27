# Baseball Agent V2 architecture, model and context ablation

December 27, 2026 · Engineering study · Independent acceptance remains open

## Decision in brief

Keep the production architecture in place. The clearest opportunities are to recognize the intended local source, compute comparisons at the correct statistical grain and keep the selected measurement consistent through writing. Test selective reasoning on difficult comparison decisions. The study does not justify a general model upgrade, longer prompts, another approval stage or a permanent consolidation of the seven roles.

* **Coordination has a cost.** The single Flash investigator saved 17 sends versus seven Flash roles on ten primary conversations. Its matched quality result went from one win and nine ties to two losses and two ties on four harder repeats. The apparent advantage over heterogeneous production changes model assignment as well.
* **Decision quality depends on the operation.** Direct models got 3 of 16 margins right on current comparison packets. Low reasoning got 15. Supplying precomputed contrasts to direct models also yielded 15. Getting the margin right did not guarantee choosing the right team or evidence.
* **Capacity did not explain the context result.** Extra history reduced exact evidence references in direct generation even though the essential payload survived. Low-reasoning Flash preserved them at all three sizes. This measures use of supplied context within the tested range.
* **The first failure matters.** An exclusive local-source request was blocked before planning in all three arms. A separate demanding statistical task succeeded in all three. In fixed-evidence trials two ordinary articles contradicted their accurate charts about the smallest gap. Both source interpretation and composition can fail independently of autonomous research length.

Production delivered 7/10 full and 8/10 useful answers on the primary panel. Seven Flash roles delivered 9/10 and 10/10. The Flash investigator delivered 10/10 on both measures. On a separate comparison of six of these cases, all-Pro had no logged schema errors yet repeated a denominator error. Relative to all-Flash, elapsed time was 3.9× and estimated cost was 4.5×.

The tables distinguish original held-out answers, repeatability, selected follow-ups and component diagnostics. Only the primary panel was used for the initial comparison with the product thresholds.

## Freeze and scope

The experiment began December 27, 2026 on local development revision `40d226c862dab223183e25a5cc3807a71fda8450`. The public main tip verified before the first trial was `a03491171a46d8fa3bdf4feaf1030e531b1dccb2`. Its development trailer and the runtime source in a fresh clone matched. Work ran in a separate study worktree. No production module, startup default, operator configuration, schema, source grant, production prompt or production model allocation changed.

The local launcher’s serving verification selected the sealed December 23 r2 edition and matching knowledge index. Its seven analytical relations cover 8,502,933 Statcast decisions in 29,098 games from April 5, 2015 through September 14, 2026. Daily Logs extend through October 28, 2026. Date spans describe observations. They do not establish that every game is present. The harness verifies the serving seal and knowledge fingerprint at startup and preserves the operator's normal source preflight, ledger and holds. PostgreSQL and native DeepSeek search stay off. Permitted standalone Search and Fetch, retrieval, entity resolution, restricted SQL, isolated Python, artifact inspection, assessed memory and verified presentation remain available in every full-product arm.

The hypotheses were that coordination can either lose information or catch errors, capability can differ by task and effort, accepted context can still be misused, state can degrade over successive decisions, and composition alone can corrupt correct findings. Each comparison below tests a narrower prediction. Product answer grades and component probes have different denominators.

## Design and grading

* **A and D** used two development conversations for integration, then ten held-out conversations per primary arm, fixed before the first acceptance call. Three short, four medium and three long cases varied language, fact retrieval, team and player scope, ranks, repeated measurements, temporal coverage, charts, conditional denominators, cross-source joins and follow-up identity. One explicitly requested a fallback on insufficient coverage. It remains in the original ten. Count the two-turn case once, with an empty initial store and ordinary assessed memory between turns. Each other job starts fresh. The private harness loads the panel for verification. The delivery worker receives the request and ordinary prior state without the answer key.
* **Staging** used a seeded shuffle (4031), alternating production and matched seven-role allocations in one pass, the complementary allocation in reverse order, and a rotated order for the investigator. Two concurrent lanes at most. Real UTC, provider load and cache state vary. The single-investigator development check finished before its acceptance block. The three long cases and one chart comparison have fresh repeats with rotated order. Six designated cases also ran with one all-Pro attempt each. Two additional long investigations were frozen separately before scoring, one statistical sensitivity study and one revised cohort followed into another source. These supplements do not change the initial panel or retroactively replace hard cases.
* **Evidence checks** used independent read-only relations, game and pitch keys, an adjacent-row self-join, participant-level credits, directory and editorial records, plus independent Arrow scans and Python reductions for the supplements and fixed packets. These calculations are independent of model-generated queries. Shared source errors remain possible. Raw private questions, numerical keys, ledgers, actual replies, per-send records and traces stay outside published history.
* **Scoring** used shuffled random IDs, the article and compiled components, a frozen case rubric and answers calculated separately. A model-based reviewer graded against these facts without arm labels. The primary panel, the six-case model comparison supplement and both composition blocks received second independent reviews. The remaining blocks had one reviewer. The trace review used arm labels. Graders saw the A/D evidence appendix as delivered, while E isolated the article and visuals. The style of an answer could still give clues to its origin. These are reference-based engineering grades. Independent product acceptance remains open. Exact counts, correct populations, selection, units, directions, claims, requested presentation and all explicit deliverables are required for full credit. Rounding tolerance is half a displayed unit, with case-specific allowances for disclosed subtraction of rounded inputs. A correct substantive subset without central error earns partial credit. Wrong central claims and missing answers score zero. Useful includes full and partial. Thresholds remain **80% full and 90% useful**. Wins, losses and ties use the three-level ordinal grade paired by case and repetition. Repeats share questions and do not supply independent evidence of generalization.
* **Diagnostics** associate role inputs, visible table handles, complete versus partial previews, executed methods, validation feedback, assessment dispositions, model completion, final text and verified selectors by turn. The earliest material deviation is the first evidenced error that explains a bad delivery. A recovered malformed call may cost time without causing the defect. Contributing mechanisms can overlap. Supplied information is established from projected fields and table diagnostics, never inferred from private reasoning.

## Treatments and operational controls

| Arm | What changes |
| --- | --- |
| Production | Seven roles and normal heterogeneous allocation. Semantic Interpreter, Planner and Web Research use `deepseek-v4-pro`. Orchestrator, Analytics, Judge and Composer use `deepseek-flash`. |
| Seven F | The same product, globally pinned to Flash. |
| Investigator F | One turn-scoped Flash controller interprets, chooses acquisition batches, operates tools, checks its findings, decides whether to continue and writes the article. One journal carries checked user anchors, pending goals, visible support handles, attempted methods and prior decisions. It can fuse interpretation with routing and first acquisition, and self-assessment with continuation. |
| Seven P | The seven roles pinned to Pro. Pro is text-only here. Verified output components remain available. This arm also changes image input availability and some sampling options. |

The investigator is implemented as a controller inside the same spawned delivery worker. The production scheduler remains a typed executor, including validation, evidence admission, tool feedback, deadline handling, repair and final delivery. Calls are fresh decisions with bounded state. Scheduler callbacks and projected views can outnumber actual model sends. No shared chain of thought, hidden intermediate, raw local-only table or previous conversation is added to the journal. This is a practical reduction in separate decisions, with residual operation-specific schemas and instructions. The matched comparison bundles fusion, shared state, new instructions and downstream differences in adaptive call policy. Only comparing the production allocation against the investigator would also change the models.

Normal direct generation applies to interpretation, orchestration, planning and web work. Analytics, Judge and Composer use the existing adaptive policy, including direct feedback and low-effort reasoning where selected. Configuration ceilings per call are 2,048 output tokens for understanding and orchestration, 3,072 for planning and web, 12,288 for Analytics and 8,192 for review and composition. User projections are limited separately to 24, 48, 112, 96, 128, 192 and 192 thousand UTF-8 bytes respectively in that order. These limits exclude the system instructions and wire schema. Product limits include 900 seconds per turn, 180 seconds for finalization, 180 seconds per model call, 32 analytical steps, eight replans, 15 research rounds and 96 tools. The product reserves before the wire and settles actual completed usage. Settled length stops are eligible for the product recovery policy. Ambiguous charges are never replayed. Cost estimates use the repository telemetry rates and measured cache hits. Output includes reasoning tokens. Reported estimates are not invoices.

## Component controls

Each private probe panel was locked with its scoring rule before its model calls. The comparison uses only the product-authorized identifiers above. D means direct (`thinking=disabled`), R means `thinking=enabled` with low effort. Explicit reasoning pins disable the adaptive decision on those probes. All are independent requests, including repeats. The SQL and review probes intentionally test a single structured decision. A schema pass by itself earns no accuracy credit.

* **Reading and planning.** Three meaning probes test continuation, replacement and a hypothetical play through the production interpretation path. Score the five boolean signals for prior subject, replacement, empirical need, requested comparison and tactical analysis after anchor checks. Three strategy probes start from fixed user spans through the normal proposal path, including optional retrieval. Check the requested combination of analytics, public research, knowledge and dependency ordering. No actual public acquisition is needed to score a plan. An alternative valid route can miss this strict key. These small probes do not score free-text understanding or full research quality.
* **SQL.** Two scoped component-count requests use the observed Daily Logs schema. The caller supplies the enforced season and asks for one SQL statement. Score the executed, releasable team rows exactly against independent row-level reductions, disregarding order. Keep rejected queries in the denominator.
* **Method and context.** Four cases test different batting and pitching populations. Each supplies a question, changed decisions, field meanings and four checked results with raw components and methods. The correct handle rotates. The current view uses `Prompts.evidence` and `Prompts.build` in the Judge lane with a study-specific decision schema. Compact reprojects only that essential core through the same byte limiter. Extended prepends seven earlier seasons of validated team splits and credit components, explicitly archived. All variants preserve every current candidate, including competing interpretations. The runner checks complete rows, methods and core equality. Score measure, population, exact current handle, winning subject, both winning counts, margin within 0.000500001, next action, display and causal restraint. A prose scope in the handle field fails that field even when factually correct. This distinction separates contract use from numerical interpretation. The schema measures structured decisions separately from the production Judge’s admission verdicts.
* **Contrast follow-up.** After observing failures with raw operands, freeze an exploratory follow-up. Give both direct models the same current packets with the unrounded rate and absolute gap computed in validated SQL for every alternative, including inappropriate populations. Verify unchanged keys, counts and source years and check all candidate gaps by rational arithmetic. This changes both the calculation burden and the representation. It does not flag the correct population. The follow-up reuses cases, so it cannot confirm generalization.
* **Composition.** A separate development packet precedes four held-out packets testing selection among tied ranks, temporal trends, different statistical denominators and a two-way player's changing roles. Fixed independently checked measurements, names, scope, neutral reading and admission remove upstream search, research and review variation. Regenerate guarded aggregates against the sealed edition, verify the snapshot and replay identical unrounded cells. Only floating reduction noise within relative tolerance 1e-11 is allowed. Current uses the product Composer. Simple shortens the initial article instructions, retaining the presentation guide and checks. Bound adds a redundant named-cell map of the same complete visible rows to Simple, with identity labels only on typed ID columns. It does not force prose values. All three use adaptive Flash. A fourth arm runs current on adaptive Pro. Each case has two attempts per arm. Use streamed production article generation, native selectors, the existing editorial pass and settled length recovery. Separately stress one case twice per model with a 256-token ceiling, including on recovery. Blind grading uses the final article and compiled components. An evidence appendix alone earns no credit. Required citations, methodology, editorial coherence and visuals matter. A stress result never enters normal quality rates.

## A. The apparent architecture gain depends on the comparator

| Primary panel | Full | Useful partial | Unusable | Useful | Full / useful, 9 answerable | Thresholds on 10 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Production | 7/10 (70%) | 1/10 | 2/10 | 80% | 6/9, 7/9 | Miss both |
| Seven F | 9/10 (90%) | 1/10 | 0 | 100% | 8/9, 9/9 | Both |
| Investigator F | 10/10 (100%) | 0 | 0 | 100% | 9/9, 9/9 | Both |

All three handled the conditional coverage fallback. Ten cases give coarse rates. For example, a two-sided 95% Wilson interval for 10/10 is approximately 72–100%, under an independent-question sampling assumption. This purposive panel does not warrant a population estimate.

| Blind primary dimensions | Central numbers | Facts | Intent | Complete | Evidence use | Long continuity | Required display |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Production | 6/8 | 8/10 | 8/10 | 8/10 | 8/10 | 2/3 | 4/4 |
| Seven F | 8/8 | 9/10 | 10/10 | 10/10 | 10/10 | 3/3 | 4/4 |
| Investigator F | 8/8 | 10/10 | 10/10 | 10/10 | 10/10 | 3/3 | 4/4 |

The numeric dimension excludes the definition and fallback. Dimensions overlap. A correct main deliverable can coexist with a false extra claim. One production turn marked presentation incomplete actually delivered the requested Markdown table, correctly filled.

| First-pass case | Production | Seven F | Investigator F | Earliest material deviation |
| --- | ---: | ---: | ---: | --- |
| H1 | 1 | 2 | 2 | Production interpretation put a document-body requirement on a local knowledge question. Relevant passages reached review but were withheld. Two subsequent coordination schema errors left the citation unresolved. |
| H2 | 2 | 2 | 2 | None found |
| H3 | 2 | 2 | 2 | See second review below |
| H4 | 0 | 2 | 2 | Production composition contradicted its own correct table and invented a raw-count tie. All 30 rows reached the writer. An earlier failed interpretation had recovered sufficiently to compute the correct rankings. |
| H5 | 2 | 2 | 2 | None found |
| H6 | 2 | 2 | 2 | See second review below |
| H7 | 2 | 1 | 2 | Seven F composition asserted a league record unsupported by the supplied season and contradicted by the preceding season. Both identities carried successfully into the follow-up. |
| H8 | 0 | 2 | 2 | Production SQL restricted both members of a transition instead of only the prior type. The full request reached Analytics. Review admitted the wrong populations. |
| H9 | 2 | 2 | 2 | None found |
| H10 | 2 | 2 | 2 | Correct coverage fallback. See second review below. |

Investigator F versus Seven F produced **1 win, 0 losses, 9 ties**. Investigator F versus production produced 3/0/7, which confounds architecture with allocation. Seven F versus production was 3/1/6. The sole primary matched win turned on an unsupported editorial claim. It cannot establish that coordination caused it.

A second independent blind scoring pass on the same 30 answers agreed on 26 grades and all useful/unusable decisions. It downgraded four full answers to partial for extrapolating beyond the measured pitches, equating a speed threshold with quality of contact, or assuming an unobserved roster change. These are legitimate grounding concerns. Retaining the first scores and reporting this stricter interpretation gives **60%, 70%, 90% full** respectively (6/9, 6/9, 8/9 on answerable tasks). The matched investigator comparison becomes 2/0/8. Even the apparent threshold crossing of Seven F depends on treatment of peripheral claims.

### Where the calls went

The 33 turns made 292 sends. Production used Pro 18 times and Flash 69 times. The other arms were homogeneous. The investigator combined seven openings, four initial batches and five continuations on the first pass. It did not eliminate all handoffs. In particular, a malformed joint decision can still force the separate fallback path. Its 17 fewer sends than Seven F were accompanied by 14% fewer input tokens and 23% fewer output tokens, yet it made seven more sends than production. Do not equate one fused callback with one net saving across different research trajectories.

Structured decisions free of logged schema errors were 69/76, 81/100 and 74/83 respectively. Interpretation fallback occurred on 1, 9 and 4 turns. Seven F still answered many cases well after a failed reading. Strict schema compliance and a supported internal status are poor substitutes for grading the final article. For example, the incorrect transition calculation reached supported status after one assessment. In the matched seven-role run a later plan replaced a coverage diagnostic with a usable pair distribution after complexity and local-release stops. In the investigator run review rejected a defective chain and the next method got the right counts. Extra work helped there, but neither successful rescue establishes the usual value of repeated review.

### Independent repeats change the direction

| Fresh trial | H6 | H7 | H8 | H9 | Full | Partial | Useful | W/L/T against own first run on these four |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Production | 1 | 2 | 2 | 0 | 2/4 | 1/4 | 3/4 | 1/2/1 |
| Seven F | 2 | 1 | 2 | 2 | 3/4 | 1/4 | 4/4 | 0/0/4 |
| Investigator F | 2 | 0 | 2 | 1 | 2/4 | 1/4 | 3/4 | 0/2/2 |

Investigator F versus Seven F was **0/2/2** in these four repeats, reversing the first-pass advantage. Investigator F and Seven F each scored 2/1/1 against production. Across the original 10 plus these four repeated questions, the matched comparison was 1/2/11. Dropping the peripheral appendix issue in H9 would make it 1/1/12. This weighting favors the harder cases and reuses questions. It is a stability check.

* **H6.** The production answer had the correct fractions but no rate bars. Its checked table lacked a chart-ready rate. An initial grading export also missed an investigator raster delivered separately from native components. Re-executing the submitted plot against the same approved aggregates reproduced the retained image digest. Reviewing that image raised its grade from partial to full. The runner now includes eligible raster attachments and checks their digests. This was a measurement correction.
* **H7.** Seven F again added unsupported claims, now inferring walks and timing of power from aggregate workload. Investigator F kept both subjects and the correct rate difference in the table, then gave a conflicting number per 100 opportunities. The fault is in prose conversion. Continuity of identity did not prevent it.
* **H8.** All three now got the conditional denominator right. Production did so even with two later malformed orchestration decisions. Same configuration and question, different outcome.
* **H9.** The independent campaign pause during a Pro proofreading timeout elsewhere stopped production after two settled sends. It counts as a failed delivery. It offers no information about production reasoning on this repeat. Investigator F recovered from two empty filters, malformed tool decisions and Judge exhaustion. Its required figures were right. A SQL alias labelled distinct games as outings in the delivered evidence, contradicting the pitcher-game counts. This is an analytical unit error exposed in the appendix.

In the Seven F repeat of H9, the initial calculation used earned runs times **9** per out. The orchestrator requested correction. A second assessment on the same artifacts added nothing. The next attempt had three Python column errors, then review withdrew the bad table. The fourth assessment admitted a new SQL result using **27** per out. A correctly scaled article followed after 26 sends. Across the four extra assessments in all repeats, two saw a fresh releasable result and only one added a newly supported table. Withdrawal can also be useful. This trace distinguishes productive correction, repeated judgment on unchanged inputs and time lost to malformed actions.

### Selective ablation

The 15% difference in matched sends cleared the prespecified 10% trigger. The broader comparison also had more than one discordant case. Take one per horizon with matched disagreement first, then rotate order and run a fresh investigator alongside two partial reversions. All three were answerable. All three share the investigator prefix and journal mechanism. Separating the opening restores ordinary reading instructions and removes the combined first batch and opening note. Separating the next move restores the usual review schema and removes the review note. The instruction and note differences limit causal attribution.

| Flash controller | H1 | H4 | H7 | Full / useful | Fused opening / first batch / continuation | Sends | Seconds |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: |
| Investigator | 2 | 2 | 1 | 2/3, 3/3 | 4 / 2 / 3 | 23 | 82 |
| Separate interpretation and routing | 1 | 2 | 2 | 2/3, 3/3 | 0 / 0 / 2 | 29 | 83 |
| Separate assessment and next move | 0 | 0 | 2 | 1/3, 1/3 | 3 / 1 / 0 | 36 | 114 |

Investigator against the two splits was 1/1/1 and 2/1/0. Separate opening against separate continuation was 2/0/1. In H1, a document-body requirement interfered with both split runs. The first lost a citation and the second lost even the formula after a second review withdrew the citation. In H4 the separate-continuation arm had two malformed planning decisions **before** the targeted boundary. H7 had a false incidental comparison in the fused article. The cost of extra calls is measurable here. The evidence does not isolate a consistently harmful handoff.

### Seven-role model substitution

The six designated, independently answerable comparisons below use the original first attempts from the primary panel. The additional Pro block ran later. All rows cover the same seven turns. The first review batch directory name could suggest the model. A second reviewer received the shuffled records under a neutral name and agreed on all six grades.

| Full workflow | H3 | H4 | H6 | H7 | H8 | H9 | Full / useful | Sends | Seconds | Reasoning | Priced USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Production | 2 | 0 | 2 | 2 | 0 | 2 | 4/6, 4/6 | 55 | 234 | 16,159 | 0.0494 |
| Seven F | 2 | 2 | 2 | 1 | 2 | 2 | 5/6, 6/6 | 72 | 309 | 29,524 | 0.0614 |
| Investigator F | 2 | 2 | 2 | 2 | 2 | 2 | 6/6, 6/6 | 62 | 263 | 24,604 | 0.0528 |
| Seven P | 2 | 2 | 1 | 2 | 0 | 2 | 4/6, 5/6 | 66 | 1,203 | 53,902 | 0.2763 |

Seven P versus Seven F was **1/2/3**, versus production 1/1/4 and versus Investigator F 0/2/4. Seven P cleared 59/59 structured calls without a logged schema error. It delivered five of six central numerical results, four factually clean answers and all four requested displays. It used about 3.9 times the elapsed time and 4.5 times the estimated spend of Seven F here, with no demonstrated overall quality benefit. That comparison includes Pro's different image and sampling support. No primary Seven F send actually carried an image.

* In H6 Pro replanned and delivered the correct bars via Python. Both reviewers marked a secondary 4.4-point statement partial. The unrounded contrast was about 4.483 points. Subtracting the displayed rounded rates would justify 4.4 if explicitly identified. Relaxing this rule gives Pro 5/6 full and 1/1/4 against Seven F.
* In H8 Pro repeated production's narrower eligibility error. The full request was visible. The executed filter required **both** members of a consecutive pair to be among the two types being compared. The independent adjacent-row calculation restricts the preceding member and allows any known follow-up. The numerator counts survived but the gap rose from roughly 3.7 to 15 points. Review accepted the method and the writer reported those results faithfully. This is a confirmed population error with a missed assessment, despite valid structured responses.
* H9 took 399 seconds, including a rejected SQL expression and two assessments of the same tables. The final measurements were correct. This single slow case contributed about a third of the total Pro time. The remaining five still took longer in aggregate than all six Seven F cases.

## B and C. Choosing an operand and computing a contrast are different tasks

The table gives passes out of eight for each column. "Exact ID" requires the correct tN handle. "Bound counts" requires the winner **and** both associated raw operands. The margin check is independent of these. All-field W/L/T compares each direct variant with its own current arm, and each current reasoning arm with the same model in direct mode.

| Policy | Projection | Input tokens per call | Exact ID | Winner | Bound counts | Margin | All ten | W/L/T |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Flash D | Compact | 2,792–2,846 | 6 | 7 | 7 | 1 | 1 | 0/0/8 |
| Flash D | Current | 3,373–3,435 | 3 | 7 | 7 | 1 | 1 | reference |
| Flash D | Extended | 16,045–16,107 | 0 | 6 | 6 | 0 | 0 | 0/1/7 |
| Pro D | Compact | 2,781–2,835 | 8 | 6 | 6 | 0 | 0 | 0/1/7 |
| Pro D | Current | 3,362–3,424 | 4 | 6 | 3 | 2 | 1 | reference |
| Pro D | Extended | 16,034–16,096 | 2 | 7 | 4 | 2 | 0 | 0/1/7 |
| Flash R | Current | 3,398–3,460 | 8 | 8 | 8 | 8 | 8 | 7/0/1 |
| Pro R | Current | 3,362–3,424 | 6 | 8 | 8 | 7 | 5 | 5/1/2 |

**What failed.** Every one of these 64 responses parsed. Under direct generation, measure, display and causal restraint survived 48/48, population 47/48 and reuse decision 47/48. Exact handle compliance fell from 14/16 compact to 7/16 current to 2/16 extended. The respective handle-only paired results against current were 7/0/9 and 0/5/11. In extended context, 12 responses gave a description instead of the required handle and two selected the wrong handle. The schema allowed a string. Descriptive text may still indicate a correct understanding, but a downstream consumer cannot use it as an exact reference. Bound counts were 13/16, 10/16 and 10/16. Compaction improved a particular output behavior without making free arithmetic reliable. The failure pattern is inconsistent with wholesale loss of the objective.

**What changed with reasoning.** On current context the two direct arms together got only 3/16 margins and 2/16 whole objects correct. With low reasoning these became 15/16 and 13/16. Flash R versus Pro R on all fields was 3/0/5, Flash D versus Pro D 1/1/6. For the eight current decisions Flash D used 13 seconds and about $0.0026 versus 29 seconds and $0.0049 for Flash R. Pro D used 17 seconds and $0.0088 versus 111 seconds and $0.0280 for Pro R. The slower Pro R did not beat Flash R on this set. Repeats are only four distinct scenarios.

**SQL.** The same gain did not extend uniformly to generation of raw analytical components. Flash D passed 3/4, Flash R 2/4, Pro D and Pro R 4/4 each. Low versus direct W/L/T was 0/1/3 for Flash and 0/0/4 for Pro. Pro versus Flash was 1/0/3 direct and 2/0/2 with reasoning. A Flash D query used an unsupported string operation. Both Flash R misses supplied a numerator already multiplied by the ERA scale factor when the key required raw earned runs. This is a real contract difference, though the scaled ratio would produce the intended statistic. A validator refusal, a usable scaled calculation and an incorrect denominator have different implications.

**Capacity.** Telemetry measures the tokens of individual requests including instructions and schema. Every direct variant reached the provider, returned a complete object and settled. No prompt paging, context refusal, length stop or transport error explains the direct differences. No provider-reported maximum was returned in these usage records. The largest observed accepted input establishes a lower bound only. The experiment does not locate a maximum or a general context threshold. Additional history changes salience, position and semantic competition together. Even current versus compact changes field mix. No inference about much larger contexts follows.

**Precomputed contrasts.** With validated SQL rates and gaps on every candidate, direct Flash went from 1 to 7 correct margins and direct Pro from 2 to 8. For each model the paired change was 6/0/2. Both models together moved from 2/16 to 13/16 on the stricter conjunction of winner, both counts and margin. All-field passes went from 1 to 2 for Flash (2/1/5) and 1 to 5 for Pro (4/0/4). Flash still returned six descriptions in place of handles. Pro returned two wrong winners despite correct absolute margins. In aggregate this is a large arithmetic improvement with remaining binding and interpretation errors. The correct use is to compute several candidate contrasts at their actual grain and carry the selected one by reference. Merely appending additional numbers to an article prompt is a different intervention.

### Interpretation and planning

| Subtask | Flash D | Flash R | Pro D | Pro R | Flash R vs D | Pro R vs D | Pro vs Flash D | Pro vs Flash R |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| Reading | 4/6 | 6/6 | 6/6 | 5/6 | 2/0/4 | 0/1/5 | 2/0/4 | 0/1/5 |
| Exact planned routes | 4/6 | 4/6 | 6/6 | 2/6 | 2/2/2 | 0/4/2 | 2/0/4 | 0/2/4 |

Two direct Flash readings supplied the wrong type for assumptions. Pro R exhausted the generation allowance on one reading and both attempts at one planning case. These component probes measure the first decision, with the interpreter's own shape handling, without the full agent's enclosing generation recovery. Settled length stops count as probe failures. There was no transport diagnosis attached to them.

**The planning key had a material flaw.** One request explicitly named a local glossary. The deterministic source classifier treated its attribution wording as an external publisher, produced an empty publisher scope and denied local knowledge **before** planning. The frozen key still rewarded a request for local knowledge. Both direct models proposed it twice. The reasoning modes did not, sometimes explicitly noting the restriction. No plan was executed and no denied source was opened. A post-hoc offline check held the requested metric constant across five local-source labels and five introductions. The affected introduction exposed local knowledge in only 1/5, versus 5/5 for each of four other introductions. That locates a construction error upstream of the model. Do not weaken source permissions to fix it.

The original denominator remains above. On the other two tasks, exact route matches were 2/4, 4/4, 4/4 and 2/4 respectively. Both remaining Flash D misses added a knowledge lookup to otherwise correct independent local and external assignments. Counting those as reasonable plans raises Flash D to 4/4 on the feasible subset. Neither the original key nor this sensitivity analysis can establish a planning winner.

### Context and reasoning interact

The follow-up, frozen after the first contrast, extended Flash R across the remaining two projections. It retained the exact current handle, both bound counts, population, winner, agreed display, reuse and non-causal interpretation **in all 24 decisions**. Across the three sizes the numbers of all-field passes were 8, 8 and 7. The one miss was a margin. The archived material cost roughly 4.7 times the current input tokens per call. These data give little reason to expand context by default. They also argue against a universal effective-context cliff at 16,000 tokens.

| Flash R projection | Actual input per call | Total output | Of which reasoning | All fields vs current | vs same-view direct |
| --- | ---: | ---: | ---: | --- | --- |
| Compact | 2,817–2,871 | 5,670 | 5,232 | 0/0/8 | 7/0/1 |
| Current | 3,398–3,460 | 4,394 | 3,956 | Reference | 7/0/1 |
| Extended | 16,070–16,132 | 5,179 | 4,711 | 0/1/7 | 7/0/1 |

Only the generated policy and resulting contract behavior can be observed. No reasoning transcript was used. The Pro R context interaction remains untested. It was substantially slower on the matched current probes, and the Flash check sufficed to test whether the direct-mode pattern was universal.

### Case-level component pairs

Each pair of digits denotes the first and second all-field passes on the same case, with 1 for pass. Columns group the private case IDs in fixed order. A change from 01 to 11 gives one win and one tie. Reading and planning used shuffle seed 103. The initial method and SQL block used 346. The Flash extension used 81. The derived comparisons reversed the original direct order.

| Model and view | Reading I0–I2 | Planning P0–P2 | SQL S0, S3 | Method C0–C3 |
| --- | --- | --- | --- | --- |
| Flash D current | 11 00 11 | 11 11 00 | 10 11 | 00 01 00 00 |
| Flash R current | 11 11 11 | 11 00 11 | 00 11 | 11 11 11 11 |
| Pro D current | 11 11 11 | 11 11 11 | 11 11 | 00 00 10 00 |
| Pro R current | 10 11 11 | 00 00 11 | 11 11 | 10 01 01 11 |
| Flash D compact | — | — | — | 00 01 00 00 |
| Flash D extended | — | — | — | 00 00 00 00 |
| Pro D compact | — | — | — | 00 00 00 00 |
| Pro D extended | — | — | — | 00 00 00 00 |
| Flash R compact | — | — | — | 11 11 11 11 |
| Flash R extended | — | — | — | 10 11 11 11 |
| Flash D computed | — | — | — | 10 00 00 01 |
| Pro D computed | — | — | — | 11 01 11 00 |

## D. Follow the first deviation

| Primary horizon, all three arms | Conversations | Full | Useful | Sends | Sum of seconds | Replans | Assessments beyond the first per turn |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Short | 9 | 8 | 9 | 80 | 188 | 2 | 1 |
| Medium | 12 | 11 | 11 | 96 | 309 | 1 | 0 |
| Long | 9 | 7 | 8 | 116 | 574 | 2 | 2 |

These are planned difficulty bands. The requests ran to their natural stops. Horizon is entangled with the number of requirements, follow-up turns, and intrinsically harder data relationships. Harder work can itself cause more calls. A long elapsed time alone does not establish forgetting.

* In H1, the extra review in Seven F revisited the same citation. It changed an internal gap without adding a source. An eventual usable citation coexisted with unresolved internal bookkeeping. A similar document requirement in production instead cost the user the citation.
* In H7, the correct first-turn selections survived into the second turn of every primary arm. The Seven F record error was already present in the first article. Blaming follow-up memory would put the failure too late.
* In H8, the short production path reached the wrong denominator in the first computation. Both longer Flash paths added an admitted result on their second review. In Seven F a 49-row distribution had a 10-row review preview and was complete at composition. One intermediate stayed private as required. In Investigator F the second accepted method replaced an earlier rejected calculation. Both improvements followed a changed method and new evidence.
* H9 required preserving roles across grains. Successful merged figures matched a separate one-row-per-outing calculation. A pitching log credit must enter the aggregate once, while each observed speed has its own weight. The possibility of a many-to-one join error is insufficient evidence that one occurred.

### Two longer, independently answerable supplements

All three arms scored **2 on L1 and 0 on L2**. Every pair tied 0/0/2. The denominators here and in the source wording follow-up are separate from the ten primary cases.

**L1** required a multi-season club-level association, leave-one-club-out sensitivity, component totals, Python, a scatterplot and a limit on individual inference. Across 16, 16 and 19 sends, all three arms kept the equal-club weighting, signed differences, two omissions and correct year ordering. Each ran the statistical calculation in Python. Each of the four additional assessments followed a new table and added support. All three delivered an inspected scatterplot, even though the native visual tracker recorded incomplete presentation. The independent unrounded calculation gave changes of approximately −0.116 and −0.099 after the influential omissions. The separate raster channel matters. This is a case of successful longer research and imperfect internal measurement.

**L2** required a cohort revision followed by a player-specific second-source breakdown. All three arms failed before the first SQL call. On all six turns the scheduling guard found no permitted reader for a selected publisher. The original local-source phrase became an exclusive external request with an empty publisher tuple. The archive was listed and the independent computation had succeeded. The second turn inherited the constraint. It had no computed subject to forget. The system preserved a wrong restriction. Calling this a genuine data gap or a model's failure to maintain long-term intent would misdiagnose it.

An offline replay through [source classification](../../ballagent/knowledge.py), [request constraints](../../ballagent/knowledge_runtime.py), [relation eligibility](../../ballagent/foundation_reader.py) and the [scheduling guard](../../ballagent/agent.py) reproduced the restriction. Adding an explicit local archive qualifier to the name of the same logs changed the exclusive-publisher flag and restored ordinary local eligibility. The glossary diagnostic and this failure both involve attribution syntax, but use different triggers. A fix must preserve real publisher restrictions, unknown-publisher denials and cross-turn exclusion.

### Sensitivity to panel composition

As a descriptive check, pool the ten primary attempts, four fresh repeats and two untouched longer cases per arm. This gives extra weight to four harder questions. The interrupted run and the classifier block stay in the denominator. Only the original conditional coverage case is data-limited. The targeted split runs and follow-ups are excluded.

| Arm | Full | Partial | Useful | Full/useful on 15 answerable | Central numbers | Facts | Intent | Complete | Evidence | Long continuity | Requested display |
| --- | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- | --- | --- |
| Production | 10/16 (62.5%) | 2 | 12/16 (75%) | 9/15, 11/15 | 10/14 | 13/16 | 12/16 | 11/16 | 12/16 | 5/8 | 6/9 |
| Seven F | 13/16 (81.25%) | 2 | 15/16 (93.75%) | 12/15, 14/15 | 13/14 | 14/16 | 15/16 | 15/16 | 15/16 | 7/8 | 8/9 |
| Investigator F | 13/16 (81.25%) | 1 | 14/16 (87.5%) | 12/15, 13/15 | 12/14 | 13/16 | 15/16 | 15/16 | 14/16 | 7/8 | 8/9 |

Investigator F against Seven F was 1/2/13. Against production it was 5/1/10, while Seven F against production was 5/2/9. Seven F alone clears both numerical bars on this weighting with first-review grades. Applying the second review to the primary block moves it below the full-answer bar. Fully satisfactory and useful are distinct outcomes. A stated limitation may be factually accurate and still fail the user.

### Wording follow-up to L2

A separate, prospectively scored diagnostic changed only the first turn’s local-source wording to make the archive qualifier explicit. The same logs, exclusivity, two questions’ substantive requirements, follow-up text, verified reference and rubric were preserved. All arms ran in reverse order from L2, one fresh conversation each. No permission or classifier code changed. All three reached local SQL and got both eligible counts and the revised subject right. Each improved on its original failed delivery. Production, Seven F and Investigator F scored **1, 2, 1**. Seven F beat each of the other two once and they tied each other.

* Production spent 31 sends, retaining the adjusted cutoff and both cohorts. It lost the requested contact breakdown. Unsupported SQL operations, an unbound identifier and selection before aggregation produced no releasable split. The writer saw only the two ranking tables, correctly withholding the inaccessible split. A safe refusal to cite an intermediate still leaves an incomplete answer.
* Seven F spent 24 sends. After an unbound literal was rejected it joined through the revised selection, retained the proper player and carried both the annual and handedness keys. It excluded three unmeasured observations from the affected denominator. One repeated assessment of the same ranking added no split. The following computation did.
* Investigator F spent 16 sends. It delivered both complete comparisons and the non-causal limitation. A secondary explanation implied that the larger opportunity denominator attenuated the rate drop, when holding the final strikeout count fixed makes the drop larger. Reading it as a statement about total strikeouts would yield full credit. This affects only the follow-up, and the comparison with Seven F would become a tie.

The paired wording check and offline eligibility replay give stronger evidence for the initial classifier mechanism than for downstream differences between controllers. There is evidence of both appropriate state retention and a harmful carried-forward restriction. This small set cannot establish a general decay curve for memory.

## E. What survives when research is already correct

The initial article's projected table digest was identical across treatments and repeats within each packet. Each of the four packets was independently answerable. Normal trials were shuffled with seed 542. Each two-digit cell below gives first and second ordinal scores. Dimensions count passes out of eight. Full grading considers additional claims and required form even when the central calculation is correct.

| Writer | E1 | E2 | E3 | E4 | Full | Partial | Useful | Central numbers / facts | Intent / complete | Evidence / presentation |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| Current Flash | 21 | 20 | 21 | 22 | 5 (62.5%) | 2 | 7 (87.5%) | 6 / 5 | 8 / 7 | 6 / 7 |
| Simple Flash | 22 | 12 | 21 | 22 | 6 (75%) | 2 | 8 (100%) | 8 / 6 | 8 / 8 | 7 / 8 |
| Bound Flash | 22 | 20 | 22 | 22 | 7 (87.5%) | 0 | 7 (87.5%) | 7 / 7 | 8 / 8 | 7 / 7 |
| Current Pro | 12 | 22 | 12 | 22 | 6 (75%) | 2 | 8 (100%) | 8 / 7 | 8 / 8 | 8 / 7 |

Against Current Flash, Simple, Bound and Pro were 2/1/5, 2/0/6 and 3/2/3. Bound versus Simple and Pro was 2/1/5 each. Pro versus Simple was 2/2/4. A second blind reviewer agreed on 35/36 grades including stress, downgrading one Pro selection explanation for treating a speed threshold as a sufficient measure of contact quality. No normal arm cleared both thresholds. Current Pro took about five times Current Flash’s total time and at least four times the priced model spend, with one more full answer under the first rubric and the same number under the second.

* **E1, selection.** One Flash article selected correctly but reversed a secondary sample-size ranking. A Pro table put fractions under a percentage header even though the prose had correct percentages. This is a unit and presentation error in generated text.
* **E2, temporal comparison.** The independently calculated minimum difference was about 0.62 mph. Two normal Flash answers chose an earlier 0.70 mph gap even though their charts contained the correct observations. One had an editorial redraft. The other, with named cells, contradicted its own lead later in the answer. Its proofreading call exhausted the reasoning allowance. The correct numbers were present. There is no evidence that chart compilation changed them. The Simple partial used the wrong secondary change and overstated what large samples establish. All eight normal charts and one stress chart were checked against the source, including sample sizes.
* **E3, changing denominators.** The three partials respectively misrounded a difference, asserted unobserved differences in conditions, and confused a higher miss rate with a larger number of misses. These errors concern rounding, evidence scope and units. Named cells alone do not enforce those distinctions.
* **E4, changing roles.** All eight articles correctly tracked the player's different responsibilities. One Pro proofreading call timed out after 180 seconds. The available article survived and scored full. Transport failure and delivery quality are separate outcomes.

### Generation exhaustion

Under the 256-token stress ceiling all four initial articles exhausted the reasoning budget. All four settled and received the configured direct recovery. Only one recovery ended normally, on Pro, earning partial credit for the correct minimum with an incorrect time decomposition. One Flash length stop still yielded a chart and article with the wrong minimum. The other two left only evidence. Flash scored 0,0 and Pro 1,0 (Pro 1/0/1). Recovery restored some output in two cases, a useful article in one and full quality in none. This is a deliberately tight bound. It does not estimate normal truncation frequency. The timed-out proofread was never retried.

### Does computing the actual comparison help the delivered answer?

This exploratory test followed the raw-operand result and the first E grades. Freeze a new round of Current Flash on the three packets that had errors. Omit the error-free role-change packet from this separate contrast. Each case received two new raw controls and two computed variants. Shuffle cases with seed 2809, alternate arm order and reverse it in the second pass. The writer, original questions, citations, visual requirements, grain, rows, units, years and rubric stayed fixed.

The intervention added regular SQL columns across all relevant groups. E1 included rate ranks within each tie, tie size and sample extrema. E2 included each annual difference and its ascending dense rank. E3 included both within-group percentage-point differences with distinct denominators. Independent reductions checked every new cell and the underlying operands. The addition preserved all preexisting column names, row order and offered selectors. Re-executing the measured-speed aggregate produced only last-bit differences below 1e-10 in the original cells. Each treatment then replayed its own verified snapshot. The treatment changes information representation and SQL descriptions as well as arithmetic burden.

| Fresh trials | E1 | E2 | E3 | Full | Partial | Useful | Central numbers / facts | Complete / evidence / display |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Raw | 02 | 10 | 11 | 1/6 | 3/6 | 4/6 | 4/6, 1/6 | 5/6, 4/6, 5/6 |
| Computed | 22 | 12 | 22 | 5/6 | 1/6 | 6/6 | 5/6, 6/6 | 5/6, 6/6, 6/6 |

The computed treatment won **4/0/2**. The two reviewers switched primary and secondary duties relative to original E. Both recorded the same paired counts. The stricter review downgraded one computed article for attributing a change in within-group means to between-group volumes, leaving 4/6 full. One raw E1 answer selected the lowest percentage as highest. Raw E2 had a contradictory minimum in one run with exhausted proofreading and a wrong explanation of widening in another. One computed E2 answer omitted the direction check and the methodological qualification even though generation stopped normally. All 48 plotted values and sample sizes were correct. The two raw E3 partials had accurate values but unsupported behavioral predictions.

Both arms made 13 sends. Known cost was about $0.0189 raw and $0.0180 computed. The raw arm did worse than earlier Current Flash on these same cases. Some grade changes involve incidental commentary, and four wins on three exposed questions cannot establish the effect size. This is a specific reason to test carrying validated contrasts through final writing on fresh questions. It is weak evidence for simply increasing prompt size or duplicating row labels.

## Resources and accounting

Seconds are sums of measured per-turn latency before rounding. Two lanes overlapped. The figures include the cost of failed attempts and waiting, and do not represent wall time. Input and output totals are cumulative provider-reported tokens. Reasoning is a subset of output. Range is the smallest and largest **single reported input** in that row. SQL and Python are product-recorded executions, excluding construction of fixed fixtures and independent reference work. A rejected tool request may not reach execution. Assessments show total and those beyond the first in each turn. E has one fixed admission per trial. Errors and recoveries count logged schema errors including exhausted generations and separate generation recovery events. USD uses the [local price snapshot](../../ballagent/telemetry.py) with cache hits. A zero in a development or trial row is an observed count. Unreported usage is excluded from token and price sums.

| Block | Turns | Seconds | Sends | Input | Output | Reasoning | Input range | SQL/Python | Replans | Assessments/extra | Errors/recoveries | Priced USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 9 | 216 | 74 | 419,479 | 25,422 | 13,957 | 1,890–9,657 | 9/0 | 5 | 10/1 | 8/0 | 0.0562 |
| Primary Production | 11 | 328 | 87 | 422,630 | 32,881 | 19,828 | 1,817–10,201 | 11/0 | 0 | 11/0 | 7/0 | 0.0752 |
| Primary Seven F | 11 | 404 | 111 | 639,450 | 55,739 | 34,589 | 1,617–10,909 | 16/0 | 2 | 13/2 | 19/0 | 0.0819 |
| Primary Investigator F | 11 | 338 | 94 | 547,483 | 42,928 | 27,611 | 2,218–9,480 | 13/1 | 3 | 12/1 | 9/0 | 0.0713 |
| Repeats Investigator F | 5 | 225 | 49 | 370,817 | 33,811 | 24,253 | 2,904–11,341 | 14/2 | 0 | 5/0 | 4/1 | 0.0459 |
| Repeats Seven F | 5 | 351 | 59 | 418,794 | 64,675 | 44,414 | 3,171–11,776 | 15/4 | 2 | 8/3 | 7/0 | 0.0726 |
| Repeats Production | 5 | 160 | 42 | 222,371 | 14,746 | 8,878 | 2,060–9,422 | 4/0 | 1 | 5/1 | 4/0 | 0.0398 |
| Selective Investigator F | 4 | 82 | 23 | 133,407 | 11,978 | 8,018 | 3,330–8,948 | 3/0 | 0 | 4/0 | 0/0 | 0.0154 |
| Selective Separate next move | 4 | 114 | 36 | 182,700 | 15,327 | 10,172 | 2,347–9,050 | 2/0 | 2 | 5/2 | 3/0 | 0.0249 |
| Selective Separate opening | 4 | 83 | 29 | 161,631 | 9,868 | 5,490 | 2,426–9,711 | 4/0 | 0 | 4/0 | 3/0 | 0.0179 |
| Long Seven F | 3 | 114 | 22 | 164,411 | 21,251 | 10,690 | 2,724–14,759 | 3/1 | 1 | 2/1 | 3/0 | 0.0281 |
| Long Investigator F | 3 | 143 | 25 | 222,732 | 26,652 | 15,224 | 1,307–21,942 | 4/1 | 2 | 3/2 | 3/0 | 0.0376 |
| Long Production | 3 | 200 | 23 | 145,535 | 19,629 | 10,819 | 1,228–12,080 | 2/1 | 1 | 2/1 | 3/0 | 0.0357 |
| Seven P | 7 | 1,203 | 66 | 357,843 | 65,374 | 53,902 | 2,039–9,416 | 9/1 | 1 | 9/2 | 0/0 | 0.2763 |
| B/C Pro D | 48 | 132 | 48 | 269,974 | 5,324 | 0 | 1,509–16,096 | 4/0 | 0 | 0/0 | 0/0 | 0.0917 |
| B/C Pro R | 24 | 450 | 24 | 88,310 | 31,696 | 28,934 | 1,509–6,364 | 4/0 | 0 | 0/0 | 3/0 | 0.0902 |
| B/C Flash D | 48 | 83 | 48 | 270,406 | 4,360 | 0 | 1,520–16,107 | 3/0 | 0 | 0/0 | 2/0 | 0.0173 |
| B/C Flash R | 40 | 175 | 40 | 240,770 | 29,179 | 25,228 | 1,545–16,132 | 4/0 | 0 | 0/0 | 0/0 | 0.0304 |
| E simple/F | 8 | 138 | 16 | 59,522 | 27,154 | 22,843 | 2,643–4,662 | 0/0 | 0 | 8/0 | 0/0 | 0.0210 |
| E current/F | 8 | 145 | 18 | 89,046 | 29,276 | 23,843 | 2,764–6,967 | 0/0 | 0 | 8/0 | 0/0 | 0.0233 |
| E bound/F | 8 | 185 | 17 | 68,157 | 37,597 | 32,113 | 2,582–4,915 | 0/0 | 0 | 8/0 | 1/0 | 0.0282 |
| E current/P | 8 | 721 | 16 | 73,646 | 40,456 | 36,747 | 2,536–6,941 | 0/0 | 0 | 8/0 | 0/0 | 0.1161 |
| E stress current/F | 2 | 13 | 5 | 27,048 | 1,189 | 512 | 2,530–6,160 | 0/0 | 0 | 2/0 | 3/2 | 0.0024 |
| E stress current/P | 2 | 28 | 5 | 26,954 | 1,039 | 512 | 2,490–6,159 | 0/0 | 0 | 2/0 | 3/2 | 0.0099 |
| Wording Seven F | 2 | 124 | 24 | 156,540 | 21,770 | 14,457 | 2,533–10,441 | 3/0 | 1 | 4/2 | 4/0 | 0.0279 |
| Wording Investigator F | 2 | 99 | 16 | 115,178 | 16,656 | 11,087 | 3,378–10,668 | 3/0 | 0 | 2/0 | 2/0 | 0.0195 |
| Wording Production | 2 | 220 | 31 | 231,769 | 38,680 | 27,000 | 2,601–12,218 | 4/0 | 1 | 4/2 | 0/0 | 0.0541 |
| E follow-up computed | 6 | 115 | 13 | 66,438 | 22,324 | 18,822 | 2,683–7,248 | 0/0 | 0 | 6/0 | 0/0 | 0.0180 |
| E follow-up raw | 6 | 124 | 13 | 62,012 | 25,118 | 20,587 | 2,900–6,713 | 0/0 | 0 | 6/0 | 1/0 | 0.0189 |
| Grand | 299 | 6,718 | 1074 | 6,255,053 | 772,099 | 550,530 | 1,228–21,942 | 134/11 | 22 | 151/20 | 92/5 | 1.4477 |

The full campaign ran over roughly 63 minutes, with 283 scheduled jobs and 299 recorded turns, including development. There were 66 post-development full-product conversations, 160 structured probes and 48 composition trials including stress. Each job directory and turn receipt was checked against the schedule and the existing account ledger by request. The 1,073 settled calls were 875 Flash and 198 Pro. They account for all 6,255,053 reported input and 772,099 output tokens. Of the latter, 550,530 were reasoning. Estimated spend is $0.779 Flash and $0.669 Pro.

**One additional Pro call has unknown consumption.** The normal E4 proofread timed out. The ledger retained its full 14,193 input and 8,192 output allowance as a transport failure. Those bounds are excluded from measured tokens and cost. Neither the call nor its enclosing job was repeated. The campaign stop also interrupted the H9 production repeat. After checking the account, only previously unclaimed jobs continued. A later batch process ended between trials. All seven completed jobs in that batch had settled and only the untouched five were dispatched. At the final check there were no active provider holds or outstanding reservations. The uncertain charge remains recorded.

* Across all blocks, 839/925 settled structured completions had no logged schema error. This includes both probes and adaptive decisions. There were also six article schema errors among 148 settled article calls. The unknown proofread is outside both denominators. Of 13 settled length stops, three were isolated upstream probes, one was an eventually recovered Judge call, two were normal proofreads and seven were in stress. Two of five explicit recovery calls ended normally. The articles following recovery still need grading.
* The largest reported call had 21,942 input tokens. No provider capacity stop was logged. Among full-product requests, the serialized user payloads ranged from 205 to 44,507 bytes before adding model instructions, schema and any image inputs. Forty-nine prompt events had at least one shortened table or omitted method, across all blocks. The method probes preserved their essential contents. The optional journal was present in 231 projected calls. Its absence can reflect an initial operation, fallback or lack of prior decisions. The evidence does not support interpreting every preview as lost information.
* E packet construction used 19 uncached setup queries and about 3.17 seconds across development, normal, stress and comparison rounds. Shared fixture materialization and cache warming were outside model-directed execution counts. B/C fixture preparation similarly uses local cached aggregates. These very short component timings include setup overhead. Do not infer throughput from the cheapest run.
* During the campaign the harness gained recording of attachment digests and source settings, stricter packet and receipt checks, input validation and the shared pause check. No production code changed. All full-product request catalogs had the same archive inventory reference, and no job recorded a refused source at startup. The first 221 job receipts lack the later explicit source configuration fields. Full equivalence there relies partly on the unchanged launcher preflight.

## What this design cannot settle

* The independent reference calculations and blinded scoring give stronger evidence about these answers than a supported status. The samples are small and purposeful. The same project designed the tests and the treatments. Graders can share biases, and the second reviews show meaningful sensitivity to offhand claims. Only selected blocks were double-scored. The follow-ups were prompted by earlier results.
* Input order, cache hits, UTC, provider load, provider-side randomness and overlapping local jobs are uncontrolled. The same model ID does not imply an immutable provider implementation. The treatment order was partially counterbalanced, with Pro and several follow-ups later. A pair is a question and repeat index, without a shared random seed for the model.
* The investigator retains product execution lanes. It changes coordination, state representation, some contract shapes and instructions together. A compact view can change position and content together. The loaded-context test uses a bounded decision with known evidence. It is not a simultaneous end-to-end intervention on every role. Per-operation policies can take different adaptive paths.
* This panel emphasizes independently checkable local research. Standalone public research remained available under normal policy. No billable public research operation was observed. Planning probes include public dependencies, but live site access, news, ranking of competing sources and web reliability are unmeasured. Attachment review covers delivered payloads and inspected rasters, without a new browser-usability study. No result authorizes a release.

## Engineering decision

**Keep the existing production allocation and seven roles frozen pending independent acceptance.** No arm earned a reliable generalization claim. Prioritize work in the following order.

1. **Correct source and measurement semantics.** Test paraphrases of local collections alongside positive and negative examples of real publisher restrictions. Validate the interpreted scope before the scheduler acts. Preserve an explicit unknown-source denial. Distinguish a denied source, a missing partition, an empty result and a route incorrectly classified as external. Preserve the unit of observation in each group, numerator, denominator and display label.
2. **Compute and bind the comparison.** Carry the chosen handle, row key, scope, population, period, unit, operands, signed difference, selection rule and ties together from validated analysis. Use those same values for headline, prose and visual. Preserve the evidence behind each value, including superseded alternatives marked as such. Forbid inferring a record or causal mechanism from a scoped table alone. This is a candidate intervention. The bound writer only duplicated named cells, and the arithmetic follow-ups changed the available quantities. Neither enforces prose consistency.
3. **Use capability where measured.** Try low-effort Flash for bounded comparison and method decisions that still require calculation. Prefer a computed rate to repeating arithmetic. Direct Pro was useful on the small SQL and reading probes. The observed evidence cannot support paying for Pro on every operation. Keep transport stops and recovery accounting separate. Report the final answer, including attachments, even when an optional later check fails.
4. **Test coordination after those changes.** Compare the same controllers on a fresh operator-held sample with matched models, per-operation effort, image support, order and tools. Cross an unchanged writer with one consuming the same verified relation through deterministic bindings. Include fresh third-party research with a fixed authorized source snapshot, refusal and changing-availability cases, multiple revisions, mixed grains and enough questions to estimate paired discordance. Repeat a stratified subset with separate blind graders. Power the sample from the smallest useful paired difference and treat questions as clusters. Check the original 80% and 90% thresholds on all questions and separately on the answerable subset. Do not use the exposed questions as acceptance tests again.

A universal extra approval call has little support here. Review sometimes rescued a bad method, sometimes repeated an unchanged decision and sometimes failed to remove contradictory text. An experiment that replays exactly the same failing intermediate tables through alternative review and writing paths would better estimate the contribution of that boundary.

## Reproduction and boundaries

Run from the project root in a private operator environment with the normal dependencies, existing product accounting and a verified sealed serving pair. Use a clean local product profile with no role overrides. These scripts have no startup registration. Standard unit tests use offline fixtures. The public materials reproduce the procedure on fresh cases. Exact replay requires the separately retained private panels and is stochastic even then.

1. Prepare a private UTF-8 JSON array with unique case IDs, a split, scope, scoring rules and independent reference values. Keep the answer key out of question strings and evidence metadata. Use `questions` (a sequence of user turns) and boolean `answerable` for A/D. Use one `question` for all component probes. Predeclare missingness, rounding tolerances and how closed decisions or alternative plans are graded. Register each arm and repeat before running it.
2. For B/C, use `kind` of `reading` with optional `earlier`, `plan` with `anchors` of verbatim quote and evidence class, `sql` with an enforced year, or `check` with a decisions list, field definitions in `fields` and verified candidate tables. The reference for SQL is a list of expected rows. Other references are keyed by the decision fields in [the probe](../../tools/ablation_decision.py). Grade with `score(case, result)`, requiring all prespecified fields. To test precomputation add unrounded component rates and the difference of the two rates to **every** two-row query, including superseded alternatives. Check invariance of raw operands, source, handle and identity. Verify all differences independently before using these new packets.
3. Build B/C and E table packets using [materialize](../../tools/ablation_composition.py) after source configuration. Supply `queries` as ordered objects with `years` and `sql`, and optional entity names under `entities`. Check releasability, provenance and numerical truth independently. Freeze its returned digest as `packet_hash`. For floating reductions, store each native table’s original rows and digest under `snapshot` indexed by handle. For extended probes add a verified packet under `history` with the same source permissions. For E include any explicit `visuals` as product VisualNeed objects. The [offline fixture](../../tests/test_ablation_composition.py) demonstrates this setup. Neither a manifest nor a pin grants permission to transmit data.
4. Place each JSON manifest alongside its private panel. Required fields are `panel` (relative filename), `sha256` (exact panel bytes), `seal`, `knowledge` (operator-verified index fingerprint) and `jobs`. Each job needs a unique safe `name`, `case`, `repeat`, `experiment`, `model` and `variant`. Model pins are `production`, `F` or `P`. A supports `seven`, `single`, `split_opening` and `split_review`. B supports `current`, `compact` and `extended` with `thinking` set to `enabled` or `disabled`. Only check probes vary context. E supports `current`, `simple` and `bound` with optional integer `cap` for stress. Set an explicit sources pin matching the preflight web flag, search index and standalone flag. Validate derived packets separately with a distinct arm label. Preserve paired IDs across arms.
5. Review the jobs and run `python3 -m tools.ablation MANIFEST PRIVATE_OUTPUT --live` only with authorization for paid calls. [The runner](../../tools/ablation.py) executes a finite manifest serially. Keep all blocks under the normal concurrency limit. Use the same private output directory, with unique job names across blocks. An exclusive job directory claims the attempt before sending. Interrupt the foreground process for cancellation. A `STOP` file blocks new work there. Check the actual product ledger after any interruption. Never infer settlement from a file or resubmit an ambiguous charge. Do not reset holds. No automated account actions.
6. Use [blind and report](../../tools/ablation_scores.py) with manifest and result directory pairs. Give an authorized reviewer only the shuffled outputs, independent references and rubric. Lock grades by anonymous ID before reconciling the private key. Missing jobs stay in the denominator. Report answerability separately, and separate first passes, repeats, stress and targeted follow-ups. Reconcile per-call telemetry against the meter. For A/D use the actual `study_view` size where the journal changes projection. For every arm use provider input tokens for context load and completion details for reasoning. Never reconstruct a model's reasoning from token counts.

For a stopped A or E block, retain its original manifest. After verifying settlement, a separate manifest may contain only untouched jobs. Pass a mapping from original manifest path to those subset paths as the keyword argument `continuations` of `blind`. The offline check verifies identical controls and job definitions, binds the appropriate receipts, and counts each scheduled job once. Never include a claimed job in a continuation. All post-pause work in this study was limited to new, unsent jobs.

The following illustrates the offline steps using private file placeholders. Reviewers receive neither the manifest nor the key. Use separate output folders and reports for different splits. For probes with different packet definitions compare the independently matched case and repetition results only after confirming invariants, since the ordinary same-case checker rejects different packets by design.

```python
import json
from pathlib import Path
from tools.ablation_scores import blind, probe_report, report

root = Path("PRIVATE_STUDY")
results = root / "runs"
review = root / "review"
blind([(root / "product.json", results)], review)
# Independently grade answers.json and lock grades.json before opening key.json.
key = json.loads((review / "key.json").read_bytes())
grades = json.loads((review / "grades.json").read_bytes())
quality = report(key, grades)
components = probe_report([(root / "decisions.json", results)])
```

The reviewed public export passed 1,386 offline Python tests and six client tests. The product checkout and ordinary startup remain on the frozen baseline. The [controller](../../tools/ablation_single.py), product driver, fixed-packet builder, decision probes, blind export and scoring routines are public. The private schedules, data, deployment settings, independent calculation files containing the questions, raw delivery records and account history are excluded. Publish only reviewed source, tests and this report on the separate public history using the [publication procedure](../PUBLICATION.md).
