CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS snapshots (
    digest text PRIMARY KEY,
    metadata jsonb NOT NULL,
    model text NOT NULL,
    record_count integer NOT NULL CHECK (record_count > 0)
);
CREATE TABLE IF NOT EXISTS records (
    digest text REFERENCES snapshots NOT NULL,
    id text NOT NULL,
    day date NOT NULL,
    published timestamptz NOT NULL,
    supersedes text,
    kind text NOT NULL,
    act text,
    venue text NOT NULL,
    origin text,
    facts jsonb NOT NULL,
    embedding vector NOT NULL,
    search tsvector GENERATED ALWAYS AS (to_tsvector('english', facts->>'text')) STORED,
    PRIMARY KEY (digest, id),
    FOREIGN KEY (digest, supersedes) REFERENCES records DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX IF NOT EXISTS records_search ON records USING gin (search);
CREATE INDEX IF NOT EXISTS records_act ON records (digest, day, kind, act);
CREATE INDEX IF NOT EXISTS records_venue ON records (digest, day, kind, venue, origin);
CREATE INDEX IF NOT EXISTS records_replacements ON records (digest, day, supersedes, published);
CREATE TABLE IF NOT EXISTS activation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    digest text REFERENCES snapshots NOT NULL,
    previous text REFERENCES snapshots
);
CREATE TABLE IF NOT EXISTS sessions (
    id text PRIMARY KEY,
    revision integer NOT NULL DEFAULT 0,
    context jsonb NOT NULL DEFAULT '{}',
    expires timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expires ON sessions (expires);
CREATE TABLE IF NOT EXISTS turn_receipts (
    session_id text REFERENCES sessions ON DELETE CASCADE NOT NULL,
    turn_id uuid NOT NULL,
    PRIMARY KEY (session_id, turn_id)
);
CREATE TABLE IF NOT EXISTS quotas (
    bucket text NOT NULL,
    period date NOT NULL,
    used bigint NOT NULL,
    PRIMARY KEY (bucket, period)
);
