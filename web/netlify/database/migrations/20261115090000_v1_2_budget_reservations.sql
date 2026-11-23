-- ScholarLens v1.2 security corrective pass (V12-SEC-02): the shared AI budget is reserved before
-- the provider is called, settled after it answers, and charged in full when a reservation is
-- never settled. One row per UTC day holds the budget state; every change to it is a single SQL
-- statement that locks that row, so concurrent requests from any number of app instances cannot
-- both take the last tokens.

CREATE TABLE chat_budget_days (
  day           date PRIMARY KEY,
  used_tokens   bigint  NOT NULL DEFAULT 0 CHECK (used_tokens >= 0),      -- settled or forfeited
  reserved      bigint  NOT NULL DEFAULT 0 CHECK (reserved >= 0),         -- held by open reservations
  inflight      integer NOT NULL DEFAULT 0 CHECK (inflight >= 0)          -- open reservations
);

CREATE TABLE chat_reservations (
  id              uuid PRIMARY KEY,
  day             date NOT NULL REFERENCES chat_budget_days(day),
  subject         text NOT NULL,                 -- keyed hash or account ID, as in rate_counters
  tokens          bigint NOT NULL CHECK (tokens > 0),
  status          text NOT NULL CHECK (status IN ('RESERVED', 'SETTLED', 'EXPIRED')),
  charged_tokens  bigint CHECK (charged_tokens >= 0),
  outcome         text,                          -- SUCCESS, a provider error code, or EXPIRED
  created_at      timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL,
  settled_at      timestamptz
);
CREATE INDEX chat_reservations_open ON chat_reservations (expires_at) WHERE status = 'RESERVED';
