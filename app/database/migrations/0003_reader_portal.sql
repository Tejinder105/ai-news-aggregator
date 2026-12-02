ALTER TABLE subscription_tokens
    ADD COLUMN signup_preferences jsonb,
    DROP CONSTRAINT ck_subscription_tokens_purpose,
    ADD CONSTRAINT ck_subscription_tokens_purpose
        CHECK (purpose IN ('confirm', 'manage', 'unsubscribe', 'session')),
    ADD CONSTRAINT ck_subscription_tokens_signup_preferences
        CHECK (signup_preferences IS NULL OR purpose = 'confirm');

CREATE INDEX ix_subscription_tokens_subscriber ON subscription_tokens (subscriber_id);

CREATE TABLE subscription_request_limits (
    scope varchar(72) PRIMARY KEY,
    window_started_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    request_count integer NOT NULL CHECK (request_count > 0)
);

CREATE INDEX ix_subscription_request_limits_window ON subscription_request_limits (window_started_at);
