CREATE TABLE agent_runtime.dynamic_planner_calls (
    call_id uuid PRIMARY KEY,
    execution_id uuid NOT NULL REFERENCES agent_runtime.executions(execution_id) ON DELETE CASCADE,
    revision_number integer NOT NULL CHECK (revision_number BETWEEN 1 AND 3),
    interaction_number integer NOT NULL CHECK (interaction_number BETWEEN 1 AND 3),
    request_sha256 text NOT NULL CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
    prompt_sha256 text NOT NULL CHECK (prompt_sha256 ~ '^[0-9a-f]{64}$'),
    model_config_sha256 text NOT NULL CHECK (model_config_sha256 ~ '^[0-9a-f]{64}$'),
    state text NOT NULL CHECK (state IN ('reserved','completed','failed','ambiguous','reconciled_failed','reconciled_unusable')),
    reserved_input_tokens integer NOT NULL CHECK (reserved_input_tokens >= 0),
    reserved_output_tokens integer NOT NULL CHECK (reserved_output_tokens >= 0),
    reserved_cost_microusd bigint NOT NULL CHECK (reserved_cost_microusd >= 0),
    response_sha256 text CHECK (response_sha256 IS NULL OR response_sha256 ~ '^[0-9a-f]{64}$'),
    draft_json jsonb,
    draft_sha256 text CHECK (draft_sha256 IS NULL OR draft_sha256 ~ '^[0-9a-f]{64}$'),
    finish_reason text CHECK (finish_reason IS NULL OR length(finish_reason) BETWEEN 1 AND 40),
    input_tokens integer CHECK (input_tokens IS NULL OR input_tokens >= 0),
    output_tokens integer CHECK (output_tokens IS NULL OR output_tokens >= 0),
    actual_cost_microusd bigint CHECK (actual_cost_microusd IS NULL OR actual_cost_microusd >= 0),
    safe_error_code text CHECK (safe_error_code IS NULL OR safe_error_code ~ '^[a-z][a-z0-9_]{0,79}$'),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    UNIQUE (execution_id, revision_number, interaction_number),
    FOREIGN KEY (execution_id, revision_number)
        REFERENCES agent_runtime.dynamic_plan_revisions(execution_id, revision_number)
        ON DELETE CASCADE,
    CHECK (updated_at >= created_at),
    CHECK (
        (state = 'completed' AND response_sha256 IS NOT NULL AND draft_json IS NOT NULL
          AND draft_sha256 IS NOT NULL AND finish_reason IS NOT NULL
          AND input_tokens IS NOT NULL AND output_tokens IS NOT NULL
          AND actual_cost_microusd IS NOT NULL AND safe_error_code IS NULL)
        OR
        (state <> 'completed' AND response_sha256 IS NULL AND draft_json IS NULL
          AND draft_sha256 IS NULL AND finish_reason IS NULL
          AND input_tokens IS NULL AND output_tokens IS NULL
          AND actual_cost_microusd IS NULL)
    )
);

CREATE TABLE agent_runtime.dynamic_planner_call_reconciliations (
    reconciliation_id uuid PRIMARY KEY,
    call_id uuid NOT NULL UNIQUE REFERENCES agent_runtime.dynamic_planner_calls(call_id) ON DELETE CASCADE,
    decision text NOT NULL CHECK (decision IN ('confirmed_failed','confirmed_completed_unusable')),
    evidence_sha256 text NOT NULL CHECK (evidence_sha256 ~ '^[0-9a-f]{64}$'),
    actor_id text NOT NULL CHECK (actor_id ~ '^[a-z][a-z0-9_-]{0,127}$'),
    created_at timestamptz NOT NULL
);

CREATE INDEX dynamic_planner_calls_execution_state
    ON agent_runtime.dynamic_planner_calls(execution_id, state, interaction_number);

REVOKE ALL ON agent_runtime.dynamic_planner_calls FROM PUBLIC;
REVOKE ALL ON agent_runtime.dynamic_planner_call_reconciliations FROM PUBLIC;
