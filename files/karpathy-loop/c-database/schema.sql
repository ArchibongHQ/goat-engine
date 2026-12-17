-- GOAT AI Karpathy Loop — historical database schema, v1
-- Engine: SQLite (stdlib, zero dependencies; DuckDB not installed on this machine).
-- File: ~/workspace/scratch/karpathy-loop-phase1-2026-12-03/goat_history.db
-- Loader: load_goat_history.py (one idempotent script, canonical paths only).
-- Source: plan §8.6 / Agent C inventory §12 (14-table sketch, adopted).
-- Schema is versioned: schema_migrations records each applied version.
-- Rules enforced in SQL, not just docs:
--   * price_basis on external_matches + trigger trg_no_price_replay_adamgbor
--     (an adamgbor row may only ever carry price_basis='avg_non_closing';
--     closing columns are stored EMPTY for adamgbor by design).
--   * quarantined flag per source row, so a licence decision can quarantine
--     a corpus without rebuilding (D11).
--   * v_replayable_matches exposes only closing-basis rows for price replay.
--   * pick_grades keeps the original scorer grade AND the retrospective
--     halves re-grade side by side (D10); the original is never overwritten.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL,
    note        TEXT
);

CREATE TABLE IF NOT EXISTS fixtures (
    fixture_id      TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    home            TEXT,
    away            TEXT,
    league          TEXT,
    country         TEXT,
    kickoff_wat     TEXT,
    source          TEXT NOT NULL DEFAULT 'bookie_ng',
    is_synthetic    INTEGER NOT NULL DEFAULT 0,
    in_events_json  INTEGER NOT NULL DEFAULT 0,
    board_version   TEXT,
    early_pass      INTEGER NOT NULL DEFAULT 0,
    source_file     TEXT,
    source_sha256   TEXT,
    PRIMARY KEY (fixture_id, run_date)
);

CREATE TABLE IF NOT EXISTS offered_odds (
    fixture_id      TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    market_id       TEXT,
    market_name     TEXT,
    market_group    TEXT,
    specifier       TEXT NOT NULL DEFAULT '',
    outcome         TEXT NOT NULL,
    odds_acquired   REAL,
    market_status   INTEGER,
    acquired_at     TEXT,
    source_file     TEXT,
    source_sha256   TEXT,
    PRIMARY KEY (fixture_id, run_date, market_id, market_name, outcome)
);

CREATE TABLE IF NOT EXISTS verdicts (
    fixture_id          TEXT NOT NULL,
    run_date            TEXT NOT NULL,
    board_version       TEXT NOT NULL,
    board_status        TEXT,
    verdict             TEXT,
    market              TEXT,
    market_family       TEXT,
    market_family_derived INTEGER NOT NULL DEFAULT 0,
    market_id           TEXT,
    specifier           TEXT,
    outcome             TEXT,
    odds                REAL,
    confidence          REAL,
    implied_prob        REAL,
    raw_prob            REAL,
    raw_edge            REAL,
    value_edge          REAL,
    combined_score      REAL,
    score_breakdown     TEXT,
    p_win               REAL,
    p_draw              REAL,
    pivoted             INTEGER,
    thin_data           INTEGER,
    evaluated_families  TEXT,
    rationale           TEXT,
    schema_version      TEXT,
    goal_verifier       TEXT,
    flag_for_review     INTEGER,
    early_pass_done     INTEGER,
    book_as             TEXT,
    source_file         TEXT,
    source_sha256       TEXT,
    PRIMARY KEY (fixture_id, run_date, board_version)
);

CREATE TABLE IF NOT EXISTS slips (
    slip_name       TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    slip_set        TEXT NOT NULL DEFAULT 'main',
    code            TEXT NOT NULL DEFAULT '',
    code_empty      INTEGER NOT NULL DEFAULT 0,
    code_missing    INTEGER NOT NULL DEFAULT 0,
    combined_odds   REAL,
    booking_journal TEXT,
    source_file     TEXT,
    PRIMARY KEY (slip_name, run_date, slip_set)
);

CREATE TABLE IF NOT EXISTS slip_legs (
    slip_name       TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    slip_set        TEXT NOT NULL DEFAULT 'main',
    leg_index       INTEGER NOT NULL,
    fixture_id      TEXT,
    market          TEXT,
    market_family   TEXT,
    outcome         TEXT,
    odds_at_booking REAL,
    grade           TEXT,
    profit_units    REAL,
    source_file     TEXT,
    PRIMARY KEY (slip_name, run_date, slip_set, leg_index)
);

CREATE TABLE IF NOT EXISTS results (
    fixture_id      TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    source          TEXT,
    second_source   TEXT,
    fetched_at      TEXT,
    ft_home         INTEGER,
    ft_away         INTEGER,
    ht_home         INTEGER,
    ht_away         INTEGER,
    status          TEXT NOT NULL DEFAULT 'resolved',
    missing_reason  TEXT,
    stats_json      TEXT,
    source_file     TEXT,
    PRIMARY KEY (fixture_id, run_date)
);

