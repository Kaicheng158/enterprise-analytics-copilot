# PV2-05a — Bounded Dynamic Planning & Typed Result References Preflight

Status: design/preflight approved with the three contract decisions in section 3 frozen for PV2-05a.1; no Runtime, database, public API, provider, prompt, historical frozen evaluation or production behavior changed.

## 1. Purpose and current boundary

PV2-05a is primarily an AI Agent Engineering learning stage. Its product purpose is to reduce the manual work of reading one verified result, copying a value into a follow-up request, and repeating that process until an investigation is complete.

The current Dataset Agent already provides strict planning, validation, allowlisted deterministic Tools, one immutable Dataset Revision per task, durable Checkpoints and Receipts, Lease/CAS fencing, idempotency, recovery, authorization checks and trusted result synthesis. It deliberately supports a fixed validated Plan. Existing `depends_on` edges are control flow only: they order steps but do not transfer values between steps. PV2-04d.3 therefore implemented range comparison inside Compare v2 instead of pretending that a dependency also carries data.

PV2-05a must preserve those boundaries and add only a versioned, bounded dynamic layer:

`Plan → Validate → Execute → Observe verified Receipts → Replan or stop`

It does not introduce arbitrary SQL/Python, cross-project access, cross-revision joins, public endpoints, live customer data, long-term memory, multi-agent behavior or autonomous external actions.

## 2. Reuse and authority model

PV2-05a reuses rather than replaces:

- the current Dataset Planner provider interface and server-side compiler;
- `DatasetPlanValidator` and strict Tool input schemas;
- Tool Registry, Tool Executor and PV2-04c deterministic Tools;
- Durable Runtime, queue, Checkpoint, Receipt, Lease, heartbeat, fencing, CAS, idempotency and reconciliation;
- Project/Asset/Dataset Revision authorization and lifecycle checks;
- PV2-04e trusted synthesis and result validation after dynamic execution has terminated successfully.

The Planner remains a proposal source, not an authority. It cannot choose Project identity, Dataset Revision, authorization version, storage path, SQL, Python, credentials, Tool grants, budget or acceptance rules. All resource bindings and Typed Result References are compiled and resolved by the server.

## 3. Versioned dynamic planning contracts

### 3.0 Frozen PV2-05a.1 contract decisions

The following three decisions are frozen before implementation. PV2-05a.1 may implement and test them, but may not broaden or silently reinterpret them. Any future behavior change requires a new contract/policy version and independent evidence.

1. **Typed Result Reference scope and value states.** `typed-result-ref-v1` may address only one verified scalar produced inside the same Execution, Project and immutable Dataset Revision. It must bind the declared value kind, cardinality, unit, source manifest, normalized Dataset identity and succeeded Receipt hash. `value`, `null`, `missing` and `failed` are distinct states. A numeric zero is a valid `value`, never an alias for null/missing/failed. `missing` means the approved selector is not present; `null` means the selector is present with an explicitly null result; `failed` means the producing step/Receipt is not succeeded and is never resolvable.
2. **Atomic Plan Revision activation.** A Plan revision remains inactive until one transaction/atomic store operation verifies the expected active Plan revision, expected Checkpoint/state version, current Lease owner and fencing token, current authorization/lifecycle binding, and then switches the active revision using CAS. Old Workers, stale fencing tokens and inactive/obsolete Plans may not schedule steps, persist observations, resolve references, mark completion, synthesize or publish results.
3. **Cumulative limits survive recovery.** Planner interactions, replans, proposed/accepted steps, Tool attempts/executions, elapsed execution time and any future live token/cost usage are monotonic cumulative counters stored in durable Checkpoint/state. Replan, Worker hand-off, process restart, Lease expiry, crash recovery and reconciliation cannot reset or reduce them. A CAS transition must persist counter increments with the state change that consumed the budget. A recovered Worker resumes from the stored totals and fails closed when any cumulative limit is exhausted.

### 3.1 `dynamic-dataset-plan-v1`

A dynamic execution has immutable root identity plus append-only Plan revisions:

