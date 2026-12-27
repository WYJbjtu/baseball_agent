# OpenAI and the seven-role research system

December 27, 2026 · Controlled engineering pilot

**Keep the existing production allocation.** Sol had the strongest first-pass component record. In four complete common-source conversations the existing allocation, Flash, Sol and Astra all delivered the requested numbers and charts. Replacing just the writer, or both reviewer and writer, tied them. These cases leave little room to detect a quality improvement. On two harder held-out cases, the writer-only substitution did best, then lost the season scope in a separate three-turn test. The clearest controlled difference was between direct generation and low reasoning on Flash evidence decisions.

## Revisions and controls

* Original product `40d226c862dab223183e25a5cc3807a71fda8450`. Prior isolated [ablation](ARCHITECTURE_MODEL_CONTEXT_ABLATION.md) `cf913cd`, public `658b16acbfc6fc19fb7063e3e7bd677ba47282bf`. The operator's main checkout remains on that original product.
* Corrected DeepSeek `02c80dd`, public `e1903015bc811178a7206169b48b0ae4bd54f4c2`. See the [reliability study](EVIDENCE_COMPARISON_RELIABILITY.md) for original permissions. The [comprehensive audit](V2_COMPREHENSIVE_AUDIT.md) and [editorial review](EDITORIAL_REFINEMENT.md) define the product standard.
* Provider integration `8f7b006` and evaluator `a964407`, public `00f9384` and `3c67179`. The writing block and first six decision attempts ran before a separately recorded HTTP-format correction. Transport experiment `c09c451`, public `5d71389`, added a JSON instruction inside the input list for dynamic maps. This governed remaining probes and all common-source product runs. No changes to research, projection, tools or editorial policy during the comparison. Offline continuation and reconciliation support followed at `1d338b4`.
* Startup verified `edition-20261223-r2` with `knowledge-20261223-r2.sqlite3`. PostgreSQL and native DeepSeek search remained disabled. No hosted tools, remote background work or public deployment.

## Operator guide

Run from the campaign worktree or updated public checkout. Stop the current process with Ctrl+C before starting another. These assignments expire with the command.

```bash
# Normal seven-role DeepSeek allocation
./start-local

# Sol on every role
BASEBALL_PRODUCT_PROCESSING=common BASEBALL_PRODUCT_MODEL=gpt-6.2-sol ./start-local

# Existing allocation with Sol for writing
BASEBALL_PRODUCT_PROCESSING=common BASEBALL_PRODUCT_MODEL_COMPOSER=gpt-6.2-sol ./start-local
```

