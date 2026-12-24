-- USD ledger of the paid generation provider (OpenAI). One row per provider call, written by the API
-- through its replay role before the call: the worst-case cost is reserved first, then replaced by the
-- cost of the reported usage. A row that is never settled (crash, unknown outcome) keeps its full
-- reservation, so it can never become free budget. No question, answer or account data is stored.
-- Amounts are integer nano-USD (1 USD = 1e9). See sarag.app.llm_budget.
CREATE TABLE replay.llm_spend (
  call_id uuid PRIMARY KEY,
  provider text NOT NULL CHECK (length(provider) BETWEEN 1 AND 40),
  model text NOT NULL CHECK (length(model) BETWEEN 1 AND 80),
  day date NOT NULL,
  reserved_nanousd bigint NOT NULL CHECK (reserved_nanousd > 0),
  charged_nanousd bigint CHECK (charged_nanousd >= 0),
  input_tokens integer CHECK (input_tokens >= 0),
  cached_tokens integer CHECK (cached_tokens >= 0),
  output_tokens integer CHECK (output_tokens >= 0),
  reasoning_tokens integer CHECK (reasoning_tokens >= 0),
  outcome text CHECK (length(outcome) <= 40),
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz
);
CREATE INDEX llm_spend_provider_day ON replay.llm_spend (provider, day);