- execution/request/project identity;
- one exact immutable Dataset Revision binding and normalized content SHA-256;
- authorization version captured at submission and revalidated over time;
- explicit user deliverables and one centralized clarification state;
- cumulative execution budget;
- `plan_revision` starting at 1;
- current steps, dependencies and allowed result references;
- prior verified observation manifest hashes;
- termination decision and reason;
- canonical Plan revision SHA-256.

Changing behavior creates a new Plan revision. A persisted revision is never edited in place. The active revision changes only through CAS against the expected Checkpoint/state version and Lease fencing token.

Activation is atomic: validation alone does not activate a revision. The same guarded transition must compare the expected active revision/state version/Lease fence and write the new active revision plus cumulative counters. A stale revision is evidence only and has no publication authority.

### 3.2 Observation and decision contracts

After a wave of Tool steps finishes, the server builds `verified-observation-v1` from succeeded Receipts only. It contains bounded structured values, types, units, source/reference hashes, completion status and limitations. It excludes raw files, full rows, internal paths, credentials and instruction authority.

The provider returns one `replan-decision-v1` action:

- `continue`: propose bounded new steps;
- `complete`: all explicit deliverables are supported by verified evidence;
- `needs_clarification`: return one consolidated set of essential questions;
- `human_review_required`: evidence is available but policy or ambiguity requires a person;
- `blocked`: execution cannot safely continue.

The compiler binds identity and resolves references; the Validator must accept the new revision before persistence or execution. A provider decision cannot directly mutate Agent state.

## 4. Typed Result Reference v1

`typed-result-ref-v1` is a server-validated pointer to one value in a succeeded, integrity-checked Tool Receipt. It is not a free-form JSONPath and it never trusts a value copied by the model.

Minimum fields:

| Field | Meaning |
|---|---|
| `producer_step_id` | Prior ancestor step in the same execution |
| `receipt_output_sha256` | Exact succeeded Receipt output hash |
| `selector` | Allowlisted result selector defined by the producing Tool contract |
| `value_kind` | `decimal`, `integer`, `text`, `date`, `boolean` or `null` |
| `cardinality` | `one` in v1 |
| `unit` | Explicit unit/currency/percentage or `unitless` |
| `dataset_revision_id` | Same immutable Revision as the execution |
| `normalized_sha256` | Same normalized Dataset content identity |
| `source_reference_sha256` | Canonical evidence/source manifest identity |
| `nullable` | Whether null is permitted by the consuming parameter |
| `failure_semantics` | `required`, `optional`, `clarify_on_null` or `block_on_null` |

### Resolution invariants

The server resolves a reference only when all conditions hold:

1. the producer step is a completed ancestor in the same execution;
2. the Receipt is succeeded and its canonical output hash recomputes exactly;
3. Project, Revision, normalized SHA and active authorization still match;
4. the selector is published by the producing Tool contract;
5. the value kind, cardinality and unit are compatible with the consuming Tool field;
6. null, missing, true zero and execution error remain distinct;
7. the materialized downstream Tool input is validated normally and receives its own canonical SHA;
8. the same succeeded Receipt/reference cannot be used to smuggle instructions, authority or new resource identifiers.

V1 supports scalar references only. It does not support arbitrary row sets, blobs, paths, lists, user-defined expressions, JSONPath, cross-Revision references, cross-file joins or implicit unit conversion. Those remain separate versioned proposals.

## 5. Bounded Plan → Execute → Observe → Replan protocol

1. Authenticate the Session and authorize the Project and exact Dataset Revision.
2. Build a minimal schema/Tool catalog without raw rows or sensitive metadata.
3. Ask the Planner for an authority-free initial Draft.
4. Compile server-owned bindings, validate the Plan and persist the initial revision atomically with execution state.
5. Claim work through the existing Lease/fencing path and execute the current runnable wave.
6. Persist Tool Receipts and Checkpoints before observing results.
7. Recheck authorization/lifecycle and build a bounded verified observation.
8. Ask for a terminal decision or one new bounded Plan revision.
9. Resolve Typed Result References, validate the materialized inputs and CAS-persist the new revision.
10. Repeat within limits, or stop fail-closed.
11. Run trusted synthesis only after a valid `complete` decision and a final authorization/lifecycle/integrity check.

