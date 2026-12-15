PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS source (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    base_url     TEXT NOT NULL,
    robots_txt   TEXT NOT NULL,   -- as read before collection
    robots_on    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS thread (
    id          INTEGER PRIMARY KEY,
    source_id   INTEGER NOT NULL REFERENCES source(id),
    section     TEXT NOT NULL,
    url         TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    pages_total INTEGER,
    pages_done  INTEGER NOT NULL DEFAULT 0
);

-- Author names and profile links are deliberately not collected.
CREATE TABLE IF NOT EXISTS post (
    id          INTEGER PRIMARY KEY,
    thread_id   INTEGER NOT NULL REFERENCES thread(id),
    external_id TEXT NOT NULL,
    url         TEXT NOT NULL,
    posted_at   TEXT NOT NULL,
    is_first    INTEGER NOT NULL,
    text        TEXT NOT NULL,    -- quoted posts removed, contact details masked
    fetched_at  TEXT NOT NULL,
    UNIQUE (thread_id, external_id)
);

-- One row per question selected from a post.
CREATE TABLE IF NOT EXISTS question (
    id              INTEGER PRIMARY KEY,
    post_id         INTEGER NOT NULL REFERENCES post(id),
    kind            TEXT NOT NULL CHECK (kind IN ('status', 'advice')),
    text            TEXT NOT NULL,  -- verbatim
    matched_rule    TEXT NOT NULL,  -- why screening selected it
    -- Coding. decision: include / exclude, with a reason for every exclusion.
    decision        TEXT CHECK (decision IN ('include', 'exclude')),
    exclude_reason  TEXT,
    action          TEXT CHECK (action IN ('sale', 'use')),
    target          TEXT,           -- advice: pest, disease or weed, possibly from the title
    crop            TEXT,           -- advice: crop, if given
    product_mention TEXT,           -- as written by the author
    permit_key      TEXT,           -- link to product.permit_key in pl-ppp-validity-register.sqlite
    coded_by        TEXT,
    coded_at        TEXT,
    UNIQUE (post_id, kind, text)
);

-- Who decided what about each candidate. The proposal came from a language model; the two
-- fruit growers worked independently; the author decided only where the growers disagreed.
CREATE TABLE IF NOT EXISTS review (
    question_id INTEGER PRIMARY KEY REFERENCES question(id),
    proposal    TEXT NOT NULL CHECK (proposal IN ('include', 'exclude')),
    grower_1    TEXT NOT NULL CHECK (grower_1 IN ('include', 'exclude')),
    grower_2    TEXT NOT NULL CHECK (grower_2 IN ('include', 'exclude')),
    author      TEXT CHECK (author IN ('include', 'exclude'))
);
