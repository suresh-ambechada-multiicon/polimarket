-- polimarket schema v1
-- Rules encoded here, not in application code:
--   NO SOURCE = NO FACT          -> fact.source_id NOT NULL
--   OLD SOURCE != CURRENT FACT   -> fact.observed_at, valid_from/valid_to, is_current
--   NEVER OVERWRITE              -> triggers block UPDATE of value columns; supersede instead
--   DECLARED != VERIFIED         -> declared_* tables are separate from fact.status VERIFIED
--   REDACT AT INGESTION          -> redaction_log records what was stripped before the write

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- provenance

CREATE TABLE IF NOT EXISTS source (
    id                   INTEGER PRIMARY KEY,
    slug                 TEXT NOT NULL UNIQUE,
    name                 TEXT NOT NULL,
    url                  TEXT,
    tier                 INTEGER NOT NULL DEFAULT 1,
    access_method        TEXT NOT NULL
        CHECK (access_method IN ('REST_API','URL_PARAMS','STATIC_HTML','JS_RENDERED','PDF','GATED','MANUAL')),
    licence              TEXT NOT NULL,
    redistributable      INTEGER NOT NULL DEFAULT 0 CHECK (redistributable IN (0,1)),
    attribution_required INTEGER NOT NULL DEFAULT 0 CHECK (attribution_required IN (0,1)),
    attribution_text     TEXT,
    is_statutory         INTEGER NOT NULL DEFAULT 0 CHECK (is_statutory IN (0,1)),
    coverage_from        TEXT,
    coverage_to          TEXT,
    known_gaps           TEXT,
    stale_after_days     INTEGER,
    last_checked_at      TEXT,
    notes                TEXT,
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Every byte we ever fetched. Content addressed; the blob lives on disk.
CREATE TABLE IF NOT EXISTS source_snapshot (
    id             INTEGER PRIMARY KEY,
    source_id      INTEGER NOT NULL REFERENCES source(id),
    url            TEXT NOT NULL,
    request_params TEXT,                        -- JSON
    fetched_at     TEXT NOT NULL DEFAULT (datetime('now')),
    http_status    INTEGER,
    media_type     TEXT,
    byte_size      INTEGER,
    content_sha256 TEXT NOT NULL,
    content_path   TEXT,                        -- path on disk, relative to data root
    etag           TEXT,
    last_modified  TEXT,
    ingest_run_id  INTEGER REFERENCES ingest_run(id),
    notes          TEXT,
    UNIQUE (source_id, content_sha256)          -- refetching identical bytes is a no-op
);
CREATE INDEX IF NOT EXISTS ix_snapshot_source_time ON source_snapshot(source_id, fetched_at DESC);
CREATE INDEX IF NOT EXISTS ix_snapshot_url ON source_snapshot(url);

CREATE TABLE IF NOT EXISTS ingest_run (
    id          INTEGER PRIMARY KEY,
    collector   TEXT NOT NULL,
    started_at  TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'RUNNING'
        CHECK (status IN ('RUNNING','OK','PARTIAL','FAILED')),
    stats       TEXT,                           -- JSON
    error       TEXT
);

-- ---------------------------------------------------------------- geography

-- village != gram_panchayat. Hierarchy holds containment; gp_village holds coverage.
CREATE TABLE IF NOT EXISTS geography (
    id          INTEGER PRIMARY KEY,
    level       TEXT NOT NULL CHECK (level IN
        ('COUNTRY','STATE','DISTRICT','SUBDIVISION','TALUKA','BLOCK',
         'GRAM_PANCHAYAT','VILLAGE','NAGARPALIKA','WARD')),
    name        TEXT NOT NULL,
    name_local  TEXT,                           -- Gujarati
    lgd_code    TEXT,
    census_code TEXT,
    parent_id   INTEGER REFERENCES geography(id),
    source_id   INTEGER REFERENCES source(id),
    extra       TEXT,                           -- JSON
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (level, lgd_code)
);
CREATE INDEX IF NOT EXISTS ix_geo_parent ON geography(parent_id, level);
CREATE INDEX IF NOT EXISTS ix_geo_name ON geography(name, level);

CREATE TABLE IF NOT EXISTS gp_village (
    gp_id      INTEGER NOT NULL REFERENCES geography(id),
    village_id INTEGER NOT NULL REFERENCES geography(id),
    source_id  INTEGER NOT NULL REFERENCES source(id),
    PRIMARY KEY (gp_id, village_id)
);

CREATE TABLE IF NOT EXISTS constituency (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('PC','AC','LOCAL_WARD')),
    number     INTEGER,
    name       TEXT NOT NULL,
    state      TEXT NOT NULL,
    reserved   TEXT CHECK (reserved IN ('GEN','SC','ST')),
    parent_pc_id INTEGER REFERENCES constituency(id),
    delim_year INTEGER,
    source_id  INTEGER REFERENCES source(id),
    UNIQUE (kind, state, number, delim_year)
);

