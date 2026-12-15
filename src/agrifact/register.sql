PRAGMA foreign_keys = ON;

CREATE TABLE source_file (
    id            INTEGER PRIMARY KEY,
    snapshot_date TEXT NOT NULL,
    path          TEXT NOT NULL,
    sha256        TEXT NOT NULL
);

-- One row per register entry. permit_key is permit_no without spaces, lower-case;
-- it is NOT unique, because the source itself repeats a few permit numbers.
CREATE TABLE product (
    id               INTEGER PRIMARY KEY,
    permit_no        TEXT NOT NULL,
    permit_key       TEXT NOT NULL,
    name             TEXT NOT NULL,
    kind             TEXT,
    holder           TEXT,
    producer         TEXT,
    active_substance TEXT,
    issued_on        TEXT,
    list_status      TEXT NOT NULL CHECK (list_status IN ('listed', 'removed')),
    source_file_id   INTEGER NOT NULL REFERENCES source_file(id),
    source_row       INTEGER NOT NULL
);
CREATE INDEX product_key ON product(permit_key);
CREATE INDEX product_name ON product(name);

-- Last day (inclusive) on which an action is allowed.
-- A missing row means the source does not give the date, not that the action is allowed.
CREATE TABLE validity (
    product_id INTEGER NOT NULL REFERENCES product(id),
    action     TEXT NOT NULL CHECK (action IN ('authorisation', 'sale', 'use')),
    valid_to   TEXT NOT NULL,
    PRIMARY KEY (product_id, action)
);

-- What a product is registered for, from the ministry's separate file of uses.
-- The file covers only products in the current register, not removed ones.
CREATE TABLE product_use (
    id             INTEGER PRIMARY KEY,
    product_id     INTEGER NOT NULL REFERENCES product(id),
    crop           TEXT,
    target         TEXT,
    source_file_id INTEGER NOT NULL REFERENCES source_file(id),
    source_row     INTEGER NOT NULL
);
CREATE INDEX product_use_product ON product_use(product_id);

-- Anomalies found in the source. Values are kept as published; products listed
-- here should be excluded from automatically labelled claims.
CREATE TABLE data_issue (
    product_id INTEGER NOT NULL REFERENCES product(id),
    code       TEXT NOT NULL,
    detail     TEXT
);
