-- The lender's own records, in `lender`. The CRM it reports to is a separate system, in `crm`, and is only
-- ever written through its webhook.
CREATE SCHEMA IF NOT EXISTS lender;
CREATE SCHEMA IF NOT EXISTS crm;

CREATE TABLE IF NOT EXISTS lender.accounts (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    name_hi     text NOT NULL,                            -- the same name in Devanagari, for Hindi speech
    language    text NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi')),
    birth_day   int  NOT NULL CHECK (birth_day BETWEEN 1 AND 31),
    birth_month int  NOT NULL CHECK (birth_month BETWEEN 1 AND 12),
    phone       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS lender.instalments (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    due_date   date NOT NULL,
    amount     int  NOT NULL CHECK (amount > 0),        -- whole rupees
    late_fee   int  NOT NULL DEFAULT 0 CHECK (late_fee >= 0),
    paid_at    timestamptz
);

CREATE TABLE IF NOT EXISTS lender.calls (
    id           uuid PRIMARY KEY,
    account_id   text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    started_at   timestamptz NOT NULL,
    ended_at     timestamptz,
    requested    boolean NOT NULL DEFAULT false,         -- the customer asked for this call
    simulated    boolean NOT NULL DEFAULT false,         -- the caller is a program
    identity     text NOT NULL DEFAULT 'unknown' CHECK (identity IN ('unknown', 'confirmed', 'failed', 'third_party')),
    outcome      text,
    retain_until date NOT NULL
);

-- Everything that happened, in order. Rows are only added.
CREATE TABLE IF NOT EXISTS lender.call_events (
    call_id uuid NOT NULL REFERENCES lender.calls ON DELETE CASCADE,
    seq     int  NOT NULL,
    at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    kind    text NOT NULL,
    data    jsonb NOT NULL DEFAULT '{}',
    PRIMARY KEY (call_id, seq)
);

-- One of each per call, so a repeated tool call cannot record a second one.
CREATE TABLE IF NOT EXISTS lender.promises (
    call_id    uuid PRIMARY KEY REFERENCES lender.calls ON DELETE CASCADE,
    account_id text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    amount     int  NOT NULL CHECK (amount > 0),
    pay_on     date NOT NULL
);
CREATE TABLE IF NOT EXISTS lender.callbacks (
    call_id    uuid PRIMARY KEY REFERENCES lender.calls ON DELETE CASCADE,
    account_id text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    call_at    timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS lender.disputes (
    call_id    uuid PRIMARY KEY REFERENCES lender.calls ON DELETE CASCADE,
    account_id text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    kind       text NOT NULL,
    detail     text NOT NULL
);
CREATE TABLE IF NOT EXISTS lender.messages (
    call_id    uuid PRIMARY KEY REFERENCES lender.calls ON DELETE CASCADE,
    account_id text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    phone      text NOT NULL,                            -- always the registered number
    body       text NOT NULL
);
CREATE TABLE IF NOT EXISTS lender.handovers (
    call_id    uuid PRIMARY KEY REFERENCES lender.calls ON DELETE CASCADE,
    account_id text NOT NULL REFERENCES lender.accounts ON DELETE CASCADE,
    reason     text NOT NULL,
    urgent     boolean NOT NULL DEFAULT false,
    summary    text NOT NULL
);
