# Full DeepSeek reasoning in the Research Desk

**Light and Standard keep thinking enabled for every cognitive role on every normal research call.** The desk opens at Standard / Medium. A profile selects models. Effort controls how those models reason. The same rule applies to a one-field decision, a complete analysis and a final article.

## What changed

Previously, Semantic Interpreter, Orchestrator, Planner and Web Research used direct mode. Analytics could start there at Low and switch there after feedback or schema errors. Judge classified the review by its evidence and could disable thinking. Composer varied effort or used direct mode based on presentation, question content, table complexity, conflict signals and editing state. Some length recoveries switched to direct mode. This made two operations under the same preference use different inference settings.

[Role resolution](../../ballagent/role_settings.py) now freezes one DeepSeek configuration per role at admission. The [worker](../../ballagent/delivery.py) activates that snapshot. The application never interprets a selector, identifier, JSON schema or short answer as a reason to disable thinking. In particular, schema and artifact inspection, analytical feedback, simple analysis, format correction, review classifications, `selecting_order`, `selected_order`, `failed_selections`, `article_only`, `editorial_retry`, proofreading, acquisition stops and Finish Now leave DeepSeek effort unchanged. Changing a browser control during a turn affects the next submission.

No additional calls are required. Existing arithmetic, validation and database lookups remain deterministic. The seven roles, routing, Shared Research Workspace and Research Artifact contracts stay in place.

## Provider requests

DeepSeek's [model catalog](https://api-docs.deepseek.com/quick_start/pricing/) lists `deepseek-flash` (DeepSeek-V4.1-Flash-1214) and `deepseek-v4-pro` (DeepSeek-V4-Pro-0813). These are hosted versions behind the existing model names. The [thinking guide](https://api-docs.deepseek.com/guides/thinking_mode/) documents three distinct enabled settings. The provider maps the compatibility value `medium` to `high`, so the desk sends the canonical values below.

| Desk preference | Light and Standard, all roles | Expert, Analytics / Judge / Composer | Other Expert roles |
| --- | --- | --- | --- |
| Low | `low` | `low` | `low` |
| Medium | `high` | `medium` | `low` |
| High | `max` | `high` | `low` |

The [Chat Completions adapter](../../ballagent/model.py) sends top-level `thinking`, `reasoning_effort` and `max_tokens`. For example, Standard / High Planner includes these fields.

```json
{
  "model": "deepseek-v4-pro",
  "thinking": {"type": "enabled"},
  "reasoning_effort": "max",
  "max_tokens": 16384,
  "response_format": {"type": "json_object"}
}
```

Ordinary requests omit sampling overrides and provider tools. Structured calls use JSON objects. Articles use text and request usage when streaming. The adapter keeps hidden reasoning out of previews, evidence, subsequent prompts and metrics. Only token counts are needed for accounting.

Expert still uses `gpt-6.2-sol` for all seven roles through the [Responses adapter](../../ballagent/responses.py), with `reasoning.effort`, `max_output_tokens` and `store=false`. Its existing low-effort exceptions for analytical feedback, corrections, selected editorial operations and end-of-turn pressure remain. Its prompt cache policy and recovery behavior are unchanged.

## Local output budgets

Flash and Pro denote the model names above. Output limits are per call at every effort level. The final column is also the previous local DeepSeek limit for each role.

| Role | Light | Standard | DeepSeek tokens | Expert tokens |
| --- | --- | --- | ---: | ---: |
| Semantic Interpreter | Flash | Pro | 8,192 | 2,048 |
| Orchestrator | Flash | Flash | 8,192 | 2,048 |
| Planner | Flash | Pro | 16,384 | 3,072 |
| Analytics | Flash | Flash | 24,576 | 12,288 |
| Web Research | Flash | Pro | 16,384 | 3,072 |
| Judge | Flash | Flash | 24,576 | 8,192 |
| Composer | Flash | Flash | 32,768 | 8,192 |

