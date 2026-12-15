DO $$
BEGIN
 IF current_database() !~ '^eac_test_dataset_analysis_[0-9a-f]{32}$' THEN
   RAISE EXCEPTION 'isolated fixture only';
 END IF;
END $$;
CREATE TABLE insight_mock_calls(
 call_key text PRIMARY KEY, fingerprint text NOT NULL,
 state text NOT NULL CHECK(state IN ('unknown','rejected','ready')),
 reserved integer NOT NULL CHECK(reserved=3000),
 response jsonb, checksum text,
 CHECK ((state='ready')=(response IS NOT NULL AND checksum IS NOT NULL))
);