Each profile launched sequentially, returned the expected processor set and serving pair via [loopback](http://127.0.0.1:8765/) status and shut down. Startup buys no inference. An unprefixed launch restores the normal allocation and source settings. Use the unchanged main checkout for exact pre-campaign behavior. Restart clears conversation state. Spending history and holds survive.

The default assigns DeepSeek Pro to Semantic Interpreter, Planner and Web Research. Orchestrator, Analytics, Judge and Composer use Flash. A global `BASEBALL_PRODUCT_MODEL` pin or role-specific override selects an exact allowlisted model. The provider follows the model. Optional `BASEBALL_PRODUCT_PROVIDER` and `BASEBALL_PRODUCT_PROVIDER_<ROLE>` assertions reject inconsistent selections. Suffixes are `SEMANTIC_INTERPRETER`, `ORCHESTRATOR`, `PLANNER`, `ANALYTICS`, `WEB_RESEARCH`, `JUDGE` and `COMPOSER`. Set `BASEBALL_PRODUCT_EFFORT_JUDGE=medium` for an OpenAI Judge, or pin both `BASEBALL_PRODUCT_THINKING_JUDGE=enabled` and `BASEBALL_PRODUCT_EFFORT_JUDGE=low` on DeepSeek. The status catalog shows effective configuration. Telemetry shows per-call effort. Clients and roles cannot select endpoints, models or spending limits.

## Execution boundary

[Model execution](../../ballagent/model.py) accepts instructions, bounded data, role schema and turn state. All seven roles share execution, application validation, recovery, accounting, assessment and finalization. Retired campaigns retain their original transport policy.

* DeepSeek Chat Completions keeps JSON and Markdown paths, existing sampling and adaptive direct/low choices, Flash vision and validated article previews. OpenAI uses a [foreground HTTP adapter](../../ballagent/responses.py) for [Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) with Standard service, fixed destination, no redirects, environment proxies, automatic retries, hosted tools, prior response IDs or background work. Only assistant text is eligible. The stream reports first text and defers article display until terminal validation and rendering. Reasoning text is never replayed.
* Closed schemas use native strict [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs). Optional fields use null for omission and recover application defaults. Dynamic dictionaries, including finding references and arbitrary artifact filters, use JSON object mode plus the existing schema in instructions. Pydantic and downstream checks still govern types, lengths, anchors, action permission and execution. Schema success alone earns no credit.
* Refusal and non-length incomplete responses with valid usage settle and stop separately. Settled length exhaustion can use existing bounded recovery. OpenAI retries that generation only under a supported same-effort policy. A partial OpenAI article is discarded. DeepSeek can still rescue a complete article preceding a truncated visual suffix. Finish Now preempts discretionary acquisition. Interrupted streams, killed workers, timeouts and unknown usage retain exposure. No ambiguous send is replayed.
* In the role order above, user payload limits are 24, 48, 112, 128, 96, 192 and 192 thousand UTF-8 bytes. Output caps are 2,048, 2,048, 3,072, 12,288, 3,072, 8,192 and 8,192 tokens. Reasoning shares that allowance with visible output. System instructions, wire schemas and images are separate. Overrides use `CONTEXT` and `OUTPUT`. Local limits remain 900 seconds per turn, 180 seconds for finalization, 180 seconds per call, 32 analytics steps, 15 research rounds, eight replans and 96 tools.
* [Credentials](../../ballagent/product.py) use `OPENAI_API_KEY` if supplied, otherwise `~/.baseball-agent-product/openai.key`. Use an operator-owned 0700 directory and a private single-link 0600 regular file. The final path is opened without following symlinks. The original DeepSeek credential options remain. Only selected providers need keys. No keys in model data or telemetry. Errors expose closed categories. SQL has a closed AST and locked DuckDB with external access disabled. The spawned SQL child gets only thread limits. Python uses an empty environment and isolated mounts without host home, processes or network. Tests cover both credential names.

## Processing permissions

**The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".**

The [Retrosheet notice](https://www.retrosheet.org/notice.txt), [source inventory](../../ATTRIBUTION.md) and [workbench boundaries](WORKBENCH_SECURITY.md) informed the common subset. Retrosheet's notice accompanies shared requests. Operator-authorized user tasks, project-authored editorial and contract records, analytical guidance and eligible Retrosheet findings can participate. The explicit common policy applies from the start of every mixed-provider turn, including earlier DeepSeek roles.

* [Transfer checks](../../ballagent/processing.py) run before serialization. SQL exposes only authorized Daily Logs and eligible artifact inputs. Physical registration omits linked game and player keys from other sources. Team codes and Retro keys remain. The existing reader switch stays on because local Retrosheet permission requires it. External discovery, document reading, standalone provider content and live Search/Fetch are closed for all matched arms. Ordinary DeepSeek research settings remain independent.
* No OpenAI permission was presumed for Statcast results, private name registers, private knowledge partitions, prior external passages or conversation state from a different profile. Reusable tables require eligible lineage. Only eligible revalidated Python rasters with parent handles can travel through the product vision path. Portraits, native charts, tactical boards and orders compile locally. The study leaves all seven roles in place. Roles are invoked as needed. No live public research quality inference is possible here.
* Only use questions authorized for both processors. Software cannot establish rights in pasted text. OpenAI requests specify `store=false` and explicit caching without breakpoints. [Data controls](https://developers.openai.com/api/docs/guides/your-data) describe potential abuse-monitoring retention, ordinarily up to 30 days with exceptions. No zero-retention claim or account credit entitlement is inferred.

## Models and costs

Checked the [model catalog](https://developers.openai.com/api/docs/models), [selection guidance](https://developers.openai.com/api/docs/guides/model-selection), [pricing](https://platform.openai.com/docs/pricing) and [cache categories](https://developers.openai.com/api/docs/guides/prompt-caching) on December 27. Authenticated project checks confirmed all four IDs. Each also generated the correct synthetic result on the requested ID. These checks cover different features across the family.

| Requested and returned model | Live synthetic check | Supported effort | Uncached / read / 30-minute write / output USD per million |
|---|---|---|---|
| [gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | Text | none, low, medium, high, xhigh, max | 0.10 / 0.01 / 0.125 / 0.50 |
| [gpt-6.1-terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra) | Synthetic image and structured response | same as Luna | 1 / 0.05 / 1.25 / 5 |
| [gpt-6.2-sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) | Strict decision | low, medium, high, xhigh, max | 2 / 0.10 / 2.50 / 10 |
| [gpt-6.3-astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) | Stream, later dynamic map | same as Sol | 8 / 0.40 / 10 / 40 |

All four document text and image input, text and structured output, 1,050,000 context tokens and 128,000 maximum output tokens. [Role settings](../../ballagent/role_settings.py) default OpenAI to low and reject DeepSeek thinking switches, sampling overrides and direct recovery on this route. Effort labels are provider-specific. Above 272,000 input tokens the published long rates double input categories and multiply output by 1.5 for the whole call. The client refuses estimated bounds above that threshold. Cache writes replace ordinary input pricing on that portion. Twelve-hour writes cost twice the 30-minute rate and were never requested.

The [DeepSeek rates](https://api-docs.deepseek.com/quick_start/pricing/) agree with existing off-peak telemetry. Flash costs $0.15 per million uncached input, $0.003 cached and $0.60 output. Pro costs $0.66, $0.022 and $1.98. Weekday peak doubles these rates. UTC estimates omit holiday and negotiated-rate adjustments. Both providers include reasoning in output.

The private SQLite ledger reserves atomically before dispatch. Campaign records add role, provider, model requested and returned, pricing version, usage details, outcome, milliseconds, estimated nano-USD and original bound. [Reconciliation](../../tools/provider_reconcile.py) separates reported use from capacity held for unknown sends. The local ceiling is $9 cumulative for OpenAI and $0.60 for common DeepSeek. The two earlier DeepSeek panels each had a $0.35 guard. The original closed at $0.025677 before the second started. Together they settled for $0.084083 before any OpenAI spend. Outstanding exposure plus closed spend stayed below $10. Use `BASEBALL_OPENAI_LIMIT_CENTS` from 0 through 900 for a lower cap. Exposure includes unsettled and unpriced sends across restarts. OpenAI bounds use serialized bytes, framing and separate raster allowance at the write rate. Non-final calls leave $0.80 for later work and Judge leaves $0.45. These cushions can still require a safe stop or native delivery on large calls. No account, billing or credit changes.


## Study design

[Prior study controls](ARCHITECTURE_MODEL_CONTEXT_ABLATION.md) carry forward. The letters here follow the current mission. The harness labels a full investigation A, a bounded decision B and fixed writing E. Fresh private panels froze questions, independent references, scoring rules and answerability. The operator provided no optimization examples. Local checks used independent row reductions, integer counts and exact ratios against the sealed data, then verified workbench outputs. Product roles received the current user task and permitted evidence only. They did not see withheld references, grading keys or other trials.

* A conversation earns 2 for an accurate, complete, consistent, supported and well-presented answer including required visuals, 1 for useful partial delivery without a central error, otherwise 0. Count both 1 and 2 as useful. Missing required turns score zero on the scheduled denominator. Assess all turns together. Pair by case and repetition. A win means a higher grade. The release targets remain at least 80% full and 90% useful on independent evaluation.
* Anonymous answer review preserved citations and visual payloads. A second review checked sensitivity to editorial judgments on selected panels. These were agent reviews with known rubrics, without human inter-rater calibration. Style may reveal model identity. A distinct auditor checked traces. The automatic stop code alone is a poor quality measure.
* First attempts stay in the denominator. Only unstarted jobs can continue from verified manifest subsets. Online recovery inside an investigation counts toward that same attempt. Each block uses the same information and resource limits across its arms, with low effort on Sol and Astra and DeepSeek adaptive settings on product turns. Component effort controls are identified separately. All case panels were independently answerable with no genuine missing partitions or source-access denials.
* Times below sum elapsed turn milliseconds, including local processing. They are descriptive, with warm-up, concurrent scheduling, provider load and caching uncontrolled. Token ranges are per individual settled request. Costs use reported usage at the rates above. Reasoning is a subset of output. A missing usage record contributes only to exposure. The caps were chosen before seeing the final costs. No change to production allocation followed a trial.

## A. Writing with fixed evidence

Two new packets tested competition ranks with ties and a required chart, then a conditional pitching rate with exposure, a closest pair and an interpretation caveat. For each packet, each writer ran twice per view. Ordinary removes the derived comparison projection. Checked retains it with the same underlying admissible findings. Frozen evidence and rendering contracts were reused, without re-running autonomous research. Each cell below has four deliveries. The costs and times combine both views.

| Writer | Ordinary full | Checked full | Useful | Checked wins / losses / ties | Sends | Seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Flash | 3 | 3 | 8/8 | 1 / 1 / 2 | 16 | 77.838 | 0.011372 |
| Sol | 4 | 4 | 8/8 | 0 / 0 / 4 | 16 | 38.608 | 0.139558 |
| Astra | 3 | 3 | 8/8 | 0 / 0 / 4 | 16 | 50.725 | 0.568032 |

All 24 got the main quantities, comparison direction and ranks right. All 12 requested charts conveyed the correct data. Primary review gave 20 full and 24 useful. Flash omitted a season qualifier on one ordinary answer and inferred too much about park location from a home designation on one checked answer. Astra exposed poorly rendered math on the second rate trial in each view. The second reviewer gave 21 full, tolerating those two presentations and flagging another scope omission. Within each view Sol led each other writer 1 / 0 / 3. Astra versus Flash was 1 / 1 / 2. The scores show no net gain from the checked view on these simple packets. Its selectors were optional. Arithmetic success does not establish use of a particular selector.

## B. Bounded analysis and decisions

Each low-effort arm had two SQL tasks, one follow-up interpretation, one strategy decision and two evidence decisions under three projections. The SQL key checked all 30 groups including conditional population, components, rate and method. Execution alone earned no pass. All six SQL results matched. All three state interpretations were correct.

| Arm | Exact passes | Sends | Input per call | Seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|
| Flash low | 9/10 | 10 | 1,922–9,308 | 48.461 | 0.010501 |
| Sol low | 10/10 | 10 | 1,739–8,765 | 25.322 | 0.095854 |
| Astra low | 9/10 | 10 | 1,729–8,733 | 25.355 | 0.340744 + hold |

Flash added a correct scope gloss to a required exact evidence handle, a contract failure with correct meaning. Astra's strategy request returned HTTP 400, leaving nine of nine completed operations correct. It was the first dynamic strategy map failure. We retained no raw error body and cannot establish the exact cause. A new synthetic map passed after the isolated input-format change. We kept the original failure and did not resubmit that task. This blocks inference about relative planning ability. Sol versus either other model was 1 / 0 / 9. Flash versus Astra was 1 / 1 / 8.

## C and D. Complete investigations and selective substitution

The same four development questions as the [before and after study](EVIDENCE_COMPARISON_RELIABILITY.md) tested local source routing, ranked rate graphics, a two-turn population change and role-specific denominators. These are matched diagnostic cases, already exposed. The common profile narrows available sources. In particular it removes an alternative source that differed by one at-bat. Do not attribute that difference to model quality. Each arm ran five turns through the existing seven-role controller. The research role had no eligible external task. Sol's writing and exact-handle record motivated the last two arms.

| Allocation | Full / useful of four | Sends | Input / output | Reasoning | Seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|
| Existing heterogeneous | 4 / 4 | 32 | 135,726 / 11,033 | 6,156 | 100.738 | 0.026075 |
| Flash | 4 / 4 | 35 | 155,788 / 17,129 | 11,426 | 114.972 | 0.026364 |
| Sol | 4 / 4 | 34 | 136,824 / 5,254 | 0 | 104.180 | 0.326188 |
| Astra | 4 / 4 | 32 | 128,590 / 4,759 | 60 | 112.239 | 1.219080 |
| Existing + Sol Composer | 4 / 4 | 33 | 133,973 / 8,221 | 3,427 | 95.299 | 0.103972 |
| Existing + Sol Judge and Composer | 4 / 4 | 36 | 143,709 / 7,186 | 1,460 | 99.692 | 0.162780 |

Primary grades tied 0 / 0 / 4 for every pairing. Second review of the four unmixed arms gave 15/16 full and 16/16 useful, downgrading a modern team nickname on a historical Astra answer. Both mixed arms received single primary grading. All six revised populations were numerically correct. All six requested charts were delivered. Sol used an isolated Python image and the other arms used native charts. Three deliveries had an incomplete presentation flag despite usable graphics or a complete answer. Two Flash schema errors, invalid analytical JSON and an interpretation type error, recovered within the original trials. A no-feasible-path stop also coincided with correct delivery. Neither isolated gains nor added coordination costs predict a product quality advantage here.


### Supplemental held-out conversations

The next block froze two new conversations and five allocations separately. H1 required a role contrast, then a narrower population and a sign-change test. H2 required conditional exposure, precision, a chart and causal restraint. Both were independently answerable. Scores are primary grades by case. Seconds cover saved turns only. Sends and spend include the two interrupted writes.

| Arm | H1 | H2 | Sends | Saved seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|
| Existing | 0 | 1 | 34 | 271.695 | 0.048955 |
| Flash | 1 | 1 | 29 | 143.102 | 0.027815 |
| Sol | 0 technical | 1 | 15 | 25.104 | 0.152856 |
| Astra | 0 technical | 1 | 25 | 75.162 | 1.178344 |
| Existing + Sol Composer | 2 | 2 | 29 | 108.406 | 0.104315 |

* **All scheduled and independently answerable** yielded 2/10 full and 7/10 useful. Second review gave 4/10 and 7/10. On eight complete deliveries the primary count was 2/8 and 7/8. H2 was the only fully matched case across five arms. All five got its requested statistics, nearest pair, gap and interpretive caution right. Four delivered graphics and one used scaled text bars. The primary reviewer deducted for text-only bars and scope, excess imprecise digits, an over-rounded lead and unrendered math. The second accepted the bars and math. Strict presentation and secondary claims drove much of the separation.
* **H1 failure sequence** began with the heterogeneous Planner adding a batting-order condition to a pitching role. Review repaired an outs multiplier but missed the population error on revision. The original counts remained stored yet were absent from the selected final evidence. Both change-of-sign judgments were lost. Flash recovered the multiplier and gave correct prose, but an admitted appendix mislabeled a home subset as the full population. The mixed answer retained both baselines and supported both changes after one recovered analytical schema error.
* **Two local write failures** occurred while an export test filled temporary storage. The first Sol turn and second Astra turn could not be saved. The Astra first answer was correct. Sol had no usable state for the follow-up, which was never sent. The missing deliveries receive zero in the schedule. They say nothing about comparative reasoning. All 16 affected sends settled, costing $0.074842 for Sol and $0.430320 for Astra. No replay. The export suite was isolated onto another volume. Only untouched work resumed.
* **Scheduled pair counts** for mixed versus each other arm were 2 / 0 / 0. Flash versus each of the other three was 1 / 0 / 1. Those three tied pairwise 0 / 0 / 2. On H2 alone mixed won against each and the others tied. The primary comparison is sensitive to missing records and editorial scoring. Even the accurate mixed H1 had independently sampled upstream decisions. We cannot assign the win to the writer alone.

## E. Relevant history and state

The two bounded evidence decisions in B used an identical core digest within case. They required selecting the applicable table, checking methodology and deriving rate relationships. The longer treatment added real superseded analyses spanning seven seasons. The current artifact appeared alongside relevant older alternatives. The correct handle had the same position in both tasks, a possible cue. Candidate count and rank information did not give away the desired rate gap.

| Policy | Compact, exact of 2 | Current, exact of 2 | Extended, exact of 2 | Compact input | Current input | Extended input |
|---|---:|---:|---:|---:|---:|---:|
| Flash direct | 0 | 0 | 0 | 3,688–3,712 | 4,261–4,288 | 9,256–9,283 |
| Flash low | 2 | 1 | 2 | 3,713–3,737 | 4,286–4,313 | 9,281–9,308 |
| Sol low | 2 | 2 | 2 | 3,415–3,423 | 3,931–3,938 | 8,758–8,765 |
| Sol medium | 2 | 2 | 2 | 3,415–3,423 | 3,931–3,938 | 8,758–8,765 |
| Astra low | 2 | 2 | 2 | 3,383–3,391 | 3,899–3,906 | 8,726–8,733 |

Direct Flash gave descriptive scope in place of the handle on all six, with three incorrect pitching-rate gaps but three correct batting-rate margins. The information was present. Low effort fixed all six margins and five exact references, winning 5 / 0 / 1. Sol medium tied Sol low 0 / 0 / 6. Extra direct and medium arms cost $0.004485 and $0.072500, taking 8.808 and 17.214 seconds respectively. This supports selective reasoning on comparisons. Neither extending history nor increasing Sol effort showed a consistent advantage. These are short calls relative to documented capacity. They cannot establish long-window limits.


### Three-turn development challenge

A separate fresh conversation narrowed an earlier population, suggested a nonexistent field with a fallback and then requested subtraction using both previous results, including a signed difference and reversal judgment. Both blind reviewers gave the same scores. The rubric here emphasized method, continuity and accuracy. Visible raw math on some deliveries remains an editorial caveat.

| Arm | Grade | Sends | Per-call input | Seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|
| Flash | 1 | 32 | 2,226–18,983 | 223.344 | 0.039616 |
| Sol | 2 | 25 | 2,015–7,597 | 93.491 | 0.269326 |
| Astra | 2 | 25 | 1,976–8,130 | 101.907 | 1.066784 |
| Existing + Sol Composer | 0 | 33 | 2,164–9,465 | 132.292 | 0.086498 |

All arms got the first two turns right. Sol and Astra tied and each beat Flash and mixed once. Flash beat mixed once. This is one case with four attempts, two full, three useful. No technical or coverage losses.

* Sol, Astra and Flash entered the last Analytics step with only the narrower table. All recomputed the missing broader total, used the retained subset, checked direct residual totals and got the arithmetic and reversal right. Several invalid string operations were recoverable. No evidence of remembering two complete historical artifacts. The evidence was already missing when analysis began.
* Flash also recovered from a private intermediate and a Python type error. A supplementary headcount included people without a batting-order slot. Independent row reductions with and without the slot requirement changed both counts materially while reproducing identical hits and at-bats. Judge accepted an inference beyond the verified operands. This is a population error in an extra claim.
* In mixed, interpretation recognized the dependency but did not activate subject carryover. Analytics began without either prior table. A spurious single-game date replaced the season, and a mistaken lineup definition survived until review. Review corrected the latter and admitted the wrong time slice. Sol wrote a false tie from that evidence. A writing upgrade could not restore the missing operands. This does not isolate a provider effect because upstream decisions were sampled anew.

## Expenditure and verification

The campaign recorded **620 sends**, including the initial 76 DeepSeek sends and five synthetic probes. There were 619 settled sends and one closed unknown. The 539 common-study sends plus five probes matched the common ledger exactly. On saved turns the reconciler verified role allocation, requests, usage, timing, reported model, pricing and estimated cost. For the two missing turns it matched identities, allocations and settlement directly. No outstanding active dispatch or paid research-tool operation remained.

| Provider and scope | Settled sends | Input | Cached input | Output | Reasoning reported | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|
| DeepSeek before common policy | 76 | 384,807 | 159,744 | 45,671 | 32,955 | 0.084082720 |
| Common Flash | 250 | 1,250,626 | 564,224 | 180,533 | 130,878 | 0.212972772 |
| Common Pro | 38 | 155,342 | 99,840 | 12,826 | 0 | 0.064223280 |
| Luna | 1 | 63 | 0 | 5 | 0 | 0.000008800 |
| Terra | 1 | 133 | 0 | 23 | 9 | 0.000248000 |
| Sol | 144 | 608,053 | 0 | 21,613 | 702 | 1.432236000 |
| Astra | 109 | 453,957 | 0 | 18,599 | 242 | 4.375616000 |

No OpenAI cache writes were reported. DeepSeek has no separately counted write charge here. Zero reported reasoning does not imply an absence of reasoning. The synthetic checks account for $0.003290800 within the OpenAI total. All settled calls returned the requested model ID.

* Measured usage at list rates totals **$6.169387572**, including **$5.808108800** for OpenAI. These estimates are independent of account benefits. Actual invoices, account balance and available benefits were unavailable.
* One additional Astra strategy call has no reported usage or cost. Retain its full **$0.330400000** reservation. Maximum recognized exposure is **$6.499787572**. The $10 allocation leaves **$3.500212428** after that hold. The tighter local caps leave **$2.861491200** for OpenAI and **$0.322803948** for common DeepSeek. No limit was raised and no attempt was replayed.
* The separately staged export passed **1,448 Python tests and six client tests** after the offline storage change at `208174c`, public `b3a8a39`. The previous 1,446-test run covered the exact evaluated runtime. The storage change was confined to the experiment runner and tests.


## Reproduction and safeguards

Follow the [private manifest procedure](ARCHITECTURE_MODEL_CONTEXT_ABLATION.md) on a compatible sealed edition. Keep an isolated directory per campaign, readable only by the operator. Freeze panel bytes, hashes, splits, schedules, grading criteria and verified packet digests. For matched processing set `"processing":"common"` and `"sources":{"web":true,"index":"none","standalone":false}` at the manifest root. Use fresh jobs and unique names throughout. Commands below are illustrative. Commands with `--live` can cost money.

```bash
python3 -m tools.provider_smoke gpt-6-luna text --live
python3 -m tools.ablation MANIFEST PRIVATE_OUTPUT --live
python3 -m tools.provider_reconcile MANIFEST PRIVATE_OUTPUT
# For an interrupted schedule, include every separately frozen untouched subset
python3 -m tools.provider_reconcile MANIFEST PRIVATE_OUTPUT --continued SUBSET
```

* Models accept `production`, `F`, `P` or exact model IDs. Optional job-level `roles` accepts entries such as `{"composer":{"model":"gpt-6.2-sol","effort":"low"}}`. The harness applies only supported model, thinking and effort fields. Use an explicit arm label and the same repeat and case identifiers. Use A/seven even for mixed allocations.
* E compares `ordinary` with `current` on a single frozen packet with `require_comparisons` true. B supports `sql`, `plan`, `reading` and `check`. Only the last varies `compact`, `current` and `extended` with verified archived tables. [Probe scoring](../../tools/ablation_scores.py) uses `probe_report` for B. Use `blind` then `report` for A and E, locking grades before opening the private mapping. Do not combine a development split with held-out evidence.
* Reconcile original requests against the private ledger even when a transcript is missing. After any interruption, preserve job claims and review the STOP marker before continuing. A continuation contains only previously unclaimed jobs with identical controls. Preserve all priced, unpriced and missing turns separately. The [runner](../../tools/ablation.py) now checks free space before starting a job or turn and publishes complete receipts by syncing a pending file and linking it once. It never replaces an existing receipt. This separate post-study safeguard cannot reserve disk capacity or recover the lost turns. Keep evaluation and disposable tests on different volumes.
* Offline tests cover sanitized auth and rate failures, timeouts, refusal, cancellation, Finish Now, strict and dynamic schemas, unknown cache and missing usage, reasoning exhaustion, interrupted streaming, scope locks, mixed handoff, sandbox isolation, limits and recovery. Live checks were limited to successful smoke features and the observed product paths. Authentication failures and rate limits were simulated deliberately. No raw messages, account records, test questions, truths, schedules or local data accompany this publication.


## Decision

**Independent acceptance was not achieved.** All arms received full marks on four reused cases. The harder held-out block missed both thresholds on the scheduled denominator. It also missed them across the eight delivered conversations, although they were all answerable. The three-turn challenge was developmental. The writing repeats and context variants are clustered on a few packets. Pooling all of these into an acceptance percentage would overstate the independent evidence.

The clearest causal evidence is a fixed routing defect. The next strongest observations concern selective reasoning and state selection. Failure can precede a well-written answer by several stages. Checked comparisons preserve arithmetic for an admitted population but do not certify that population, the meaning of auxiliary counts or the inclusion of earlier evidence. The component study favors testing Sol further. Neither a universal provider change nor removal of roles is supported. No broad claim about provider reliability, long-window capacity, coordination overhead or live web research follows.

Next, test explicit retention of both named operands across revisions and a check that appendix scopes match their captions. Compare those interventions under existing DeepSeek before substituting models again. Reconcile graphic receipts with actual delivered visuals. Keep a separate protected output volume. Prioritize a new blinded, repeated sample of difficult follow-ups, with balanced evidence positions, unseen subjects and independent population checks. Add external research only with an independently authorized common license and tool set.

No further spend is needed to reproduce the offline checks. For planning, a future 16-conversation block with Flash, Sol, Astra and the writer-only allocation at the three-turn rates would cost about $23.40 for one pass across all four. A $30 ceiling would leave about $6.60 for variation and safe finalization. This is an estimate for a separately approved experiment, with no authority to extend this campaign. Reprice and reassess after the first four matched conversations. A larger independent acceptance study would still be necessary.