The [Chat Completions specification](https://api-docs.deepseek.com/api/create-chat-completion/) allows up to 393,216 generated tokens within a 1M context. Reasoning and the visible result share the completion limit. A model could previously consume the whole allowance before returning a decision.

These limits give interpretation and coordination room to resolve ambiguous constraints. Planning and navigation need more space to reconcile dependencies and sources. Analytics may also produce a program, and Judge may trace multiple methods and populations. Composer gets the largest allowance for an evidence review, writing and requested selectors. The existing local configuration ceiling of 32,768 remains. These are engineering defaults pending live evaluation. No limit guarantees visible output or a particular reasoning length.

Operator `OUTPUT_<ROLE>` limits under `BASEBALL_PRODUCT_` still take precedence. Explicit server generation or model pins remain custom experiments outside the profile selectors. An explicitly disabled thinking pin can still configure a custom role. The cloud demo keeps its smaller role limits and daily caps. Historical non-product evaluation transports retain their separate policies.

## Spending and finalization

[Reservations](../../ballagent/product.py) use the serialized request size, 512 tokens of framing allowance and the actual output limit. Each attached image replaces its encoded URL length with a 1,024-token allowance. The [price calculation](../../ballagent/telemetry.py) uses peak cache-miss and output rates for the bound. A valid response settles prompt and completion usage once. Reasoning tokens are a component of completion usage. Missing pricing details leave the monetary bound outstanding.

The previous two-cent allowance could not cover even the new Flash Composer output alone at peak rates. [Interactive checks](../../ballagent/interactive.py) now use the frozen model, output, context and image limits for future stages.

- Acquisition and authorized standalone tools leave room for one Judge and one Composer call on DeepSeek. Judge leaves room for Composer. Composer spends against the remaining balance.
- For each future stage the estimate uses the configured projection bytes, 32,768 bytes for instructions, schema and serialization, 512 tokens for framing and 1,024 per image slot. At default settings the combined estimate is $0.2049024, including $0.10752 for Composer.
- Admission also checks the first role's output and framing. The initial minimum remaining allowance is $0.2148864 for Light and $0.23801856 for Standard. Expert retains its threshold above $0.80. The browser uses the server's values. Actual input size can raise the required amount.
- The projected room for future calls creates no charge or separate hold. Each send must still fit its own bound under the writer lock. Concurrent usage, large envelopes, repeated reviews and multiple composition calls can still exhaust the allowance. Account limits, prior holds, permissions and historical usage remain intact.

## Recovery and limits

[Generation recovery](../../ballagent/agent.py) operates on a settled length stop or reasoning-only result. When eligible and time permits, a single fresh decision narrows the immediate task with the same model, thinking, effort and output limit. [Article recovery](../../ballagent/editorial.py) requests a compact answer from the retained evidence and drops optional layout work. A complete article can survive an incomplete optional visual suffix. Truncated code and partial JSON never authorize execution. Existing shape corrections can explain malformed fields without replaying hidden reasoning.

Semantic Interpreter defaults to `off` for exhaustion recovery and can fall back to the original question. Other roles default to `same`. Proofreading and visual repair skip the extra exhaustion attempt. Obsolete `RECOVERY_<ROLE>=direct` pins are rejected. Use `same` or `off`. A further failure or capacity stop follows the existing assessed or explicitly provisional delivery paths where evidence permits.

Cancellation, provider restrictions, cooldowns, timeouts and unknown usage keep their existing protections. Ambiguous HTTP sends retain the full bound and are never automatically replayed. Finish Now stops acquisition and protects time for review and writing. Default local wall limits remain 900 seconds per turn, 180 seconds per model call and 180 seconds for finalization. Time limits can end a request before the token ceiling. The 48,000-character article limit still applies.

The [detailed data policy](DETAILED_DATA_PROCESSING_POLICY.md), read-only production access, sixteen analytical relations, Data Foundation, Curated Data Mart, Shared Knowledge, SQL and Python semantics and visual components are unchanged. Search and Fetch still require their existing permissions. Web content access remains limited. PostgreSQL and native DeepSeek search stay disabled on the serving edition. Proxy settings are unchanged.

## Offline verification

[Independent wire tests](../../tests/test_full_reasoning.py) intercept the serialized request inside HTTPX and inspect the outstanding SQLite reservation before returning synthetic usage. The matrix exercises 22 sends per profile and effort pair, covering 132 DeepSeek envelopes across all 42 role combinations and 66 Sol envelopes. It checks actual model names, effort, output caps, structured and streaming options, snapshot isolation, hidden reasoning exclusion, Finish Now and settlement. Additional cases cover cancellation, timeout, cooldown, prior holds and low-balance finalization. Existing workflow tests exercise exhaustion, malformed output correction, second failures and retained measurements. An additional disposable test exhausted Planner's entire allowance across the six DeepSeek settings. All six runs narrowed the next decision, kept the model and effort, executed the synthetic measurement once and delivered the reviewed result.

```bash
python3 tools/offline_tests.py
node --test tests/client.test.cjs
python3 -m tools.visual_smoke
```

The browser smoke test uses a disposable listener, synthetic credentials and a fixture worker. It checks all nine selections, preference persistence, reset, mid-turn changes, Cancel and Finish Now. No paid OpenAI or DeepSeek requests were made. Live answer quality, model latency, truncation frequency and cost per research turn remain unmeasured.

| Verification | Development checkout | Separate public export |
| --- | --- | --- |
| Python regression suite, including security and accounting | 1,951 passed | 1,951 passed |
| Node client suite | Passed | Passed |
| Chromium 153 smoke test | Passed | Passed |

Browser preference and submission checks passed at 320, 390 and 1,280 pixels. Development expenditure was $0.00 for each provider. A separate read-only status check confirmed the conversational desk was configured with all sixteen relations and the Standard / Medium role defaults.