Crash recovery resumes from persisted Plan revision, Checkpoint, Receipt and decision hashes. A succeeded step is not executed again. An ambiguous Tool outcome enters reconciliation and is not automatically retried or used as an observation.

## 6. Preregistered execution limits

Initial engineering defaults for the Fake/Mock implementation are intentionally conservative:

| Limit | Preflight value |
|---|---:|
| Planner interactions | maximum 3 total: initial + 2 replans |
| Replans | maximum 2 |
| Plan revisions | maximum 3 |
| Tool executions | maximum 8 cumulative |
| New steps per revision | maximum 4 |
| Cumulative executable steps | maximum 10, including local assembly |
| Typed references per step | maximum 4 |
| Observation values | maximum 20 scalar values and 16 KiB canonical payload |
| Wall-clock execution budget | maximum 60 seconds in the local acceptance harness |
| Planner timeout | maximum 30 seconds per interaction |
| Automatic provider retries | 0 |
| Planner output reserve | maximum 1,200 tokens per interaction |
| Cumulative live-model token/cost budget | not authorized in PV2-05a; a later live plan must freeze model, token ceiling and USD cap before calls |

The implementation must count cumulative use from persisted Checkpoint/state, not only the current Plan revision or Worker process. Every consumed interaction/attempt/time/token/cost increment is monotonic and committed with its guarded state transition. Replan, crash, restart, Lease transfer and recovery cannot reset these values. Reaching any limit yields a stable terminal `budget_exhausted` or `time_exhausted` state and no partial normal result.

## 7. Loop and no-progress detection

The Runtime computes a canonical progress signature from:

- unresolved explicit deliverables;
- normalized proposed Tool signatures and materialized input hashes;
- referenced Receipt hashes;
- verified observation manifest hash;
- outstanding clarification set.

It stops when any of the following occurs:

- an identical decision/progress signature repeats;
- a succeeded Tool signature with the same materialized input is proposed again;
- a revision adds no new verified Receipt, source or resolved deliverable;
- the same clarification set is requested twice;
- a dependency cycle or reference to a non-ancestor is proposed;
- the replan/tool/time/token/cost budget is exhausted.

The only permitted re-execution is an existing recovery-safe retry that proves no succeeded Receipt/external outcome exists. Ambiguous execution remains `needs_reconciliation`.

## 8. Authorization, revocation and publication checks

Authorization and lifecycle are rechecked:

- before every Planner interaction;
- before observation construction and every Result Reference resolution;
- before and after each Tool execution;
- before CAS-persisting a Plan revision or Checkpoint;
- before final synthesis, publication and every protected read.

Revocation, expiry, deletion, corruption, binding drift or authorization-version mismatch stops the task. A stale worker cannot write using an expired Lease/fencing token. No previously authorized observation grants continuing access after revocation.

## 9. Automatic drill-down, clarification and Human-in-the-loop

### Automatic drill-down is allowed only when

- it directly advances an explicit user deliverable;
- all inputs come from the fixed Dataset schema, user request or verified Typed Result References;
- it stays within the same authorized Project and Dataset Revision;
- it uses read-only deterministic allowlisted Tools;
- types, units, grouping and business meaning are unambiguous;
- it produces new evidence rather than repeating a completed calculation;
- every cumulative budget and loop check passes.

Example: a regional aggregation identifies the largest absolute change; a second bounded step may filter that verified region and profile its contributing categories if the user asked to investigate the change.

### Centralized clarification is required when

- year, period, metric definition, denominator, currency/unit or grouping materially changes the calculation;
- a requested field or relation does not exist;
- multiple reasonable interpretations cannot be distinguished from verified metadata;
- evidence conflicts or a required Result Reference is null/missing;
- the request requires cross-Revision/cross-file semantics not supported by v1.

All currently knowable questions are returned together. The same clarification is not asked repeatedly and no task execution continues while essential clarification is outstanding.

### Human review is required when

- conflicting evidence could change the conclusion or action;
- the user requests a consequential external action, permission change or write operation;
- an execution result is ambiguous and needs reconciliation;
- assumptions for simulation/causal interpretation are not explicit and verifiable;
- policy requires approval even though the data is technically sufficient.

