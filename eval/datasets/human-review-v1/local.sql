-- Explicit isolated fixture only. Provision grants and attestations out of band.
CREATE TABLE agent_runtime.review_grants (
    execution_id uuid REFERENCES agent_runtime.executions ON DELETE CASCADE,
    actor text NOT NULL,
    active boolean NOT NULL DEFAULT false,
    PRIMARY KEY (execution_id, actor)
);
CREATE TABLE agent_runtime.review_evidence (
    call_id uuid REFERENCES agent_runtime.dynamic_planner_calls ON DELETE CASCADE,
    request_sha256 text NOT NULL CHECK (request_sha256 ~ '^[a-f0-9]{64}$'),
    outcome text NOT NULL CHECK (outcome IN ('confirmed_failed','confirmed_completed_unusable','defer')),
    evidence_sha256 text NOT NULL CHECK (evidence_sha256 ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY (call_id, evidence_sha256)
);
CREATE TABLE agent_runtime.review_audit (
    ticket_sha256 text NOT NULL CHECK (ticket_sha256 ~ '^[a-f0-9]{64}$'),
    call_id uuid NOT NULL,
    evidence_sha256 text NOT NULL,
    actor text NOT NULL,
    outcome text NOT NULL,
    checkpoint_version bigint NOT NULL,
    fencing_token bigint NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (call_id, evidence_sha256)
        REFERENCES agent_runtime.review_evidence ON DELETE CASCADE,
    PRIMARY KEY (ticket_sha256, evidence_sha256)
);
REVOKE ALL ON agent_runtime.review_grants, agent_runtime.review_evidence,
    agent_runtime.review_audit FROM PUBLIC;
