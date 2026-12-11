-- Webqueue owner migration. Apply before enabling checkout.
BEGIN;
SET LOCAL search_path TO queue, public;

CREATE TABLE IF NOT EXISTS checkout_quotes (
    request_id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    owner_key TEXT NOT NULL,
    source_event TEXT NOT NULL,
    state TEXT NOT NULL,
    expires_at BIGINT NOT NULL,
    updated_at BIGINT NOT NULL,
    data TEXT NOT NULL,
    UNIQUE(owner_key, source_event)
);
CREATE UNIQUE INDEX IF NOT EXISTS checkout_one_active_owner ON checkout_quotes(owner_key)
WHERE state IN ('quoted', 'processing', 'charged', 'enqueue_pending', 'position_pending', 'refund_pending', 'review_required');
CREATE INDEX IF NOT EXISTS checkout_owner_history ON checkout_quotes(owner_key, updated_at);
ALTER TABLE queue_history ADD COLUMN IF NOT EXISTS checkout_request_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS checkout_history_request ON queue_history(checkout_request_id);

COMMIT;
