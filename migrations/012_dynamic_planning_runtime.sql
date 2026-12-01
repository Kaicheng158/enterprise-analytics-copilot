ALTER TABLE agent_runtime.executions
    ADD COLUMN lease_fencing_token bigint NOT NULL DEFAULT 0 CHECK (lease_fencing_token >= 0);

CREATE TABLE agent_runtime.dynamic_plan_revisions (
    execution_id uuid NOT NULL REFERENCES agent_runtime.executions(execution_id) ON DELETE CASCADE,
    revision_number integer NOT NULL CHECK (revision_number BETWEEN 1 AND 3),
    revision_sha256 text NOT NULL CHECK (revision_sha256 ~ '^[0-9a-f]{64}$'),
    parent_revision_sha256 text CHECK (parent_revision_sha256 IS NULL OR parent_revision_sha256 ~ '^[0-9a-f]{64}$'),
    revision_json jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (execution_id, revision_number),
    UNIQUE (execution_id, revision_sha256),
    CHECK ((revision_number = 1) = (parent_revision_sha256 IS NULL))
);

CREATE TABLE agent_runtime.dynamic_observations (
    execution_id uuid NOT NULL,
    revision_number integer NOT NULL,
    observation_sha256 text NOT NULL CHECK (observation_sha256 ~ '^[0-9a-f]{64}$'),
    observation_json jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    PRIMARY KEY (execution_id, revision_number),
    FOREIGN KEY (execution_id, revision_number)
        REFERENCES agent_runtime.dynamic_plan_revisions(execution_id, revision_number)
        ON DELETE CASCADE
);

CREATE INDEX dynamic_plan_revision_parent
    ON agent_runtime.dynamic_plan_revisions(execution_id, parent_revision_sha256);

REVOKE ALL ON agent_runtime.dynamic_plan_revisions FROM PUBLIC;
REVOKE ALL ON agent_runtime.dynamic_observations FROM PUBLIC;
