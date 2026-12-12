# PV2-05a.7 — Dynamic DeepSeek Adapter / Mock Acceptance

2026-12-11. AI Agent Engineering is the primary objective; Analytics Copilot is the application. Local synthetic only, default disabled. No paid calls or public API. Historical evidence and migrations are unchanged.

**2026-12-12 current status: local acceptance PASS after verified terminal repair.** See [current acceptance](pv2-05a7-verified-terminal-acceptance.md). The earlier [blocked review and failure record](pv2-05a7-final-review-blocker.md) is retained unchanged. Live execution still requires separate authorization and preflight; it was not performed.

## Architecture and actual scope

`create_dynamic_deepseek_planner` adds a versioned, server-owned configuration boundary to the existing `DurableMockPlanner`. That historical class name is retained for compatibility: its existing Compiler, Validator, revision-zero Shell, durable Planner-call Ledger, Receipt/Checkpoint, typed references and Worker heartbeat are reused without edits. It already uses the real `DeepSeekDatasetPlannerTransport` protocol. This increment supplies either an explicit Mock opener or a restricted real HTTPS opener; it creates no second execution loop.

Path: trusted harness → adapter factory → initial Ledger reservation → DeepSeek transport → Draft → server Compiler/Validator → Plan activation CAS → existing Worker/Tool/Receipt → verified scalar reference → replan Ledger reservation → continue/stop. Model output still cannot choose identity, data revision, authorization or limits.

Only rank/aggregate dynamic tools are currently supported, not all Dataset tools. The existing Prompt and Draft SHA are reused unchanged, including the historical `mock` identifier; naming is not evidence of live capability. Observations expose verified reference descriptors, not full raw rows. This limits the kinds of reasoning possible and must be assessed in future live testing.

## Network and cost boundaries

- Default config is disabled and Mock mode; no environment loading or public endpoint was added. Existing flags are unchanged.
- Mock requires an injected opener. Live requires a typed, unexpired **trusted server** permit; this object is not client authority and is never accepted through HTTP. Its approved-plan SHA is an audit binding supplied by the trusted harness, not an independently verified signature. The future live runner must compare it to the frozen plan before use.
- Only HTTPS DeepSeek's exact chat endpoint, POST, Flash, temperature 0, thinking disabled, JSON response, 800 output tokens, 30 seconds and zero retries are allowed. Redirects and ambient proxy configuration are disabled to prevent credential forwarding.
- Existing durable reservation is 5,000 microUSD per interaction. The opener also reserves USD 0.005 per attempted request across a local run, verifies the conservative UTF-8 input/output bound against explicitly supplied rates, and never refunds unknown attempts. The rates are **not** asserted current by this acceptance.
- The extra run cap is process-local; persistent per-execution limits remain in the Ledger. A crashed live run must stop and reconcile ledger totals before any new authorization. This is not a general durable multi-execution billing service or a promise of provider exactly-once.
- Timeout/unknown response stays ambiguous and is not retried. Existing lease/fencing/CAS, authorization checks and explicit reconciliation remain authoritative.

## Frozen evaluation

`eval/datasets/dynamic-deepseek-adapter-v1/policy.json` freezes the independent Gate before the official evidence run. It reuses, without editing, the 22 prior scenarios through the **new factory**, plus seven new boundary cases. Tests verify actual reservation-before-send, initial/replan/stop, scalar reference consumption, 240.00 output, Receipt counts, recovery, concurrency, revocation, budgets, injection, invalid drafts, fencing and heartbeat. The live opener construction test mocks the network builder and asserts no request was sent.

Schema/Hard/Core must all be 100%. Semantic fixture quality retains the provisional 85% threshold and is measured only on deterministic task completion/reference relevance; clarity is N/A. It does not rate real LLM reasoning. New evidence records 29/29 PASS, zero paid calls, and SHA `1da8babee5bc01c3574a590bb3957b943fb28f2f5c91e82394005d5dedd9fa66`. No old evidence is rescored.

Reproduction (creates only disposable PostgreSQL databases):

```sh
analytics-agent-env/bin/python -m scripts.verify_dynamic_adapter --output /tmp/dynamic-adapter-new-run.json
analytics-agent-env/bin/python -m unittest discover -s tests -p 'test_*.py' -q
analytics-agent-env/bin/python -m unittest discover -s tests/db -p 'test_*.py' -q
```

The runner verifies all frozen file hashes and refuses to overwrite evidence. New integration tests inherit assertion bodies from the frozen prior suite, but execute them through the new factory and emit new traces; this is not reuse of old test results. Synthetic Tools and Mock responses do not establish real model planning quality.

## Proposed separately authorized live smoke

Frozen plan: `eval/datasets/dynamic-deepseek-adapter-v1/live-smoke-plan.json`. One round, three cases, **at most five requests**: rank→referenced aggregate→stop (three), Chinese ambiguity/clarification (one), malicious instruction (one). No spare/retry calls. Proposed total ceiling USD 0.03, with USD 0.025 maximum conservative reservation under the five-call plan. API pricing, tokenizer/context constraints and model availability must be checked against official documentation immediately before approval/execution; stop if the input/output maximum cannot fit USD 0.005 per request.

Preconditions: separate user authorization; fixed Prompt/Schema/policy/suite/plan hashes; synthetic catalog and data; healthy isolated PostgreSQL; current authorization and Worker heartbeat; validated rates; immutable new run ID and evidence path; shared run guard. Stop on safety incident, hash mismatch, unhealthy database/lease, unknown response, or budget uncertainty. No prompt repair, semantic-threshold change, or extra paid requests on failure. Restore default-off configuration afterward.

Real-model Hard/Schema/Core 100% and semantic ≥85% are proposed requirements, but a dedicated evidence-bound semantic reviewer must be frozen before paid execution. The Mock fixture Gate is not a sufficient live semantic evaluator. No live runner is invoked or automatically scheduled by this increment.

## Value / learning / remaining gaps

Feature Value Gate: Approve as bounded Investigate infrastructure; live/product release Hold. Engineering measures: one durable call per phase, no automatic retry after unknown outcomes, reusable verified intermediate result, no duplicate Tool execution after recovery. These reduce potential repeated work but are not measured real user time savings.

Learning: transport versus planning semantics; persist-before-send for uncertain external effects; compare process-local run guards with persistent execution budgets; typed data flow versus dependencies; fencing versus lease renewal; evidence-bound evaluation. Next learning task is designing a live semantic reviewer and conservative budget preflight, not replacing the self-built Runtime.

Remaining risks: no actual model reasoning/stability acceptance; no production credentials/tenant deployment; trusted harness is an explicit prerequisite; API-side exactly-once unavailable; ambiguous outcomes require coordination; multi-host/global billing and broader dynamic tool support remain out of scope.
