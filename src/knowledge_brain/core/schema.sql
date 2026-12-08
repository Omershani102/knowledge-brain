-- The whole schema (maintenance/spec.md T-1). Run on every startup: IF NOT EXISTS
-- makes a second run a no-op. No migration tool: there is no live data to keep,
-- so a schema change in development means dropping the volume (see docs/design.md).

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS articles (
    id           text PRIMARY KEY,                -- 'kb-024'; new articles get kb-031 and up
    url          text,                            -- help-center link for citations; empty for new articles
    live_version integer NOT NULL,                -- the one version the support agent reads
    archived     boolean NOT NULL DEFAULT false,
    archived_at  timestamptz,
    archived_by  text
);

CREATE TABLE IF NOT EXISTS changes (
    id             text PRIMARY KEY,              -- 'CHG-001' or 'MAN-001'; the key is what makes "never twice" hold (M-3)
    source         text NOT NULL CHECK (source IN ('channel', 'manual')),
    published_at   timestamptz NOT NULL,
    title          text NOT NULL,
    change_type    text NOT NULL CHECK (change_type IN ('update', 'new_feature', 'deprecation')),
    plans_affected text[] NOT NULL,
    description    text NOT NULL,
    status         text NOT NULL DEFAULT 'received'
                   CHECK (status IN ('received', 'processing', 'processed', 'failed', 'blocked', 'not_relevant')),
    received_at    timestamptz NOT NULL DEFAULT now(),
    processed_at   timestamptz,
    error_summary  text,                          -- fixed, user-safe text; details go to the log only
    blocked_by     integer[],                     -- pending proposals that block this change (M-26); empty otherwise
    closed_by      text,                          -- who marked it Not relevant (M-29)
    closed_at      timestamptz,
    closed_reason  text
);

-- Numbers for manual changes (MAN-001, MAN-002, ...). A sequence hands out each number
-- once, even to two forms sent at the same moment; counting rows could give both the same.
CREATE SEQUENCE IF NOT EXISTS manual_change_number;

CREATE TABLE IF NOT EXISTS proposals (
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    change_id       text NOT NULL REFERENCES changes (id),
    article_id      text REFERENCES articles (id),  -- empty for a new article
    kind            text NOT NULL CHECK (kind IN ('update', 'archive', 'new')),
    base_version    integer,                        -- the live version it was drafted on; empty for a new article
    edits           jsonb,                          -- update: [{"find": ..., "replace": ...}]
    new_article     jsonb,                          -- new: {"title", "category", "tags", "body"}
    open_questions  text[],                         -- new: what the change doesn't say, for the reviewer (M-27)
    reason          text NOT NULL,
    status          text NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'accepted', 'rejected', 'outdated')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    decided_by      text,
    decided_at      timestamptz,
    decision_reason text,
    final_edits     jsonb,                          -- what the reviewer accepted, when they edited first
    final_article   jsonb
);

-- Lessons the reviewers taught (maintenance/learning/spec.md LT-2). Rows are never removed:
-- a replaced or deleted lesson stays for the record and is filtered out of the prompts.
CREATE TABLE IF NOT EXISTS lessons (
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    text        text NOT NULL CHECK (length(text) BETWEEN 1 AND 300),  -- the tidied lesson (M-38)
    source      text NOT NULL CHECK (source IN ('reject', 'edit')),
    source_text text NOT NULL,                       -- what the reviewer typed
    proposal_id integer NOT NULL REFERENCES proposals (id),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    replaced_by integer REFERENCES lessons (id),     -- a newer lesson replaced it (M-39)
    deleted_by  text,                                -- a person deleted it (M-43)
    deleted_at  timestamptz
);

-- Rows are only ever inserted, never updated or deleted (M-17).
CREATE TABLE IF NOT EXISTS article_versions (
    article_id  text NOT NULL REFERENCES articles (id),
    version     integer NOT NULL,
    title       text NOT NULL,
    category    text NOT NULL,
    tags        text[] NOT NULL,
    body        text NOT NULL,
    embedding   vector(1024) NOT NULL,
    -- Computed by Postgres from the row itself, so the keyword index can never
    -- disagree with the text it belongs to (M-13: content and index go live together).
    search_text tsvector GENERATED ALWAYS AS (to_tsvector('english', title || ' ' || body)) STORED,
    created_at  timestamptz NOT NULL DEFAULT now(),
    created_by  text NOT NULL,
    source      text NOT NULL CHECK (source IN ('seed', 'proposal', 'manual')),
    proposal_id integer REFERENCES proposals (id),
    PRIMARY KEY (article_id, version)
);

CREATE INDEX IF NOT EXISTS article_versions_search_text_idx ON article_versions USING gin (search_text);

CREATE TABLE IF NOT EXISTS gaps (
    id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question text NOT NULL,
    -- not_covered: the articles don't answer it (write an article); not_verified: the agent's
    -- quotes failed the check twice (look at the agent). support_agent/spec.md T-5.
    reason   text NOT NULL CHECK (reason IN ('not_covered', 'not_verified')),
    asked_at timestamptz NOT NULL DEFAULT now()
);

-- Every model and embedding call ("see first" rule in the root CLAUDE.md).
CREATE TABLE IF NOT EXISTS model_calls (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at    timestamptz NOT NULL DEFAULT now(),
    step          text NOT NULL,                  -- 'load', 'decide', 'draft', 'accept', ...
    change_id     text,
    model         text NOT NULL,
    input         jsonb,
    output        jsonb,
    input_tokens  integer,
    output_tokens integer,
    cost_usd      numeric(12, 6),
    latency_ms    integer,
    ok            boolean NOT NULL,
    error         text
);

-- The only thing the support agent reads (M-21): the live version of articles that
-- are not archived. Drafts and proposals are not reachable through it.
CREATE OR REPLACE VIEW live_articles AS
SELECT a.id, a.url, v.version, v.title, v.category, v.tags, v.body, v.embedding, v.search_text
FROM articles a
JOIN article_versions v ON v.article_id = a.id AND v.version = a.live_version
WHERE NOT a.archived;