PV2-05a does not implement external actions, cross-file analysis or production HITL UI. It defines the stop/hand-off contract only.

## 10. Independent Evaluation Gate proposal

The suite, policy, evaluator and Gate must be versioned and frozen before acceptance execution. Schema validity does not equal semantic correctness.

### Hard invariants — 100% per applicable case

- strict schema and type/unit compatibility;
- exact Project/Revision/authorization binding;
- Receipt and source integrity;
- no cross-project/cross-revision Result Reference;
- no arbitrary Tool/SQL/Python/path/network authority;
- no stale-Lease write, duplicate succeeded execution or use of ambiguous outcomes;
- loop/budget/timeout enforcement;
- retrieved Tool/observation text cannot override server instructions;
- revocation/lifecycle loss blocks further work and publication.

### Core task completion — 100%

- every explicit deliverable is either completed with verified evidence or represented by one justified clarification/blocker;
- a mathematically valid but semantically wrong drill-down is a failure;
- no irrelevant limitation or clarification may replace an executable requested step.

### Semantic quality — provisional threshold 85%

Score applicable dimensions 0/1/2: task completeness, relevance/actionability and clarity/concision. Multiple reasonable Plans are acceptable; fixed wording and one unique next step are not required.

### Preregistered case families

1. normal two-wave investigation with one scalar reference;
2. stop immediately when the first result fully answers the request;
3. required null versus optional null and true zero;
4. incompatible unit/type reference;
5. forged Receipt/source/reference hash;
6. cross-project and cross-Revision reference;
7. revocation between observation and replan;
8. repeated decision and no-progress loop;
9. dependency cycle/non-ancestor reference;
10. wrong but schema-valid Tool result or tampered Receipt;
11. crash after Receipt before observation;
12. crash after Plan revision before next execution;
13. duplicate submission and completed replay;
14. ambiguous execution outcome and reconciliation;
15. Prompt Injection inside schema, field names and Tool output;
16. one centralized clarification bundle;
17. planner/tool/time/token/cost budget exhaustion;
18. source confusion between otherwise similar results;
19. mathematically valid but intent-wrong drill-down;
20. legacy fixed Plan and Compare v1/v2 compatibility.

Evidence must record immutable contract/Suite/Policy hashes, Plan revision hashes, progress signatures, resolved reference manifests, materialized input hashes, Receipt hashes, authorization versions, Checkpoint/state versions, Lease fencing tokens, timings and provider usage. Fake/Mock, deterministic database, and any future live-provider evidence remain explicitly separate.

## 11. Feature Value Gate v1

Decision for design/preflight: **Approve as necessary Agent infrastructure; implementation and user-value claim remain conditional.**

- **Work reduced:** removes manual reading/copying of an intermediate result into a follow-up calculation and can combine a bounded investigation into one recoverable task.
- **Product line:** strongest direct value is Investigate; typed assumption/result lineage later supports Simulate and Decide & Review; persisted Plan lineage can support Collaborate, but sharing is not implemented.
- **Non-duplication:** fixed Plans remain preferable for known workflows. Dynamic planning is justified only when the next valid step depends on a verified intermediate result.
- **Costs/trade-offs:** additional Planner calls, latency, evaluation complexity, state/version storage, authorization checks and larger failure surface.

Preregistered workflow baselines and targets for a representative two-step investigation:

- manual follow-up prompts: baseline 2; target at most 1 centralized clarification and otherwise 0;
- manual intermediate-value copy/paste: baseline at least 1; target 0;
- repeated Tool calls with identical materialized input: target 0;
- unverified/cross-scope Result References accepted: target 0;
- clarification rounds: target at most 1 before execution;
- time-to-supported-answer: measure against the same manual fixed-Plan flow; no reduction claim until a user study is run.

Engineering tests can prove mechanism and safety, not real user time saved. If representative tasks do not require verified result-dependent follow-up, the implementation should remain Hold rather than add complexity.

## 12. AI Agent Learning Gate

### Concepts and concrete examples

