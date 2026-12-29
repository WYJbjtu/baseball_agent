# From pitch observations to defensible comparisons

> The aggregation restrictions described in this review have been retired. See the [current policy for detailed observations](DETAILED_DATA_PROCESSING_POLICY.md).

This follows [Investigation completion](INVESTIGATION_COMPLETION.md). The hard part in these checks was often **which observations belong together**, not the arithmetic. The system could run a valid query, support a table and still answer a different question. A method in context can help. It cannot certify that the model used it.

**Edition note:** The results here describe the earlier 26-field installation and the first 17-method playbook. The [foundation upgrade](DATA_FOUNDATION_UPGRADE.md) adds ordered and situational observations, new relations and five more methods. Its independent controls and model runs use different data, not a repeat of this matched trial.

## What changed

* [Read-only source profile](../knowledge/PITCH_DATA.md): both sources have enough information for player-games, terminal outcomes, opponent edges, count states and contact comparisons. They do **not** provide ordered PA/pitch keys, verified role, club or base-out state. A field being present doesn't mean the year's tracking or the season itself is complete. The retained samples and ingestion filters matter.
* [Shared Knowledge and retrieval](../knowledge/SHARED_KNOWLEDGE.md#analytical-playbook): 17 short, independently discoverable methods. The catalog suggests direct fields, derived populations, useful approximations and missing inputs on the actual logical schemas. Planner can see a way to make a comparison without prescribing it. Analytics gets construction details; Judge gets checks on executed work; Composer gets the meaning and limits of the result. They are not new facts, tools, compulsory steps, generated reports or prebuilt statistics. Unlisted investigations can still use the existing guarded SQL and isolated Python.
* The changes preserve the seven roles and the independent decision to assess, repair, explain or stop. A failed unpublished transformation can now elicit advice to put conditional aggregates in the first grouped read. There is no new release path. On eligible results, grouping metadata and explicit count operands travel with the existing units, role, sample and filter bindings. A visual can carry a numerator and denominator without pretending the latter validates a statistical model. None of these annotations prove that an arbitrary formula or cohort is correct.

## Matched live comparisons

On 2026-12-23, four independently chosen investigations were sent unchanged to two frozen product builds, once per build, using fresh turns without prior answers. The comparison was local development `d6deba2` (existing Wiki, tool guidance and prompts, **not** an empty prompt) versus an integrated candidate with the new method retrieval, catalog and role guidance (playbook digest `a369cbb7939a`). These were open baseball questions, not lists of required tool operations. No expected result was supplied. The runs used `delivery.deliver`, not hand-written queries passed off as agent work. The main comparison is a **bundle**, not a causal ablation of the retriever alone. A separate narrower test follows below.

Same configured local profile, source permissions and role settings: `deepseek-v4-pro` for Semantic Interpreter and Planner, `deepseek-flash` for the other active roles, with the same existing adaptive thinking, recovery and budget policies. Web and native DeepSeek search/tools were **off** on both sides. Only local research is tested. Some runs overlapped; backend latency, cache hits, fresh choices and time remaining can differ. No new paid service. No live browser measurement is implied by these text turns.

Worker **seconds / model sends / estimated USD**, then SQL/Python executions and the product's disposition. Estimates use the local cache-aware rate snapshot, not invoices. `+ ?` is an unpriced send. Execution counts include unsuccessful or private attempts. A supported disposition is **not** an independent correctness grade.

| Investigation | Baseline | Guided candidate |
|---|---|---|
| Repeat matchups, 2023 | 818.148 / 39 / .119532 + ? · 14/0 · partial | 116.634 / 10 / .028763 · 2/0 · supported |
| Lifted contact, 2016 vs 2025 | 269.241 / 15 / .050807 · 6/1 · unanswered | 626.942 / 42 / .162329 · 18/4 · supported |
| Relief entry and whiffs, 2024 (Chinese) | 840.284 / 44 / .166173 · 12/0 · partial | 143.022 / 14 / .031534 · 4/0 · supported |
| Pitch choice by count, 2022 | 112.731 / 11 / .024124 · 2/0 · supported | 549.945 / 44 / .118976 · 16/0 · supported |
| Sum of worker times, not elapsed campaign time | 2,040.404 / 109 / .360635 + ? · 34/1 | 1,436.543 / 110 / .341603 · 40/4 |

On these turns guidance coincided with substantially better **completion** on the first three questions. It did not consistently reduce model work or improve interpretation. In fact the fourth became much slower, and the season comparison needed several review cycles. There is no basis here for a general speed, accuracy or cost claim.

### Independent verification

All checks below use `game_type='R'`. The checks reread the original authorized data rather than treating the agent's own tables or a second model as a gold standard. Independent Python counters used Arrow batches on archive years and the guarded read-only PG reader for recent years. Public numbers are aggregate checks, not runtime fixtures. To reproduce on another installation, check the [source editions and coverage](../knowledge/PITCH_DATA.md) first. Small changes in tracking, classifications or filters can change these numbers.

**1. Did strikeouts become less common on the second meeting within a game?** The baseline correctly declined to treat its 116,104 first observations versus 44,391 second observations as matched. It did not finish matching before the acquisition deadline. The candidate actually paired both meetings and delivered the comparison, counts and discordant cells.

Independent check: collect completed events by `(game_pk, pitcher, batter)`; exclude missing, truncated and administrative outcomes, count both strikeout codes. Reject groups with repeated innings, sort the remaining trips by inning and compare the first two. Of 44,394 groups with at least two completed outcomes, **44,303** qualify. The contingency counts (neither K, first only, second only, both) were **27,042 / 8,082 / 6,622 / 2,557**. Thus **10,639/44,303 = 24.014%** versus **9,179/44,303 = 20.719%**, second minus first **−3.295 percentage points**. The delivered core numbers agree.

The exclusion explanation was incomplete: the candidate reported 49 ambiguous pair-games among those reaching two distinct innings; another 42 had repeated outcomes entirely in one inning. Its paired standard error of 0.273 points matches the independent-pairs formula but not an analysis of dependence across players or games (2,429 games contribute). Survival and elapsed game time are plausible confounders; neither the direction of selection nor a familiarity effect is identified.

**2. Was there more lift, and what happened to contact value?** The baseline produced private-only transformations and repeated schema failures, then delivered a study proposal without measurements. The candidate changed its own angle threshold during revision, finally used ≥25°, and measured both engines. Judge caught an initial comparison with unequal actual and expected samples. Later computations matched the rows. The result was useful, not a clean first pass.

Independent check: among `hit_into_play` rows, count by angle, known outcome and estimate presence, using singles through HR as hits. The angle-known lifted shares were **38,141/125,291 (30.44%)** and **42,352/124,532 (34.01%)**. On the smaller angle-and-xBA subset the answer used **37,285/123,881 (30.10%)** and **41,335/122,582 (33.72%)**. Both show an increase, with different denominators. Recomputing the latter cells gives:

| Season and angle | Hits / matched contacts | Actual | Mean xBA | Mean contact xwOBA |
|---|---:|---:|---:|---:|
| 2016 ≥25° | 7,267 / 37,285 | .1949 | .1908 | .3065 |
| 2016 lower | 34,003 / 86,596 | .3927 | .3841 | .3906 |
| 2025 ≥25° | 7,879 / 41,335 | .1906 | .1898 | .3102 |
| 2025 lower | 32,189 / 81,247 | .3962 | .3908 | .3996 |

These agree with the answer. A sensitivity claim **mixed bases**: 29.6% and 33.9% use all known lifted angles over all in-play rows, not just the estimate-present numerator. Counting only the latter against all in-play rows gives 28.94% and 33.10%. Holding 2016 group values fixed, the mix term is about −.0030 xwOBA, but this arithmetic does not show which individual balls were replaced or whether a swing change paid off. The answer overreached there. Even the direction of the lifted-versus-lower hit-rate contrast depends on what “lifted” means: at ≥10°, the matched lifted rates are .3905 and .3719 versus .2713 and .2698 below. The 10°–25° group matters.

**3. Do later relief entrants miss more bats, and does pitcher mix matter?** For each pitcher-game take the minimum observed inning over **all** pitches. Exclude inning-one entrants; contrast 2–6 vs 7+. Both builds recovered **4,116** vs **11,692** outings and **99,377** vs **193,546** pitches. It is a proxy, not an official role. The baseline included bunt attempts in swings but not missed bunts in misses. It delivered the crude comparison and outing averages, not the requested pitcher composition check. Candidate Analytics improved on a confused initial assignment, and after review actually compared a common set of pitchers.

Independent check: accumulate descriptions by pitcher-game, then pool by pitcher and entry group. With `swinging_strike` and `swinging_strike_blocked` for misses and those plus ordinary fouls, foul tips and balls put in play for swings, the candidate's **10,832/46,933 = 23.08%** versus **23,177/92,491 = 25.06%** is correct. Misses per pitch are 10.90% and 11.97%, not strikeout rates. The answer's Chinese terminology blurred that distinction.

**474** pitchers appeared in both groups, but only **473** had swings in both. Averaging nullable rates separately loses one pitcher on only one side; the answer called both means a 474-pitcher comparison. On the 473 usable pairs, equal-pitcher means are **23.457% vs 23.311% (−0.147 points)** rather than the reported −0.13 points. At ≥50 swings each, 247 pairs remain and the difference is **+0.484 points**. Opportunity weights and selection matter. These are not proof of how managers deploy better arms.

**4. What comes after getting ahead versus falling behind?** The baseline quickly calculated family shares. The candidate tried an ambiguous matchup join, even explored storage order, and recovered only after review. Its final evidence grouped the current pitch by count, family and batting side. It left the divisions to composition rather than delivering calculated shares in the method. Both answers called these exact second pitches too confidently.

Independent check: count `pitch_type` by `balls,strikes,stand`, with all pitches in each cell as the base. At 0–1 versus 1–0 the candidate's CU/KC/SL/ST/SV family was **10,126/35,480 vs 6,293/28,690** for left-side hitters (+6.61 points), **19,942/56,213 vs 11,436/41,059** for right-side hitters (+7.62). Baseline included CS as breaking (+6.63 and +7.64 points). These agree after allowing for grouping choices. Count-conditioned mix is a useful tactical observation. Without ordered keys it cannot certify adjacency, the pitch that preceded a given throw, intent or effectiveness.

## A narrower test: does supplying methods alone fix a denominator?

A fifth question asked for 2023 regular-season BABIP by batting side, overall and against each throwing hand. A later frozen candidate (`f7a42960d473`) ran first with excerpts enabled, then with only `analytical_hints` returning an empty list in a private test harness. The original Wiki, catalog, instructions, models and limits were identical. No runtime test switch was added. The enabled turn had eight guidance projections and the other zero.

| Method excerpts | Seconds / sends / estimated USD | SQL/Python | Product disposition |
|---|---:|---:|---|
| Off | 118.204 / 12 / .027840 | 2/1 | supported |
| On | 144.294 / 15 / .035300 | 2/0 | supported |

**Neither was fully correct.** Independently summing the eligible terminal categories, including both sacrifice-fly codes, gives `(H−HR)/(AB−K−HR+SF)` of **14,140/47,988 (.29466)** batting left and **20,815/69,901 (.29778)** batting right. Against LHP the fractions were 2,468/8,274 vs 7,089/23,141; against RHP, 11,672/39,714 vs 13,726/46,760. The gap is not uniform. `stand` is the side on the pitch, not a permanent handedness classification.

* Off: close numerical result but only 47,978 and 69,887 opportunities. It excluded `sac_fly_double_play` from AB but failed to add the 24 plays back with the other sacrifice flies. The ending interpretation also reversed a split correctly shown in its own table.
* On: the **larger denominator error**. The first SQL grouped in-play descriptions; Judge proposed subtracting homers from those counts. Analytics reused that table, delivering .29351 and .29670 on 48,175 and 70,155 opportunities. That is a non-HR contact fraction, not the requested scoring denominator. The original grouped table had already lost the distinction. The prose overclaimed how much was explained by composition. A helpful method being retrievable does not ensure that a role notices an invalid shortcut or goes back to the right grain.

## What the context costs

The fixed Analytics instruction went from 15,702 to 12,865 UTF-8 bytes. With the current edition, enumerating all two-entry combinations gives at most 483 bytes for directions, 1,642 for execution methods, 673 for checks or 615 for interpretation, as compact JSON with title and ref. These are the automatic **method excerpts**, not the entire prompt. An explicit detail read can ask for three methods. Planner normally receives just the direction text alongside its source inventory. Additional evidence, SQL, artifact previews and Wiki guidance can dwarf these numbers.

The four guided turns recorded 78 local guidance projections (289 ms summed retrieval time, maximum 17 ms for one lookup); no Planner detail read or Analytics `retrieve_context` was needed or chosen. Retrieval did not schedule a model call. This does not establish which suggestion was followed. Across the four paired tasks, usage records with counts showed 665,204 input and 179,446 output tokens at baseline, 677,792 and 140,714 guided. One baseline send lacked settled usage. Prompt caching, different decisions, rejected work, repeated method projections and final table sizes all affect the totals.

Across all **ten** live investigations: **3,739.445 summed worker seconds, 246 model sends, $0.765377 estimated plus one unpriced send**, 78 SQL and six Python executions. No estimate for engineering time or local compute is included.

## Subsequent changes and verification boundary

The integrated candidate was frozen before later refinements. The reviewed code sharpens the explicit scoring exclusions, state-vs-sequence distinction, shared opportunity checks, handling of coexisting samples and guidance after a private result. It avoids manufacturing a grand-total rate for each of several conditional sums. It adds guidance on pitching components when credited outs are absent. A storage-order join, or a mean of potentially undefined rates, can now bring the problem to review even if lexical retrieval missed it. These are general method changes, not branches keyed to a question or its answer. **No new live success is claimed for these refinements.**

`tests/test_analytical_playbook.py` exercises bilingual discovery, unrelated requests, field combinations, source controls, private results, context limits, grouping and count/scale preservation through review and presentation on synthetic data. `tools/visual_smoke.py` checks cards and trends in Chromium, including exact numerator/denominator labels. The full offline suite, Node client tests and the browser smoke passed; see [repeatable commands](../../README.md). That verifies the tested bindings and rendering path, not that a live Composer will select a figure or that a Judge will catch every false interpretation. No turn recordings, operational logs, raw observations or benchmark-specific answer keys ship with the code.
