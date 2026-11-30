# PV2-05a.1 — Typed Result Reference Contracts and Offline Resolver

Status: local implementation complete; uncommitted review state; no Runtime, migration, database, public API, paid provider or production flag change.

## Scope

PV2-05a.1 implements only the provider-independent contracts and pure offline resolver required to carry one verified scalar from an existing Dataset Tool Receipt into a later planning stage. It does not activate Plan revisions, persist dynamic counters, execute a Tool, materialize a downstream Tool input or run the Plan → Observe → Replan controller. Those remain later PV2-05a stages.

The resolver is deliberately side-effect free. Repeating the same resolution returns the same frozen response and does not call the Tool Registry/Executor, change the Receipt or mutate the Dataset.

## Contracts

- `typed-result-ref-v1`: a server-created reference to one allowlisted row/section/key selector.
- `result-reference-context-v1`: current trusted Execution, Project, full `DatasetRevisionBinding`, normalized content hash, authorization version and lifecycle state.
- `typed-result-resolution-v1`: a deterministic result containing `value`, `null`, `missing` or `failed`, plus the required action.
- `dataset-result-cell-selector-v1`: bounded to rows 0–199 and the `dimensions` or `measures` collection; no JSONPath or arbitrary expression.

The concrete contract reuses the existing full `DatasetRevisionBinding`—Asset, AssetRevision and DatasetRevision—not only the DatasetRevision UUID. This is a stricter realization of the frozen same-Revision rule and prevents a result/source tuple from mixing otherwise similar assets.

Value-state semantics are explicit:

| State | Meaning | Evidence state |
|---|---|---|
| `value` | Cell exists with the exact declared kind and unit | Receipt and source verified |
| `null` | Cell exists and explicitly contains null | Receipt and source verified; never converted to zero |
| `missing` | Verified output does not contain the approved row/key | Receipt and source verified; no value fabricated |
| `failed` | Producer Receipt is not succeeded | no Receipt/source verification is claimed; action is always block |

Numeric zero remains `value`. No type coercion, unit conversion, implicit list/row transfer or cross-scope reference is permitted.

## Resolution checks

The resolver performs, in order:

1. exact Execution, Project, full Revision binding and normalized SHA match;
2. current authorization and `ready` lifecycle state;
3. exact producer step and Receipt execution match;
4. succeeded Receipt output SHA-256 recomputation and reference-hash match;
5. strict `DatasetToolResult` parsing;
6. Tool Result and every source span match the current Project/full Revision binding;
7. source-manifest SHA-256 match;
8. allowlisted scalar selection;
9. exact scalar kind, format and unit validation;
10. deterministic nullable/failure-semantics action.

Errors are content-free codes. The resolver neither logs nor returns original rows, internal storage paths, credentials or exception text.

## Frozen Evaluation Gate v1

Assets are under `eval/datasets/result-reference-v1/`.

- Suite: 12 cases covering value/null/missing/failed, type, unit, Receipt/source integrity, scope, authorization/lifecycle, repeated resolution and strict-schema authority rejection.
- Schema/Hard Invariants: 100% per applicable case.
- Core Task Completion: 100%.
- Semantic Quality: normalized suite total at least 85% across completeness, relevance and clarity.
- Provider calls: forbidden.
- Tool execution and database access: forbidden for this stage.

Frozen SHA-256 values:

- suite: `28edbc4b97aae777fc6431234c3a2b56ba27fb04e6f0e48afbb21b44ae37d85a`
- policy: `04f3bc3c2e599d3b92e097d501c47c259a2d755be9ad03ee81641bb97ddd79c4`
- contract: `3046bc882ad5810aa3184d8fa13dadfd2ab6750d53cc3d3930adde6c2a95ef8c`
- evaluator: `0f84c49471bb40be0b959277d2bb8fd037afb9adeecf6c575b21484dce88d053`

The Gate implementation proves that one Hard/Core failure cannot be averaged away by quality and that 84.99% cannot be rounded to the 85% threshold.

## Local verification

- Focused Typed Result Reference/Gate tests: **13/13 PASS**.
- Full offline compatibility suite: **550/550 PASS**.
- The first restricted run produced two existing Dataset parsing `worker_failure` results because the parser's guarded child process and `/bin/ps` memory check could not run normally in that environment. Running the unchanged tests in the approved local process environment passed all 26 Dataset parser tests and then all 550 offline tests. No assertion, timeout or production code was changed.
- No database suite was required or run: this implementation is intentionally pure offline and introduces no migration/store change.
- No paid API, external network, customer data or Figma call was used.

## Feature Value Gate

Decision: **Approve as necessary Agent infrastructure; user-time evidence remains pending.**

The resolver removes the unsafe/manual pattern of copying a value from Tool JSON and losing its type, unit, source or Revision identity. It supports Investigate directly and provides traceability for later Simulate and Decide & Review. It does not itself deliver a user workflow, so real time-saving claims remain Hold until the dynamic controller is exercised on representative tasks.

Engineering measures achieved locally:

- zero accepted cross-Execution/Project/Revision references;
- zero accepted Receipt/source mutations;
- zero implicit null/missing/zero conversion;
- zero Tool executions during resolution;
- identical result for repeated resolution.

## AI Agent Learning Gate

Learning outcome: understand why data flow needs a typed, provenance-bound contract in addition to control-flow dependencies.

Questions for review:

1. Why is `depends_on` insufficient for passing an aggregate value to another Tool?
2. Why does the concrete reference bind Asset and AssetRevision as well as DatasetRevision?
3. How do `null`, `missing`, numeric zero and a failed Receipt differ operationally?
4. Why must the Receipt output hash and source-manifest hash both be checked?
5. Why does the resolver reject type/unit mismatch instead of coercing the value?
6. Which fields must be supplied by trusted server state rather than a Planner?
7. Why is repeated resolution safe while repeated Tool execution may not be?
8. What additional atomic state is required before a resolved scalar can be used by a dynamic Plan revision?

## Remaining risks and next boundary

- A selector currently addresses one bounded scalar cell; it does not express grouped-row identity beyond the row index fixed by the Receipt output.
- Source provenance is bound to the Tool Result source manifest, not a smaller per-cell source subset.
- Pure resolution proves no durable Plan activation, cumulative budget persistence, stale-Worker fencing or crash recovery.
- It has not materialized a reference into any existing Tool input contract.
- It has no live Planner evidence and makes no claim about DeepSeek producing correct references.

Recommended next stage: a separate PV2-05a.2 Fake/Mock dynamic controller that materializes resolved scalar values into a narrowly versioned downstream input, while implementing CAS/Fencing Plan activation and cumulative Checkpoint budgets. It must remain default-off and use disposable PostgreSQL before any provider preflight.
