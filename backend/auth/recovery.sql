-- Additive extension. No changes to existing identities, passwords or migration manifests.
CREATE TABLE product_auth.saved_codes_v1 (
    user_id uuid PRIMARY KEY REFERENCES product_auth.users(user_id) ON DELETE CASCADE,
    digest text NOT NULL UNIQUE CHECK (digest ~ '^[0-9a-f]{64}$'),
    issued_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL CHECK (expires_at > issued_at)
);
REVOKE ALL ON product_auth.saved_codes_v1 FROM PUBLIC;
