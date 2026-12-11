-- Revision zero is a non-executable shell, never a Tool Plan.
-- Existing revisions 1..3 and their historical rows remain unchanged.
ALTER TABLE agent_runtime.dynamic_plan_revisions
    DROP CONSTRAINT dynamic_plan_revisions_revision_number_check,
    DROP CONSTRAINT dynamic_plan_revisions_check,
    ADD CHECK (revision_number BETWEEN 0 AND 3),
    ADD CHECK ((revision_number IN (0,1)) = (parent_revision_sha256 IS NULL)),
    ADD CHECK (revision_number <> 0 OR
        (revision_json->>'shell_version') IS NOT DISTINCT FROM 'dynamic-execution-shell-v1');
ALTER TABLE agent_runtime.dynamic_planner_calls
    DROP CONSTRAINT dynamic_planner_calls_revision_number_check,
    ADD CHECK (revision_number BETWEEN 0 AND 3);