CREATE TABLE IF NOT EXISTS pick_grades (
    fixture_id              TEXT NOT NULL,
    run_date                TEXT NOT NULL,
    board_version           TEXT NOT NULL,
    market                  TEXT,
    market_family           TEXT,
    outcome                 TEXT,
    odds                    REAL,
    confidence              REAL,
    grade                   TEXT,
    grade_word              TEXT,
    profit_units            REAL,
    profit_fraction         REAL,
    result_txt              TEXT,
    ht_result_txt           TEXT,
    not_gradeable_reason    TEXT,
    grade_retrospective     TEXT,
    retrospective_profit_units REAL,
    retrospective_rule      TEXT,
    retrospective_verified  INTEGER,
    clv_json                TEXT,
    sharp_clv_json          TEXT,
    source_file             TEXT,
    PRIMARY KEY (fixture_id, run_date, board_version)
);

CREATE TABLE IF NOT EXISTS outcome_rows (
    fixture_id      TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    candidate       TEXT NOT NULL,
    picked          INTEGER NOT NULL DEFAULT 0,
    market_family   TEXT,
    market          TEXT,
    outcome         TEXT,
    odds            REAL,
    result_txt      TEXT,
    grade           TEXT,
    profit_units    REAL,
    source_file     TEXT,
    PRIMARY KEY (fixture_id, run_date, candidate)
);

CREATE TABLE IF NOT EXISTS closing_prices (
    fixture_id      TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    market          TEXT,
    market_family   TEXT,
    market_id       TEXT,
    specifier       TEXT NOT NULL DEFAULT '',
    outcome         TEXT NOT NULL,
    close_odds      REAL,
    odds_taken      REAL,
    close_source    TEXT NOT NULL,
    seen_at         TEXT,
    kickoff_utc     TEXT,
    usable          INTEGER,
    usable_why      TEXT,
    clv_log         REAL,
    clv_pct         REAL,
    source_file     TEXT,
    PRIMARY KEY (fixture_id, run_date, close_source, market, market_id, specifier, outcome)
);

CREATE TABLE IF NOT EXISTS enrichment_features (
    fixture_id      TEXT NOT NULL,
    run_date        TEXT NOT NULL,
    section         TEXT NOT NULL,
    feature_json    TEXT,
    sources_used_json TEXT,
    retrieved_at    TEXT,
    source_file     TEXT,
    PRIMARY KEY (fixture_id, run_date, section)
);

CREATE TABLE IF NOT EXISTS external_matches (
    match_id        TEXT NOT NULL,
    source          TEXT NOT NULL,
    season          TEXT,
    division        TEXT,
    match_date      TEXT,
    home            TEXT,
    away            TEXT,
    ft_home         INTEGER,
    ft_away         INTEGER,
    ht_home         INTEGER,
    ht_away         INTEGER,
    ftr             TEXT,
    stats_json      TEXT,
    odds_json       TEXT,
    price_basis     TEXT NOT NULL,
    licence         TEXT,
    provenance      TEXT,
    quarantined     INTEGER NOT NULL DEFAULT 0,
    source_file     TEXT,
    PRIMARY KEY (match_id, source)
);

CREATE TABLE IF NOT EXISTS external_prices (
    match_id        TEXT NOT NULL,
    source          TEXT NOT NULL DEFAULT 'archangel',
    bookmaker       TEXT,
    price_ts        TEXT,
    market          TEXT,
    line            TEXT,
    odds            REAL,
    settlement_label TEXT,
    PRIMARY KEY (match_id, source, bookmaker, price_ts, market, line)
);

CREATE TABLE IF NOT EXISTS calibration_daily (
    run_date            TEXT PRIMARY KEY,
    board               TEXT,
    fixtures            INTEGER,
    picks_selections    INTEGER,
    picks_graded        INTEGER,
    picks_win           INTEGER,
    picks_loss          INTEGER,
    picks_push          INTEGER,
    picks_not_gradeable INTEGER,
    hit_rate            REAL,
    profit_units        REAL,
    roi                 REAL,
    roi_t_stat          REAL,
    brier_model         REAL,
    brier_market        REAL,
    brier_skill         REAL,
    logloss_model       REAL,
    logloss_market      REAL,
    clv_mean_log        REAL,
    clv_n               INTEGER,
    clv_coverage        REAL,
    sharp_clv_mean_pct  REAL,
    sharp_clv_n         INTEGER,
    sharp_clv_coverage  REAL,
    health_check_exit   TEXT,
    by_band_json        TEXT,
    by_family_json      TEXT,
    slips_won_json      TEXT,
    raw_json            TEXT,
    source_file         TEXT
);

