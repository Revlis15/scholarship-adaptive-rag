-- ScholarLens v1.2 SEC-02-R2 corrective: a provider call needs a separate, database-confirmed
-- dispatch step. Lifecycle of a reservation:
--   RESERVED    budget + global slot held; no provider call may start from this state
--   DISPATCHED  confirmed right before the provider call, with a lease that covers the provider
--               deadline plus a margin, measured from the moment of confirmation
--   SETTLED     finished (charged usage, a conservative amount, or 0 if never dispatched)
--   EXPIRED     lease ran out: DISPATCHED is charged in full, RESERVED (never dispatched) 0
-- Only RESERVED -> DISPATCHED is new; the other transitions keep their single-statement form.

ALTER TABLE chat_reservations DROP CONSTRAINT chat_reservations_status_check;
ALTER TABLE chat_reservations
  ADD CONSTRAINT chat_reservations_status_check CHECK (status IN ('RESERVED', 'DISPATCHED', 'SETTLED', 'EXPIRED'));
ALTER TABLE chat_reservations ADD COLUMN dispatched_at timestamptz;

-- Reservations open while this migration runs were made by code that called the provider without
-- a dispatch step. Treat them as dispatched, so they are charged in full if they expire.
UPDATE chat_reservations SET status = 'DISPATCHED', dispatched_at = created_at WHERE status = 'RESERVED';

DROP INDEX chat_reservations_open;
CREATE INDEX chat_reservations_open ON chat_reservations (expires_at) WHERE status IN ('RESERVED', 'DISPATCHED');
