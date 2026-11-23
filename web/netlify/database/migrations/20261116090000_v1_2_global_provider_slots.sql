-- ScholarLens v1.2 SEC-02-R1 corrective: the global in-flight cap must not depend on the UTC day.
-- Before, the cap was checked against chat_budget_days.inflight of the reservation's own day, so
-- reservations made just before and just after 00:00 UTC each had a fresh cap.
--
-- Now a provider call must hold one of a fixed set of slot rows, independent of any day. A
-- reservation claims a free slot numbered 1..CHAT_GLOBAL_INFLIGHT in the same SQL statement that
-- reserves its day's tokens; settlement and expiry free exactly the slot that reservation holds.
-- The number of held slots can therefore never exceed the cap, across days and app instances.
-- chat_budget_days.inflight stays as a per-day ledger column only; it no longer gates anything.

CREATE TABLE chat_global_slots (
  slot            smallint PRIMARY KEY CHECK (slot BETWEEN 1 AND 64),
  reservation_id  uuid UNIQUE,                 -- the open reservation holding this slot, or null
  claimed_at      timestamptz
);
INSERT INTO chat_global_slots (slot) SELECT generate_series(1, 64);

ALTER TABLE chat_reservations ADD COLUMN slot smallint;

-- Reservations still open when this migration runs get slots too, so they keep counting.
WITH open AS (
  SELECT id, row_number() OVER (ORDER BY created_at, id) AS n
    FROM chat_reservations WHERE status = 'RESERVED'
), assigned AS (
  UPDATE chat_global_slots g SET reservation_id = o.id, claimed_at = now()
    FROM open o WHERE g.slot = o.n
  RETURNING g.slot, g.reservation_id
)
UPDATE chat_reservations r SET slot = a.slot FROM assigned a WHERE r.id = a.reservation_id;