CREATE TABLE IF NOT EXISTS gate_decisions (
    review_date     TEXT PRIMARY KEY,
    accept          INTEGER,
    n               INTEGER,
    delta           REAL,
    ci_lower        REAL,
    ci_upper        REAL,
    reason          TEXT,
    recommendation  TEXT,
    baseline_rps    REAL,
    candidate_rps   REAL,
    raw_json        TEXT,
    source_file     TEXT
);

CREATE TABLE IF NOT EXISTS golden_master (
    master_version      TEXT PRIMARY KEY,
    board_hash          TEXT,
    pinned_board        TEXT,
    manifest_sha256     TEXT,
    status              TEXT,
    validate_exit       INTEGER,
    validate_summary    TEXT,
    verify_exit         INTEGER,
    verify_result       TEXT,
    verify_summary_json TEXT,
    corpus_path         TEXT,
    corpus_bytes        INTEGER,
    frozen_at           TEXT,
    source_file         TEXT
);

CREATE TABLE IF NOT EXISTS ingest_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    loaded_at       TEXT NOT NULL,
    source          TEXT NOT NULL,
    run_date        TEXT,
    table_name      TEXT,
    rows_loaded     INTEGER NOT NULL DEFAULT 0,
    rows_dropped    INTEGER NOT NULL DEFAULT 0,
    drop_reasons_json TEXT,
    source_file     TEXT,
    source_sha256   TEXT,
    note            TEXT
);

-- Incremental refresh state (17 Dec 2026): one row per loader section
-- (a run day, a backfill date, an external source) holding the input
-- fingerprint at its last committed load. A section whose inputs are
-- unchanged is skipped, so a killed run resumes where it stopped
-- instead of redoing every day and lake. Written in the same
-- transaction as the section's data: a failed section records nothing.
CREATE TABLE IF NOT EXISTS loader_state (
    section       TEXT PRIMARY KEY,
    fingerprint   TEXT NOT NULL,
    completed_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_calls (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at         TEXT,
    provider            TEXT NOT NULL,
    endpoint            TEXT,
    kind                TEXT,
    run_date            TEXT,
    event_id            TEXT,
    fixture_id          TEXT,
    quota_cost          INTEGER NOT NULL DEFAULT 0,
    quota_consuming     INTEGER NOT NULL DEFAULT 0,
    status              TEXT,
    http_status         INTEGER,
    note                TEXT,
    calls_remaining_after INTEGER,
    source_file         TEXT
);

-- Price-basis enforcement: an adamgbor row may ONLY carry avg_non_closing.
-- Any loader bug that tries to stamp a closing basis onto adamgbor fails loudly.
CREATE TRIGGER IF NOT EXISTS trg_no_price_replay_adamgbor
BEFORE INSERT ON external_matches
WHEN NEW.source = 'adamgbor' AND NEW.price_basis <> 'avg_non_closing'
BEGIN
    SELECT RAISE(ABORT, 'adamgbor rows must carry price_basis=avg_non_closing (no price replay)');
END;

CREATE TRIGGER IF NOT EXISTS trg_no_price_replay_adamgbor_upd
BEFORE UPDATE OF price_basis, source ON external_matches
WHEN NEW.source = 'adamgbor' AND NEW.price_basis <> 'avg_non_closing'
BEGIN
    SELECT RAISE(ABORT, 'adamgbor rows must carry price_basis=avg_non_closing (no price replay)');
END;

-- Only closing-basis, non-quarantined rows are replayable as prices.
CREATE VIEW IF NOT EXISTS v_replayable_matches AS
SELECT * FROM external_matches
WHERE price_basis IN ('closing_avg', 'closing_b365', 'pinnacle_close')
  AND quarantined = 0;

-- Rows a naive price query would wrongly include (non-closing or no prices).
CREATE VIEW IF NOT EXISTS v_price_replay_blocked AS
SELECT match_id, source, price_basis, licence, quarantined
FROM external_matches
WHERE price_basis NOT IN ('closing_avg', 'closing_b365', 'pinnacle_close')
   OR quarantined = 1;

-- Per-pick CLV coverage (joins pick grades to closing prices).
CREATE VIEW IF NOT EXISTS v_pick_clv_coverage AS
SELECT pg.run_date, pg.fixture_id, pg.market_family, pg.grade,
       CASE WHEN cp.fixture_id IS NOT NULL THEN 1 ELSE 0 END AS has_closing_price
FROM pick_grades pg
LEFT JOIN (SELECT DISTINCT fixture_id, run_date FROM closing_prices) cp
  ON cp.fixture_id = pg.fixture_id AND cp.run_date = pg.run_date;

CREATE INDEX IF NOT EXISTS idx_verdicts_day ON verdicts(run_date, board_version);
CREATE INDEX IF NOT EXISTS idx_offered_day ON offered_odds(run_date, fixture_id);
CREATE INDEX IF NOT EXISTS idx_grades_day ON pick_grades(run_date, board_version);
CREATE INDEX IF NOT EXISTS idx_ext_src_basis ON external_matches(source, price_basis);
CREATE INDEX IF NOT EXISTS idx_ext_date ON external_matches(match_date);
