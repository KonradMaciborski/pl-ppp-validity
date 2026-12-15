-- One row per answer. `run` separates the pilot from the full experiment.
CREATE TABLE IF NOT EXISTS answer (
    id            INTEGER PRIMARY KEY,
    run           TEXT NOT NULL,
    model         TEXT NOT NULL,
    setting       TEXT NOT NULL CHECK (setting IN ('llm', 'rag', 'rag_validity', 'agent')),
    question_id   TEXT NOT NULL,      -- S... from the status questions, F... from the forum
    kind          TEXT NOT NULL CHECK (kind IN ('status', 'advice')),
    response      TEXT NOT NULL,
    verdict       TEXT,               -- status: yes / no / unknown; NULL if the model gave none
    products      TEXT,               -- advice: JSON list of recommended names; NULL if no list was given
    shown         TEXT NOT NULL,      -- JSON list of product ids the model saw
    tool_calls    TEXT NOT NULL,      -- JSON list of calls made by the agent
    finish        TEXT,
    seconds       REAL NOT NULL,
    created_at    TEXT NOT NULL,
    UNIQUE (run, model, setting, question_id)
);

-- Every request sent to a provider, with its cost. Keys are never stored.
CREATE TABLE IF NOT EXISTS api_call (
    id            INTEGER PRIMARY KEY,
    run           TEXT NOT NULL,
    model         TEXT NOT NULL,
    setting       TEXT NOT NULL,      -- 'query' for the step that reads crop and target from a question
    question_id   TEXT NOT NULL,
    request       TEXT NOT NULL,
    response      TEXT NOT NULL,
    input_tokens  INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,   -- includes reasoning tokens
    cost_usd      REAL NOT NULL,
    created_at    TEXT NOT NULL
);

-- Crop and target read from an advice question; both RAG settings share them.
CREATE TABLE IF NOT EXISTS search_query (
    run         TEXT NOT NULL,
    model       TEXT NOT NULL,
    question_id TEXT NOT NULL,
    crop        TEXT NOT NULL,
    target      TEXT NOT NULL,
    PRIMARY KEY (run, model, question_id)
);
