-- ScholarLens v1.2: accounts, saved programmes, chat history, and the shared abuse-protection state.
-- Applied by Netlify Database on deploy (production before publish, previews on their own branch).
-- Never edit this file after it has been applied: write a new migration instead.

CREATE TABLE users (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  google_sub  text NOT NULL UNIQUE,            -- Google OIDC subject: the stable identity
  email       text NOT NULL,                   -- verified Google email, lower case
  name        text,
  avatar_url  text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE saved_programmes (
  user_id       uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  programme_id  text NOT NULL,
  cycle_id      text,
  saved_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, programme_id)
);

CREATE TABLE chat_threads (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title       text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chat_threads_user_updated ON chat_threads (user_id, updated_at DESC);

CREATE TABLE chat_messages (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  thread_id   uuid NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
  role        text NOT NULL CHECK (role IN ('user', 'assistant')),
  content     text NOT NULL,
  provider    text,                            -- e.g. 'gemini'; null for the user's own message
  metadata    jsonb NOT NULL DEFAULT '{}'::jsonb, -- model, scope IDs, token usage; never secrets
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chat_messages_thread_created ON chat_messages (thread_id, created_at);

-- Fixed-window counters shared by every function instance (rate limits and the daily budget).
-- `bucket` holds a keyed hash or a global name, never a raw IP address or email.
CREATE TABLE rate_counters (
  bucket        text NOT NULL,
  window_start  timestamptz NOT NULL,
  hits          integer NOT NULL DEFAULT 0,
  PRIMARY KEY (bucket, window_start)
);

-- One in-flight chat request per subject; a lease expires on its own if a function dies.
CREATE TABLE chat_leases (
  subject     text PRIMARY KEY,
  lease_id    uuid NOT NULL,
  expires_at  timestamptz NOT NULL
);