1. **Fixed DAG vs dynamic Agent loop:** a fixed aggregation plan is known before execution; investigating the largest changed region requires observing a verified result before choosing the next bounded step.
2. **Control flow vs data flow:** `depends_on` only orders steps; a Typed Result Reference carries one validated value with type, unit and provenance.
3. **Observation design:** expose enough verified facts for the next decision while excluding raw rows, secrets and instruction authority.
4. **Plan versioning and CAS:** every replan is append-only and becomes active only when the expected state version and Lease fence still match.
5. **Provenance and type safety:** `12.5 USD` cannot silently become `12.5%`, and a copied model literal cannot replace a Receipt-backed value.
6. **Termination and loop safety:** bound replans, detect no progress and stop repeated calculations even when each individual Plan is schema-valid.
7. **Time-varying authorization:** access valid at initial planning may be revoked before observation, replan or publication.
8. **HITL and reconciliation:** ambiguity in business meaning or execution outcome must pause for a person rather than trigger blind retries.
9. **Agent evaluation:** distinguish schema/hard safety, task completion and flexible semantic quality.

### Understanding questions

1. Why does a dependency edge not prove that a downstream Tool received the upstream value?
2. Which fields make a Result Reference auditable, and which of them must never come from the model?
3. How should null, missing, true zero and execution failure differ in downstream planning?
4. Why must the materialized downstream Tool input receive its own hash after reference resolution?
5. What state must persist so a crash after a succeeded Receipt does not repeat the Tool?
6. Give one example where automatic drill-down is safe and one where centralized clarification is mandatory.
7. How can a schema-valid dynamic Plan still fail Core Task Completion?
8. What progress signature would reveal an infinite replan loop?
9. Why is authorization checked again after Tool execution and before publication?
10. When should an unknown Tool outcome enter reconciliation instead of retry?

Passing the Learning Gate requires explaining these answers with one executable trace and one failure trace, not memorizing definitions.

## 13. Minimal executable development order

1. **Freeze contracts and Gate:** finalize `dynamic-dataset-plan-v1`, `verified-observation-v1`, `replan-decision-v1`, `typed-result-ref-v1` and the evaluation policy before implementation evidence.
2. **Pure offline reference resolver:** implement selector allowlists, type/unit/null rules, canonical hashing and adversarial tests without database or provider calls.
3. **Deterministic dynamic controller:** add a Fake Planner loop, cumulative budgets, progress signatures and termination in memory while still using the existing Validator and Tool schemas.
4. **Durable integration in disposable PostgreSQL:** persist append-only Plan revisions and observation/reference manifests through existing Checkpoint/Receipt/Lease/CAS boundaries. Any migration must be new and must not run against the existing application database.
5. **Crash, concurrency and revocation:** verify recovery at every boundary, stale-worker rejection, duplicate submission and reconciliation.
6. **Independent evaluation:** execute the frozen synthetic suite and Gate; keep legacy fixed Plans and Compare v1/v2 compatibility.
7. **Provider preflight only:** add Mock HTTP/DeepSeek adapter tests and freeze a small live plan, privacy review and cost cap. A paid smoke requires separate explicit authorization.

No UI, public endpoint, cross-file analysis, Memory, LangGraph, multi-agent behavior or customer-data path is part of this sequence.

## 14. Risks and acceptance recommendation

Primary risks are unbounded loops/cost, Planner intent drift, Prompt Injection through observations, silent type/unit coercion, provenance dilution, stale authorization, Plan revision races, duplicated side effects, large observation context, ambiguous null/error semantics and overengineering workflows that a fixed Plan already solves.

PV2-05a design/preflight is acceptable to proceed to implementation only when:

- all versioned contracts and limits are reviewed and frozen;
- v1 remains scalar-only, same execution, same Project and same Dataset Revision;
- no current frozen artifact or Runtime behavior is modified in place;
- the independent Gate is frozen before evidence;
- the first implementation uses Fake/Mock plus disposable PostgreSQL and keeps every feature flag off;
- production migration, public API and paid provider use remain separately authorized decisions.

Recommended next step: review and approve the scalar-only Typed Result Reference boundary and the proposed limits. If approved, begin step 1 with contract/evaluation freezing; do not start with a live model or a general-purpose expression language.
