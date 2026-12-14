-- Opt-in only on a fresh, disposable fixture. Original migrations stay unchanged.
DO $$
BEGIN
    IF current_database() !~ '^eac_test_dataset_analysis_[0-9a-f]{32}$'
       OR EXISTS (SELECT 1 FROM agent_runtime.executions) THEN
        RAISE EXCEPTION 'extended fixture requires empty disposable database';
    END IF;
    ALTER TABLE agent_runtime.dynamic_planner_calls
        DROP CONSTRAINT dynamic_planner_calls_interaction_number_check,
        ADD CONSTRAINT extended_interaction_bound CHECK (
            interaction_number BETWEEN 1 AND 3 OR
            (interaction_number = 4 AND revision_number = 3 AND reserved_output_tokens <= 800)
        ),
        ADD CONSTRAINT extended_one_call_per_revision UNIQUE(execution_id, revision_number);
END $$;