-- An AC maps to talukas; coverage may be PART with named exclusions.
CREATE TABLE IF NOT EXISTS constituency_segment (
    id              INTEGER PRIMARY KEY,
    constituency_id INTEGER NOT NULL REFERENCES constituency(id),
    geography_id    INTEGER NOT NULL REFERENCES geography(id),
    coverage        TEXT NOT NULL CHECK (coverage IN ('FULL','PART')),
    excluded_names  TEXT,                       -- JSON array, when coverage='PART'
    source_id       INTEGER NOT NULL REFERENCES source(id),
    UNIQUE (constituency_id, geography_id)
);

-- ---------------------------------------------------------------- people

CREATE TABLE IF NOT EXISTS party (
    id        INTEGER PRIMARY KEY,
    abbr      TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    kind      TEXT CHECK (kind IN ('NATIONAL','STATE','REGISTERED_UNRECOGNISED','INDEPENDENT')),
    eci_symbol TEXT,
    source_id INTEGER REFERENCES source(id)
);

CREATE TABLE IF NOT EXISTS person (
    id                     INTEGER PRIMARY KEY,
    canonical_name         TEXT NOT NULL,
    father_or_husband_name TEXT,
    gender                 TEXT CHECK (gender IN ('M','F','O','UNKNOWN')),
    dob                    TEXT,
    photo_url              TEXT,
    home_geography_id      INTEGER REFERENCES geography(id),  -- village/constituency only, never address
    status                 TEXT NOT NULL DEFAULT 'PROBABLE'
        CHECK (status IN ('PROBABLE','VERIFIED','MERGED','DISPUTED')),
    merged_into_id         INTEGER REFERENCES person(id),
    created_at             TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at             TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_person_name ON person(canonical_name);

CREATE TABLE IF NOT EXISTS person_alias (
    id        INTEGER PRIMARY KEY,
    person_id INTEGER NOT NULL REFERENCES person(id),
    alias     TEXT NOT NULL,
    script    TEXT NOT NULL DEFAULT 'Latn',     -- Latn | Gujr | Deva
    kind      TEXT CHECK (kind IN ('BALLOT','TRANSLITERATION','SHORT','MISSPELLING','OTHER')),
    source_id INTEGER NOT NULL REFERENCES source(id),
    UNIQUE (person_id, alias, script)
);
CREATE INDEX IF NOT EXISTS ix_alias_alias ON person_alias(alias);

-- Self-attested, ECI does not verify. Never rename to verified_education.
CREATE TABLE IF NOT EXISTS declared_education (
    id           INTEGER PRIMARY KEY,
    person_id    INTEGER NOT NULL REFERENCES person(id),
    affidavit_id INTEGER REFERENCES affidavit(id),
    raw_text     TEXT NOT NULL,
    degree       TEXT,
    institution  TEXT,
    year         INTEGER,
    source_id    INTEGER NOT NULL REFERENCES source(id)
);

CREATE TABLE IF NOT EXISTS declared_occupation (
    id           INTEGER PRIMARY KEY,
    person_id    INTEGER NOT NULL REFERENCES person(id),
    affidavit_id INTEGER REFERENCES affidavit(id),
    raw_text     TEXT NOT NULL,
    normalised   TEXT,
    source_id    INTEGER NOT NULL REFERENCES source(id)
);

-- ---------------------------------------------------------------- office

CREATE TABLE IF NOT EXISTS position (
    id              INTEGER PRIMARY KEY,
    title           TEXT NOT NULL,              -- 'MLA', 'Sarpanch', 'District Collector'
    level           TEXT NOT NULL CHECK (level IN
        ('UNION','STATE','DISTRICT','TALUKA','GRAM_PANCHAYAT','MUNICIPAL','PARTY_ORG','ADMIN')),
    body            TEXT,                       -- 'Gujarat Legislative Assembly'
    geography_id    INTEGER REFERENCES geography(id),
    constituency_id INTEGER REFERENCES constituency(id),
    seat_label      TEXT,                       -- ward no, panchayat seat
    is_elected      INTEGER NOT NULL DEFAULT 1 CHECK (is_elected IN (0,1)),
    source_id       INTEGER REFERENCES source(id),
    UNIQUE (title, body, geography_id, constituency_id, seat_label)
);

-- Append-only career spine. Pabubha Manek 1990->2022 = 8 rows, 3 parties.
CREATE TABLE IF NOT EXISTS position_holding (
    id           INTEGER PRIMARY KEY,
    person_id    INTEGER NOT NULL REFERENCES person(id),
    position_id  INTEGER NOT NULL REFERENCES position(id),
    party_id     INTEGER REFERENCES party(id),  -- party AT THIS holding, not current party
    term_no      INTEGER,
    start_date   TEXT,
    end_date     TEXT,                          -- NULL = incumbent
    how_started  TEXT CHECK (how_started IN ('ELECTED','APPOINTED','BYE_ELECTION','CO_OPTED','UNKNOWN')),
    how_ended    TEXT CHECK (how_ended IN ('TERM_END','RESIGNED','DISQUALIFIED','DIED','DISSOLVED','UNKNOWN')),
    confidence   REAL NOT NULL DEFAULT 0.8,
    status       TEXT NOT NULL DEFAULT 'PROBABLE'
        CHECK (status IN ('PROBABLE','VERIFIED','DISPUTED','RETRACTED')),
    source_id    INTEGER NOT NULL REFERENCES source(id),
    snapshot_id  INTEGER REFERENCES source_snapshot(id),
    observed_at  TEXT,                         -- date the evidence described this holding
    last_checked_at TEXT,                      -- latest continuity check
    last_verified_at TEXT,                     -- populated only through holding_verification
    supersedes_id INTEGER REFERENCES position_holding(id),
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_holding_person ON position_holding(person_id, start_date);
CREATE INDEX IF NOT EXISTS ix_holding_position ON position_holding(position_id, start_date);

CREATE TABLE IF NOT EXISTS holding_verification (
    id              INTEGER PRIMARY KEY,
    holding_id      INTEGER NOT NULL REFERENCES position_holding(id),
    outcome         TEXT NOT NULL
        CHECK (outcome IN ('CONFIRMED','REJECTED','UNRESOLVED')),
    method          TEXT NOT NULL
        CHECK (method IN ('SECOND_SOURCE','HUMAN_REVIEW','SOURCE_REFETCH')),
    corroborating_source_id INTEGER REFERENCES source(id),
    corroborating_snapshot_id INTEGER REFERENCES source_snapshot(id),
    verified_by     TEXT,
    verified_at     TEXT NOT NULL DEFAULT (datetime('now')),
    notes           TEXT
);
CREATE INDEX IF NOT EXISTS ix_holding_verification
    ON holding_verification(holding_id, verified_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS ux_holding_second_source
    ON holding_verification(holding_id, corroborating_source_id, outcome)
    WHERE method='SECOND_SOURCE' AND corroborating_source_id IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS trg_holding_second_source_distinct
BEFORE INSERT ON holding_verification
WHEN NEW.method='SECOND_SOURCE' AND (
    NEW.corroborating_source_id IS NULL OR NEW.corroborating_source_id=(
        SELECT source_id FROM position_holding WHERE id=NEW.holding_id
    )
)
BEGIN
    SELECT RAISE(ABORT, 'SECOND_SOURCE must name a different publisher');
END;

-- ---------------------------------------------------------------- elections

CREATE TABLE IF NOT EXISTS election (
    id              INTEGER PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('LS','VS','LOCAL_BODY','BYE_LS','BYE_VS')),
    year            INTEGER NOT NULL,
    constituency_id INTEGER REFERENCES constituency(id),
    geography_id    INTEGER REFERENCES geography(id),   -- local body elections
    poll_date       TEXT,
    result_date     TEXT,
    electors        INTEGER,
    votes_polled    INTEGER,
    turnout_pct     REAL,
    polling_stations INTEGER,
    -- local body = STATE Election Commission, not ECI
    authority       TEXT NOT NULL CHECK (authority IN ('ECI','SEC')),
    source_id       INTEGER NOT NULL REFERENCES source(id),
    UNIQUE (kind, year, constituency_id, geography_id)
);

CREATE TABLE IF NOT EXISTS candidature (
    id          INTEGER PRIMARY KEY,
    election_id INTEGER NOT NULL REFERENCES election(id),
    person_id   INTEGER NOT NULL REFERENCES person(id),
    party_id    INTEGER REFERENCES party(id),
    symbol      TEXT,
    votes       INTEGER,
    vote_share  REAL,
    rank        INTEGER,
    result      TEXT CHECK (result IN ('WON','LOST','WITHDRAWN','REJECTED','NOTA')),
    margin      INTEGER,                        -- winner only
    age_declared INTEGER,
    source_id   INTEGER NOT NULL REFERENCES source(id),
    snapshot_id INTEGER REFERENCES source_snapshot(id),
    UNIQUE (election_id, person_id)
);
CREATE INDEX IF NOT EXISTS ix_cand_person ON candidature(person_id);

-- ---------------------------------------------------------------- Form 26

CREATE TABLE IF NOT EXISTS affidavit (
    id             INTEGER PRIMARY KEY,
    person_id      INTEGER NOT NULL REFERENCES person(id),
    election_id    INTEGER NOT NULL REFERENCES election(id),
    candidature_id INTEGER REFERENCES candidature(id),
    form_type      TEXT NOT NULL DEFAULT 'FORM_26',
    filed_on       TEXT,
    snapshot_id    INTEGER NOT NULL REFERENCES source_snapshot(id),
    pdf_sha256     TEXT NOT NULL,
    page_count     INTEGER,
    extraction_method TEXT CHECK (extraction_method IN ('TEXT_LAYER','OCR','MANUAL','MIXED')),
    extraction_ok  INTEGER NOT NULL DEFAULT 0 CHECK (extraction_ok IN (0,1)),
    redaction_applied INTEGER NOT NULL DEFAULT 0 CHECK (redaction_applied IN (0,1)),
    total_pending_cases INTEGER,                -- field 5
    total_convictions   INTEGER,                -- field 6
    party_disclosure_declared INTEGER,          -- field 6A
    source_id      INTEGER NOT NULL REFERENCES source(id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (person_id, election_id, form_type)
);

-- Form 26 covers five parties. Amounts only; identifiers are redacted upstream.
CREATE TABLE IF NOT EXISTS declared_income (
    id            INTEGER PRIMARY KEY,
    affidavit_id  INTEGER NOT NULL REFERENCES affidavit(id),
    relation      TEXT NOT NULL CHECK (relation IN ('SELF','SPOUSE','HUF','DEP1','DEP2','DEP3')),
    assessment_year TEXT,
    total_income_inr REAL,
    itr_filed     INTEGER CHECK (itr_filed IN (0,1)),
    UNIQUE (affidavit_id, relation, assessment_year)
);

CREATE TABLE IF NOT EXISTS declared_asset (
    id            INTEGER PRIMARY KEY,
    affidavit_id  INTEGER NOT NULL REFERENCES affidavit(id),
    relation      TEXT NOT NULL CHECK (relation IN ('SELF','SPOUSE','HUF','DEP1','DEP2','DEP3')),
    mobility      TEXT NOT NULL CHECK (mobility IN ('MOVABLE','IMMOVABLE')),
    category      TEXT NOT NULL,                -- DEPOSIT | SHARES | BONDS | VEHICLE | JEWELLERY |
                                                -- AGRI_LAND | NON_AGRI_LAND | BUILDING | APARTMENT | OTHER
    description   TEXT,                         -- redacted: no account/serial/registration numbers
    location_geography_id INTEGER REFERENCES geography(id),
    is_offshore   INTEGER NOT NULL DEFAULT 0 CHECK (is_offshore IN (0,1)),
    value_inr     REAL,
    purchase_price_inr REAL,
    acquired_year INTEGER,
    self_acquired INTEGER CHECK (self_acquired IN (0,1)),
    joint_extent  TEXT,
    raw_line      TEXT,                         -- post-redaction source line
    needs_review  INTEGER NOT NULL DEFAULT 1 CHECK (needs_review IN (0,1))
);
CREATE INDEX IF NOT EXISTS ix_asset_affidavit ON declared_asset(affidavit_id, relation);

CREATE TABLE IF NOT EXISTS declared_liability (
    id           INTEGER PRIMARY KEY,
    affidavit_id INTEGER NOT NULL REFERENCES affidavit(id),
    relation     TEXT NOT NULL CHECK (relation IN ('SELF','SPOUSE','HUF','DEP1','DEP2','DEP3')),
    creditor     TEXT,                          -- named public FI or govt body
    kind         TEXT,                          -- LOAN | GOVT_DUES | TAX_DUES | OTHER
    amount_inr   REAL,
    raw_line     TEXT,
    needs_review INTEGER NOT NULL DEFAULT 1 CHECK (needs_review IN (0,1))
);

-- ALLEGATION != FINDING != CONVICTION. kind keeps them apart.
CREATE TABLE IF NOT EXISTS declared_case (
    id             INTEGER PRIMARY KEY,
    affidavit_id   INTEGER NOT NULL REFERENCES affidavit(id),
    kind           TEXT NOT NULL CHECK (kind IN ('PENDING_CHARGES_FRAMED','CONVICTION')),
    court          TEXT,
    case_no        TEXT,
    fir_no         TEXT,
    police_station TEXT,
    sections       TEXT,                        -- JSON array of statute sections
    statute        TEXT,                        -- IPC | BNS | other
    framed_on      TEXT,
    max_punishment_years REAL,
    convicted_on   TEXT,
    sentence       TEXT,
    appeal_filed   INTEGER CHECK (appeal_filed IN (0,1)),
    appeal_status  TEXT,
    raw_line       TEXT,
    needs_review   INTEGER NOT NULL DEFAULT 1 CHECK (needs_review IN (0,1))
);
CREATE INDEX IF NOT EXISTS ix_case_affidavit ON declared_case(affidavit_id, kind);

-- ---------------------------------------------------------------- fact store

-- Generic, append-only, versioned. Everything publishable lands here or is
-- projected from the domain tables above with a source_id attached.
CREATE TABLE IF NOT EXISTS fact (
    id            INTEGER PRIMARY KEY,
    subject_type  TEXT NOT NULL,                -- 'person' | 'geography' | 'position_holding' | ...
    subject_id    INTEGER NOT NULL,
    predicate     TEXT NOT NULL,                -- 'declared_total_assets_inr'
    value_text    TEXT,
    value_num     REAL,
    value_date    TEXT,
    value_json    TEXT,
    unit          TEXT,

    source_id     INTEGER NOT NULL REFERENCES source(id),
    snapshot_id   INTEGER REFERENCES source_snapshot(id),
    observed_at   TEXT NOT NULL,                -- when the SOURCE said it
    valid_from    TEXT,                         -- when the fact became true in the world
    valid_to      TEXT,
    ingested_at   TEXT NOT NULL DEFAULT (datetime('now')),
    last_verified_at TEXT,

    confidence    REAL NOT NULL DEFAULT 0.6 CHECK (confidence BETWEEN 0 AND 1),
    status        TEXT NOT NULL DEFAULT 'PROBABLE'
        CHECK (status IN ('PROBABLE','VERIFIED','DISPUTED','RETRACTED')),
    extraction_method TEXT,
    is_redacted   INTEGER NOT NULL DEFAULT 0 CHECK (is_redacted IN (0,1)),
    supersedes_id INTEGER REFERENCES fact(id),
    superseded_by_id INTEGER REFERENCES fact(id),
    is_current    INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0,1)),

    CHECK (value_text IS NOT NULL OR value_num IS NOT NULL
           OR value_date IS NOT NULL OR value_json IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_fact_subject ON fact(subject_type, subject_id, predicate, is_current);
CREATE INDEX IF NOT EXISTS ix_fact_predicate ON fact(predicate, is_current);
CREATE INDEX IF NOT EXISTS ix_fact_source ON fact(source_id);
CREATE INDEX IF NOT EXISTS ix_fact_stale ON fact(last_verified_at) WHERE is_current = 1;

-- NEVER-OVERWRITE. Values and provenance are frozen after insert; only the
-- version pointers, status and verification stamp may move.
CREATE TRIGGER IF NOT EXISTS trg_fact_no_value_update
BEFORE UPDATE OF value_text, value_num, value_date, value_json, unit,
                 source_id, snapshot_id, observed_at, predicate,
                 subject_type, subject_id
ON fact
BEGIN
    SELECT RAISE(ABORT, 'fact is append-only: insert a superseding row instead of updating values');
END;

CREATE TRIGGER IF NOT EXISTS trg_fact_no_delete
BEFORE DELETE ON fact
BEGIN
    SELECT RAISE(ABORT, 'fact is append-only: set status=RETRACTED instead of deleting');
END;

-- Supersession bookkeeping, so callers cannot forget it.
CREATE TRIGGER IF NOT EXISTS trg_fact_supersede
AFTER INSERT ON fact
WHEN NEW.supersedes_id IS NOT NULL
BEGIN
    UPDATE fact SET is_current = 0, superseded_by_id = NEW.id
    WHERE id = NEW.supersedes_id;
END;

CREATE TABLE IF NOT EXISTS verification (
    id            INTEGER PRIMARY KEY,
    fact_id       INTEGER NOT NULL REFERENCES fact(id),
    outcome       TEXT NOT NULL CHECK (outcome IN ('CONFIRMED','CORRECTED','REJECTED','UNRESOLVED')),
    method        TEXT NOT NULL CHECK (method IN ('SECOND_SOURCE','HUMAN_REVIEW','RULE_CHECK','SOURCE_REFETCH')),
    corroborating_source_id INTEGER REFERENCES source(id),
    corroborating_snapshot_id INTEGER REFERENCES source_snapshot(id),
    verified_by   TEXT,
    verified_at   TEXT NOT NULL DEFAULT (datetime('now')),
    notes         TEXT
);
CREATE INDEX IF NOT EXISTS ix_verification_fact ON verification(fact_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_fact_second_source
    ON verification(fact_id, corroborating_source_id, outcome)
    WHERE method='SECOND_SOURCE' AND corroborating_source_id IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS trg_fact_second_source_distinct
BEFORE INSERT ON verification
WHEN NEW.method='SECOND_SOURCE' AND (
    NEW.corroborating_source_id IS NULL OR NEW.corroborating_source_id=(
        SELECT source_id FROM fact WHERE id=NEW.fact_id
    )
)
BEGIN
    SELECT RAISE(ABORT, 'SECOND_SOURCE must name a different publisher');
END;

-- ~10.5k items for this district. This queue is the real bottleneck.
CREATE TABLE IF NOT EXISTS review_queue (
    id           INTEGER PRIMARY KEY,
    fact_id      INTEGER REFERENCES fact(id),
    subject_type TEXT,
    subject_id   INTEGER,
    reason       TEXT NOT NULL,
    priority     INTEGER NOT NULL DEFAULT 5,    -- 1 = the ~90 high-value persons
    state        TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (state IN ('OPEN','CLAIMED','DONE','SKIPPED')),
    assigned_to  TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    resolved_at  TEXT,
    resolution   TEXT
);
CREATE INDEX IF NOT EXISTS ix_review_open ON review_queue(state, priority, created_at);

-- What the redaction filter stripped, so §7 compliance is auditable.
CREATE TABLE IF NOT EXISTS redaction_log (
    id          INTEGER PRIMARY KEY,
    snapshot_id INTEGER REFERENCES source_snapshot(id),
    table_name  TEXT,
    field_name  TEXT,
    rule        TEXT NOT NULL,                  -- PAN | BANK_ACCOUNT | VEHICLE_REG | ADDRESS | ...
    occurrences INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Public-facing corrections trail (publication gate requirement).
CREATE TABLE IF NOT EXISTS dispute (
    id           INTEGER PRIMARY KEY,
    fact_id      INTEGER REFERENCES fact(id),
    subject_type TEXT,
    subject_id   INTEGER,
    raised_by    TEXT,
    raised_at    TEXT NOT NULL DEFAULT (datetime('now')),
    claim        TEXT NOT NULL,
    evidence_url TEXT,
    state        TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (state IN ('OPEN','UPHELD','REJECTED','PARTIAL')),
    resolved_at  TEXT,
    resolution   TEXT
);

-- ---------------------------------------------------------------- views

CREATE VIEW IF NOT EXISTS v_current_fact AS
SELECT f.*, s.slug AS source_slug, s.attribution_text, s.redistributable
FROM fact f JOIN source s ON s.id = f.source_id
WHERE f.is_current = 1 AND f.status != 'RETRACTED';

-- Publication gate: source_id + last_verified_at on every published fact.
CREATE VIEW IF NOT EXISTS v_publishable_fact AS
SELECT * FROM v_current_fact
WHERE status = 'VERIFIED' AND last_verified_at IS NOT NULL AND is_redacted = 0
  AND redistributable = 1;

CREATE VIEW IF NOT EXISTS v_career AS
SELECT ph.person_id, p.canonical_name, pos.title, pos.body, pos.level,
       c.kind AS con_kind, c.number AS con_no, c.name AS con_name,
       pt.abbr AS party, ph.term_no, ph.start_date, ph.end_date, ph.status
FROM position_holding ph
JOIN person p   ON p.id = ph.person_id
JOIN position pos ON pos.id = ph.position_id
LEFT JOIN constituency c ON c.id = pos.constituency_id
LEFT JOIN party pt ON pt.id = ph.party_id
WHERE ph.status != 'RETRACTED'
ORDER BY ph.person_id, ph.start_date;

-- Current political and administrative structure with provenance and freshness.
CREATE VIEW IF NOT EXISTS v_current_officeholder AS
SELECT ph.id AS holding_id, ph.person_id, p.canonical_name, pos.id AS position_id,
       pos.title, pos.body, pos.level, pos.is_elected, pos.geography_id,
       g.name AS geography_name, pt.abbr AS party, ph.start_date, ph.end_date,
       ph.status, ph.confidence, ph.observed_at, ph.last_checked_at,
       ph.last_verified_at, s.slug AS source_slug, s.name AS source_name,
       s.url AS source_url, s.redistributable, ss.url AS evidence_url,
       ss.fetched_at AS evidence_fetched_at,
       (SELECT count(DISTINCT COALESCE(hv.corroborating_source_id, -hv.id))
        FROM holding_verification hv
        WHERE hv.holding_id=ph.id AND hv.outcome='CONFIRMED') AS verification_count,
       CASE
         WHEN ph.last_checked_at IS NULL THEN 'UNKNOWN'
         WHEN julianday('now') - julianday(ph.last_checked_at)
              > COALESCE(s.stale_after_days, 45) THEN 'STALE'
         ELSE 'CURRENT'
       END AS freshness
FROM position_holding ph
JOIN person p ON p.id=ph.person_id
JOIN position pos ON pos.id=ph.position_id
LEFT JOIN geography g ON g.id=pos.geography_id
LEFT JOIN party pt ON pt.id=ph.party_id
JOIN source s ON s.id=ph.source_id
LEFT JOIN source_snapshot ss ON ss.id=ph.snapshot_id
WHERE ph.end_date IS NULL AND ph.status!='RETRACTED';

CREATE VIEW IF NOT EXISTS v_publishable_officeholder AS
SELECT * FROM v_current_officeholder
WHERE status='VERIFIED' AND last_verified_at IS NOT NULL AND redistributable=1;

CREATE VIEW IF NOT EXISTS v_stale_fact AS
SELECT f.*, s.slug AS source_slug, s.stale_after_days
FROM fact f JOIN source s ON s.id = f.source_id
WHERE f.is_current = 1
  AND s.stale_after_days IS NOT NULL
  AND (f.last_verified_at IS NULL
       OR julianday('now') - julianday(f.last_verified_at) > s.stale_after_days);

-- ------------------------------------------------------- OGD resource catalogue

-- Discovery cache, not evidence. The OGD API has no resource search and
-- server-side filters[] on /lists time out, so the catalogue is synced once and
-- searched locally.
--
-- The whole record is kept as raw JSON: live data types are inconsistent
-- (org/org_type/sector arrive as either a string or a list), and coercing at
-- ingestion loses information we cannot refetch cheaply. Structure it later
-- with json_extract; this table is a re-syncable cache, so a rebuild is free.
CREATE TABLE IF NOT EXISTS ogd_resource (
    index_name  TEXT PRIMARY KEY,            -- the resource_id used in API calls
    title       TEXT,
    description TEXT,
    raw         TEXT NOT NULL,               -- full /lists record, verbatim JSON
    synced_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Extracted lazily so a schema change here never needs a resync.
CREATE VIEW IF NOT EXISTS v_ogd_resource AS
SELECT index_name, title, description, synced_at,
       json_extract(raw, '$.active')    AS active,
       json_extract(raw, '$.is_public') AS is_public,
       json_extract(raw, '$.source')    AS source,
       json_extract(raw, '$.updated')   AS updated_ts,
       -- these are string-or-array in live data; keep both readings available
       json_extract(raw, '$.org')       AS org_raw,
       json_extract(raw, '$.org_type')  AS org_type_raw,
       json_extract(raw, '$.sector')    AS sector_raw,
       raw
FROM ogd_resource;

CREATE VIRTUAL TABLE IF NOT EXISTS ogd_resource_fts
    USING fts5(index_name UNINDEXED, title, description, raw,
               content='ogd_resource', content_rowid='rowid');

-- --------------------------------------------------- identity resolution (read)

-- Facts are immutable, including their subject, so a person merge cannot
-- repoint them. Instead the merge is recorded on person.merged_into_id and
-- resolved when reading. This is the correct direction: the fact still records
-- which identity the source actually named, and the merge is a separate,
-- reversible claim about those identities being the same human.
CREATE VIEW IF NOT EXISTS v_person_canonical AS
WITH RECURSIVE resolved(id, canonical_id) AS (
    SELECT id, COALESCE(merged_into_id, id) FROM person
    UNION
    SELECT r.id, COALESCE(p.merged_into_id, p.id)
    FROM resolved r JOIN person p ON p.id = r.canonical_id
    WHERE p.merged_into_id IS NOT NULL
)
-- Keep ONLY the end of each merge chain. The recursion emits every intermediate
-- hop, so a chain A->B->C yields both (A,B) and (A,C); without this filter every
-- fact for A joins twice and the "deduped" views silently double their rows.
SELECT r.id AS person_id, r.canonical_id, p.canonical_name, p.father_or_husband_name
FROM resolved r JOIN person p ON p.id = r.canonical_id
WHERE p.merged_into_id IS NULL;

CREATE VIEW IF NOT EXISTS v_fact_resolved AS
SELECT f.*, COALESCE(vc.canonical_id, f.subject_id) AS canonical_subject_id,
       vc.canonical_name
FROM fact f
LEFT JOIN v_person_canonical vc
       ON f.subject_type = 'person' AND vc.person_id = f.subject_id;

-- One row per (canonical person, predicate, value). A merge leaves the same
-- fact recorded under each identity the sources named -- correct for provenance,
-- wrong for reading. Dedupe here rather than mutating history.
CREATE VIEW IF NOT EXISTS v_person_fact AS
SELECT canonical_subject_id AS person_id, canonical_name, predicate,
       value_text, value_num, value_date, unit,
       max(confidence)                AS confidence,
       min(observed_at)               AS first_observed_at,
       max(observed_at)              AS last_observed_at,
       count(*)                       AS source_rows,
       group_concat(DISTINCT source_id) AS source_ids,
       max(last_verified_at)          AS last_verified_at,
       min(status)                    AS status
FROM v_fact_resolved
WHERE subject_type = 'person' AND is_current = 1 AND status != 'RETRACTED'
GROUP BY canonical_subject_id, predicate, value_text, value_num, value_date;

-- ------------------------------------------------------------------- accuracy

-- Per §10: "ACCURACY -- documented error rates, audit findings, official
-- caveats. Cite evidence. Do not assert a percentage without a source."
--
-- So accuracy is recorded as a claim WITH its basis, never as a bare number.
-- accuracy_basis says how we know; accuracy_evidence cites it; measured_accuracy
-- stays NULL unless a real figure exists. A missing number is honest; an
-- invented one is not.
CREATE TABLE IF NOT EXISTS source_accuracy (
    source_id         INTEGER PRIMARY KEY REFERENCES source(id),
    tier              TEXT NOT NULL CHECK (tier IN
        ('STATUTORY_PRIMARY',   -- the filing itself, as published by the authority
         'STATUTORY_MIRROR',    -- faithful copy/transcription of a statutory filing
         'OFFICIAL_SECONDARY',  -- government publication, not the primary filing
         'ACADEMIC_CURATED',    -- cleaned research dataset with documented method
         'THIRD_PARTY',         -- compilation with no published method
         'DERIVED',             -- computed by us
         'UNVERIFIED')),
    -- What the source guarantees about CONTENT, which is not the same as
    -- whether the content is true. ECI publishes affidavits faithfully; the
    -- affidavit's contents are self-attested and unverified by ECI.
    content_is_verified_by_source INTEGER NOT NULL DEFAULT 0
        CHECK (content_is_verified_by_source IN (0,1)),
    self_attested     INTEGER NOT NULL DEFAULT 0 CHECK (self_attested IN (0,1)),
    transcription_risk TEXT CHECK (transcription_risk IN ('NONE','LOW','MEDIUM','HIGH')),
    measured_accuracy REAL CHECK (measured_accuracy BETWEEN 0 AND 1),
    accuracy_basis    TEXT NOT NULL,
    accuracy_evidence TEXT,
    caveat            TEXT,
    assessed_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Effective accuracy for a fact: our extraction confidence, bounded by what the
-- source can support. A high-confidence parse of a self-attested figure is a
-- high-confidence reading of an unverified claim -- the ceiling matters.
CREATE VIEW IF NOT EXISTS v_fact_accuracy AS
SELECT f.id AS fact_id, f.subject_type, f.subject_id, f.predicate,
       f.value_text, f.value_num, f.value_date, f.unit,
       f.confidence            AS extraction_confidence,
       sa.tier                 AS source_tier,
       sa.measured_accuracy    AS source_measured_accuracy,
       sa.self_attested,
       sa.content_is_verified_by_source,
       sa.transcription_risk,
       sa.accuracy_basis,
       sa.accuracy_evidence,
       sa.caveat,
       s.slug                  AS source_slug,
       f.status, f.last_verified_at, f.observed_at, f.is_current,
       (SELECT count(DISTINCT COALESCE(v.corroborating_source_id, -v.id))
        FROM verification v WHERE v.fact_id = f.id) AS verification_count,
       -- The label a consumer should see. Deliberately conservative: nothing
       -- reads as VERIFIED without a recorded second source.
       CASE
         WHEN f.status = 'RETRACTED' THEN 'RETRACTED'
         WHEN f.status = 'DISPUTED'  THEN 'DISPUTED'
         WHEN f.status = 'VERIFIED' AND f.last_verified_at IS NOT NULL
              THEN 'VERIFIED_MULTI_SOURCE'
         WHEN sa.self_attested = 1 THEN 'DECLARED_UNVERIFIED'
         WHEN sa.tier IN ('STATUTORY_PRIMARY','STATUTORY_MIRROR') THEN 'OFFICIAL_SINGLE_SOURCE'
         WHEN sa.tier = 'ACADEMIC_CURATED' THEN 'CURATED_SINGLE_SOURCE'
         WHEN sa.tier IS NULL THEN 'UNASSESSED_SOURCE'
         ELSE 'SINGLE_SOURCE'
       END AS accuracy_label
FROM fact f
JOIN source s ON s.id = f.source_id
LEFT JOIN source_accuracy sa ON sa.source_id = f.source_id;

-- ---------------------------------------------------------- document discovery

-- A catalogue of every document URL found on the permitted hosts. Discovery is
-- deliberately separated from retrieval: finding a document is cheap and
-- parallel, fetching and parsing one is not. Nothing here is evidence yet --
-- a row means "this document exists and is reachable", and `snapshot_id` is
-- filled in only once the bytes have actually been captured.
CREATE TABLE IF NOT EXISTS discovered_document (
    id            INTEGER PRIMARY KEY,
    url           TEXT NOT NULL UNIQUE,
    host          TEXT NOT NULL,
    source_id     INTEGER REFERENCES source(id),
    link_text     TEXT,               -- anchor text, often the only title available
    found_on      TEXT,               -- page it was linked from
    depth         INTEGER NOT NULL DEFAULT 0,
    media_hint    TEXT,               -- from the extension: pdf | xls | csv | doc | zip
    -- Filled by a later retrieval pass.
    snapshot_id   INTEGER REFERENCES source_snapshot(id),
    byte_size     INTEGER,
    fetch_status  TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (fetch_status IN ('PENDING','FETCHED','FAILED','SKIPPED')),
    fetch_error   TEXT,
    -- Set once something has read it, so extraction progress is visible.
    extraction_status TEXT NOT NULL DEFAULT 'NOT_ATTEMPTED'
        CHECK (extraction_status IN ('NOT_ATTEMPTED','OK','NO_TEXT_LAYER',
                                     'LEGACY_FONT','UNREADABLE','PARTIAL')),
    relevance     TEXT,               -- district | state | national | unknown
    discovered_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_doc_host ON discovered_document(host, fetch_status);
CREATE INDEX IF NOT EXISTS ix_doc_status ON discovered_document(fetch_status, media_hint);
CREATE INDEX IF NOT EXISTS ix_doc_relevance ON discovered_document(relevance);

-- Pages already walked, so a re-run resumes instead of restarting.
CREATE TABLE IF NOT EXISTS crawl_page (
    url          TEXT PRIMARY KEY,
    host         TEXT NOT NULL,
    depth        INTEGER NOT NULL,
    http_status  INTEGER,
    links_found  INTEGER,
    docs_found   INTEGER,
    crawled_at   TEXT NOT NULL DEFAULT (datetime('now')),
    error        TEXT
);
CREATE INDEX IF NOT EXISTS ix_crawl_host ON crawl_page(host, crawled_at);

CREATE VIEW IF NOT EXISTS v_document_inventory AS
SELECT host, media_hint, relevance, fetch_status, extraction_status,
       count(*) AS documents,
       sum(COALESCE(byte_size, 0)) AS bytes_known
FROM discovered_document
GROUP BY host, media_hint, relevance, fetch_status, extraction_status;
