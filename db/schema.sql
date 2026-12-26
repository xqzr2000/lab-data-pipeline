-- ============================================================================
-- lab-data-pipeline · PostgreSQL 16 schema
-- Three-layer public-health & analytical-lab governance architecture:
--   1. raw        : immutable ingest lineage and unmodified staged rows
--   2. validated  : normalized LIMS entities, QC controls, quarantine queue,
--                   regulatory guidelines, and immutable audit log
--   3. reporting  : BI-ready Decision Support SQL views (compliance with
--                   small-cell suppression, QC/quarantine backlogs, lab
--                   turnaround time & SLA compliance, rerun bottlenecks)
--
-- Privacy boundary: designed strictly for public open data + synthetic QC.
-- No proprietary schemas, personal identifiers, or private clinical data.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS validated;
CREATE SCHEMA IF NOT EXISTS reporting;

-- ----------------------------------------------------------------------------
-- 1. RAW SCHEMA (immutable landing & lineage)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS raw.ingest_batches (
    ingest_id      BIGSERIAL PRIMARY KEY,
    source_name    TEXT NOT NULL,
    source_license TEXT NOT NULL,
    source_url     TEXT,
    file_sha256    TEXT NOT NULL CHECK (char_length(file_sha256) = 64),
    rule_version   TEXT NOT NULL,
    ingested_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    row_count      INTEGER NOT NULL DEFAULT 0 CHECK (row_count >= 0),
    status         TEXT NOT NULL DEFAULT 'staged'
                   CHECK (status IN ('staged', 'loaded', 'partial', 'failed'))
);

CREATE TABLE IF NOT EXISTS raw.incoming_results (
    raw_row_id       BIGSERIAL PRIMARY KEY,
    ingest_id        BIGINT NOT NULL REFERENCES raw.ingest_batches(ingest_id) ON DELETE CASCADE,
    source_row_num   INTEGER NOT NULL CHECK (source_row_num > 0),
    station_code     TEXT,
    sample_code      TEXT,
    matrix           TEXT,
    analyte_raw      TEXT,
    result_raw       TEXT,
    qualifier_raw    TEXT,
    lor_raw          TEXT,
    unit_raw         TEXT,
    collected_at_raw TEXT,
    method_raw       TEXT,
    payload          JSONB NOT NULL DEFAULT '{}'::jsonb,
    staged_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ingest_id, source_row_num)
);

-- ----------------------------------------------------------------------------
-- 2. VALIDATED SCHEMA (normalized LIMS, QC, quarantine & audit trail)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS validated.guidelines (
    guideline_id    BIGSERIAL PRIMARY KEY,
    guideline_set   TEXT NOT NULL,
    analyte_code    TEXT NOT NULL,
    analyte_name    TEXT NOT NULL,
    matrix          TEXT NOT NULL,
    limit_type      TEXT NOT NULL
                    CHECK (limit_type IN ('MAC', 'AO', 'OG', 'REGULATORY_MAX', 'REGULATORY_MIN')),
    threshold_value NUMERIC(18, 6) NOT NULL CHECK (threshold_value >= 0),
    unit            TEXT NOT NULL,
    effective_date  DATE NOT NULL,
    source_citation TEXT NOT NULL,
    UNIQUE (guideline_set, analyte_code, matrix, limit_type, effective_date)
);

-- qc_status is worked out from qc_controls after loading, never supplied:
-- pass = no failed check, conditional = some results usable, fail = none usable.
CREATE TABLE IF NOT EXISTS validated.analytical_batches (
    batch_id         BIGSERIAL PRIMARY KEY,
    batch_code       TEXT NOT NULL UNIQUE,
    instrument_type  TEXT NOT NULL
                     CHECK (instrument_type IN (
                         'ICP-MS', 'ICP-OES', 'GC-MS', 'GC-MS/MS',
                         'LC-MS/MS', 'ION-CHROMATOGRAPHY', 'TURBIDIMETER',
                         'MICROBIOLOGY', 'OTHER'
                     )),
    method_code      TEXT NOT NULL,
    analyst_role     TEXT NOT NULL,
    run_started_at   TIMESTAMPTZ NOT NULL,
    run_completed_at TIMESTAMPTZ,
    qc_status        TEXT NOT NULL DEFAULT 'pending'
                     CHECK (qc_status IN ('pending', 'pass', 'fail', 'conditional')),
    qc_notes         TEXT,
    CHECK (run_completed_at IS NULL OR run_completed_at >= run_started_at)
);

-- received_at and sla_hours are NULL for public monitoring data, which doesn't
-- publish lab turnaround. Such samples never reach the turnaround views.
CREATE TABLE IF NOT EXISTS validated.samples (
    sample_id     BIGSERIAL PRIMARY KEY,
    sample_code   TEXT NOT NULL UNIQUE,
    station_code  TEXT NOT NULL,
    health_region TEXT NOT NULL,
    matrix        TEXT NOT NULL
                  CHECK (matrix IN (
                      'drinking_water', 'surface_water', 'groundwater',
                      'wastewater', 'soil', 'food', 'other'
                  )),
    priority      TEXT NOT NULL DEFAULT 'standard'
                  CHECK (priority IN ('standard', 'rush', 'stat')),
    sla_hours     NUMERIC(8, 2) CHECK (sla_hours > 0),
    collected_at  TIMESTAMPTZ NOT NULL,
    received_at   TIMESTAMPTZ,
    analyzed_at   TIMESTAMPTZ,
    reviewed_at   TIMESTAMPTZ,
    released_at   TIMESTAMPTZ,
    rerun_count   INTEGER NOT NULL DEFAULT 0 CHECK (rerun_count >= 0),
    CHECK (received_at >= collected_at),
    CHECK (analyzed_at IS NULL OR (received_at IS NOT NULL AND analyzed_at >= received_at)),
    CHECK (released_at IS NULL OR sla_hours IS NOT NULL),
    CHECK (reviewed_at IS NULL OR (analyzed_at IS NOT NULL AND reviewed_at >= analyzed_at)),
    CHECK (released_at IS NULL OR (reviewed_at IS NOT NULL AND released_at >= reviewed_at))
);

CREATE TABLE IF NOT EXISTS validated.qc_controls (
    qc_id            BIGSERIAL PRIMARY KEY,
    batch_id         BIGINT NOT NULL
                     REFERENCES validated.analytical_batches(batch_id) ON DELETE CASCADE,
    control_type     TEXT NOT NULL
                     CHECK (control_type IN (
                         'blank', 'icv', 'ccv', 'lcs', 'ms', 'msd',
                         'lab_duplicate', 'surrogate', 'crm'
                     )),
    analyte_code     TEXT NOT NULL,
    run_position     INTEGER CHECK (run_position > 0),
    parent_sample_code TEXT,
    expected_value   NUMERIC(18, 6),
    measured_value   NUMERIC(18, 6) NOT NULL,
    duplicate_value  NUMERIC(18, 6),
    lor_value        NUMERIC(18, 6) NOT NULL CHECK (lor_value > 0),
    unit             TEXT NOT NULL,
    recovery_pct     NUMERIC(8, 2),
    rpd_pct          NUMERIC(8, 2),
    evaluation_basis TEXT NOT NULL
                     CHECK (evaluation_basis IN (
                         'blank_vs_lor', 'recovery_window',
                         'rpd_above_lor', 'abs_diff_near_lor'
                     )),
    passed           BOOLEAN NOT NULL,
    recorded_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (control_type NOT IN ('icv', 'ccv') OR run_position IS NOT NULL)
);

-- Censored (<LOR) results enforce result_numeric IS NULL so downstream SQL
-- aggregations cannot silently average a detection limit as a measured value.
-- Three-valued exceeds_guideline: TRUE = exceedance, FALSE = compliant,
-- NULL = inconclusive (e.g., <LOR when reported_lor exceeds the guideline), or
-- no guideline applies (guideline_id IS NULL).
-- qc_outcome is what the batch's own checks say about this one result; qc_pass is
-- derived from it. Both are NULL when the source supplies no batch QC: NULL means
-- "not supplied", never "passed".
CREATE TABLE IF NOT EXISTS validated.results (
    result_id         BIGSERIAL PRIMARY KEY,
    sample_id         BIGINT NOT NULL REFERENCES validated.samples(sample_id) ON DELETE CASCADE,
    batch_id          BIGINT REFERENCES validated.analytical_batches(batch_id),
    ingest_id         BIGINT NOT NULL REFERENCES raw.ingest_batches(ingest_id),
    raw_row_id        BIGINT REFERENCES raw.incoming_results(raw_row_id),
    guideline_id      BIGINT REFERENCES validated.guidelines(guideline_id),
    analyte_code      TEXT NOT NULL,
    analyte_name      TEXT NOT NULL,
    result_numeric    NUMERIC(18, 6),
    is_non_detect     BOOLEAN NOT NULL DEFAULT FALSE,
    reported_lor      NUMERIC(18, 6) NOT NULL CHECK (reported_lor > 0),
    required_lor      NUMERIC(18, 6) CHECK (required_lor IS NULL OR required_lor > 0),
    unit              TEXT NOT NULL,
    dilution_factor   NUMERIC(10, 3) NOT NULL DEFAULT 1.0 CHECK (dilution_factor >= 1.0),
    qualifier_code    TEXT,
    lor_adequate      BOOLEAN NOT NULL,
    exceeds_guideline BOOLEAN,
    run_position      INTEGER CHECK (run_position > 0),
    qc_outcome        TEXT CHECK (qc_outcome IN ('released', 'released_with_flag', 'held')),
    qc_reason         TEXT,
    qc_pass           BOOLEAN GENERATED ALWAYS AS (qc_outcome <> 'held') STORED,
    review_status     TEXT NOT NULL DEFAULT 'pending'
                      CHECK (review_status IN (
                          'pending', 'accepted', 'rejected',
                          'rerun_requested', 'dilute_requested'
                      )),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((batch_id IS NULL) = (qc_outcome IS NULL)),
    CHECK (qc_outcome IS NULL OR (qc_outcome = 'released') = (qc_reason IS NULL)),
    CHECK (qc_outcome IS DISTINCT FROM 'held' OR review_status <> 'accepted'),
    CHECK (
        (is_non_detect = TRUE AND result_numeric IS NULL)
        OR (is_non_detect = FALSE AND result_numeric IS NOT NULL AND result_numeric >= 0)
    )
);

CREATE TABLE IF NOT EXISTS validated.quarantine_queue (
    quarantine_id   BIGSERIAL PRIMARY KEY,
    ingest_id       BIGINT NOT NULL REFERENCES raw.ingest_batches(ingest_id) ON DELETE CASCADE,
    raw_row_id      BIGINT REFERENCES raw.incoming_results(raw_row_id),
    sample_code     TEXT,
    analyte_raw     TEXT,
    reason_code     TEXT NOT NULL
                    CHECK (reason_code IN (
                        'MISSING_REQUIRED_FIELD',
                        'INVALID_NUMERIC_VALUE',
                        'UNIT_MISMATCH',
                        'TIMESTAMP_ORDER_ERROR',
                        'DUPLICATE_SAMPLE_ANALYTE',
                        'QC_HOLD',
                        'LOR_ABOVE_GUIDELINE',
                        'TRANSCRIPTION_MISMATCH'
                    )),
    reason_detail   TEXT NOT NULL,
    severity        TEXT NOT NULL CHECK (severity IN ('warning', 'error', 'critical')),
    status          TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'under_review', 'resolved', 'rejected')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ,
    resolution_note TEXT,
    CHECK (resolved_at IS NULL OR resolved_at >= created_at)
);

CREATE TABLE IF NOT EXISTS validated.audit_log (
    audit_id     BIGSERIAL PRIMARY KEY,
    entity_type  TEXT NOT NULL
                 CHECK (entity_type IN (
                     'ingest_batch', 'analytical_batch', 'sample', 'result', 'quarantine_item'
                 )),
    entity_id    BIGINT NOT NULL,
    action       TEXT NOT NULL,
    actor_role   TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    reason       TEXT,
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Operational & reporting indexes
CREATE INDEX IF NOT EXISTS idx_incoming_results_ingest
    ON raw.incoming_results (ingest_id);
CREATE INDEX IF NOT EXISTS idx_samples_matrix_priority
    ON validated.samples (matrix, priority);
CREATE INDEX IF NOT EXISTS idx_results_sample
    ON validated.results (sample_id);
CREATE INDEX IF NOT EXISTS idx_results_analyte_guideline
    ON validated.results (analyte_code, guideline_id);
CREATE INDEX IF NOT EXISTS idx_qc_controls_batch
    ON validated.qc_controls (batch_id, control_type);
CREATE INDEX IF NOT EXISTS idx_quarantine_status_reason
    ON validated.quarantine_queue (status, reason_code);
CREATE INDEX IF NOT EXISTS idx_audit_entity
    ON validated.audit_log (entity_type, entity_id);

-- ----------------------------------------------------------------------------
-- 3. REPORTING SCHEMA (BI-ready Decision Support SQL views)
-- ----------------------------------------------------------------------------

-- 3.1 Compliance summary with LOR adequacy and FIPPA-style small-cell
-- suppression (counts < 5 are suppressed to NULL with an explicit flag).
CREATE OR REPLACE VIEW reporting.v_compliance_summary AS
WITH base AS (
    SELECT
        s.health_region,
        s.matrix,
        r.analyte_code,
        r.analyte_name,
        g.guideline_set,
        g.limit_type,
        g.threshold_value,
        g.unit,
        COUNT(*)::INTEGER AS raw_count,
        COUNT(*) FILTER (WHERE r.is_non_detect)::INTEGER AS raw_non_detect_count,
        COUNT(*) FILTER (WHERE NOT r.lor_adequate)::INTEGER AS raw_inadequate_lor_count,
        COUNT(*) FILTER (WHERE r.exceeds_guideline IS TRUE)::INTEGER AS raw_exceedance_count,
        COUNT(*) FILTER (
            WHERE r.exceeds_guideline IS NULL AND r.guideline_id IS NOT NULL
        )::INTEGER AS raw_inconclusive_count,
        COUNT(*) FILTER (WHERE r.qc_pass IS NULL)::INTEGER AS raw_qc_not_supplied_count,
        COUNT(*) FILTER (WHERE r.exceeds_guideline IS NOT NULL)::INTEGER AS raw_evaluable_count
    FROM validated.results r
    JOIN validated.samples s ON s.sample_id = r.sample_id
    LEFT JOIN validated.guidelines g ON g.guideline_id = r.guideline_id
    WHERE r.review_status = 'accepted'
      AND r.qc_pass IS DISTINCT FROM FALSE
    GROUP BY
        s.health_region,
        s.matrix,
        r.analyte_code,
        r.analyte_name,
        g.guideline_set,
        g.limit_type,
        g.threshold_value,
        g.unit
)
SELECT
    health_region,
    matrix,
    analyte_code,
    analyte_name,
    guideline_set,
    limit_type,
    threshold_value,
    unit,
    (raw_count < 5) AS suppressed_small_cell,
    CASE WHEN raw_count < 5 THEN NULL ELSE raw_count END AS total_results,
    CASE WHEN raw_count < 5 THEN NULL ELSE raw_non_detect_count END AS non_detect_count,
    CASE WHEN raw_count < 5 THEN NULL ELSE raw_inadequate_lor_count END AS inadequate_lor_count,
    CASE WHEN raw_count < 5 THEN NULL ELSE raw_exceedance_count END AS exceedance_count,
    CASE WHEN raw_count < 5 THEN NULL ELSE raw_inconclusive_count END AS inconclusive_lor_count,
    CASE
        WHEN raw_count < 5 OR raw_evaluable_count = 0 THEN NULL
        ELSE ROUND((100.0 * raw_exceedance_count / raw_evaluable_count)::NUMERIC, 2)
    END AS exceedance_rate_pct,
    CASE WHEN raw_count < 5 THEN NULL ELSE raw_qc_not_supplied_count END AS qc_not_supplied_count
FROM base;

-- 3.2 Quarantine & data-quality exception backlog by reason and severity.
CREATE OR REPLACE VIEW reporting.v_qc_and_quarantine AS
SELECT
    reason_code,
    severity,
    COUNT(*)::INTEGER AS total_items,
    COUNT(*) FILTER (WHERE status = 'open')::INTEGER AS open_items,
    COUNT(*) FILTER (WHERE status = 'under_review')::INTEGER AS under_review_items,
    COUNT(*) FILTER (WHERE status = 'resolved')::INTEGER AS resolved_items,
    COUNT(*) FILTER (WHERE status = 'rejected')::INTEGER AS rejected_items,
    ROUND(
        (PERCENTILE_CONT(0.5) WITHIN GROUP (
            ORDER BY EXTRACT(EPOCH FROM (resolved_at - created_at)) / 3600.0
        ) FILTER (WHERE resolved_at IS NOT NULL))::NUMERIC,
        2
    ) AS median_resolution_hours
FROM validated.quarantine_queue
GROUP BY reason_code, severity;

-- 3.3 Lab operational Turnaround Time (TAT) & SLA compliance by matrix/priority.
-- Splits total TAT (received -> released) into analytical, review-wait, and
-- release-lag stages so operations leads can locate bottlenecks directly.
CREATE OR REPLACE VIEW reporting.v_lab_turnaround_sla AS
WITH durations AS (
    SELECT
        matrix,
        priority,
        sla_hours,
        rerun_count,
        EXTRACT(EPOCH FROM (released_at - received_at)) / 3600.0 AS tat_hours,
        EXTRACT(EPOCH FROM (analyzed_at - received_at)) / 3600.0 AS analytical_hours,
        EXTRACT(EPOCH FROM (reviewed_at - analyzed_at)) / 3600.0 AS review_wait_hours,
        EXTRACT(EPOCH FROM (released_at - reviewed_at)) / 3600.0 AS release_lag_hours
    FROM validated.samples
    WHERE released_at IS NOT NULL
)
SELECT
    matrix,
    priority,
    sla_hours,
    COUNT(*)::INTEGER AS released_samples,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY tat_hours))::NUMERIC, 2)
        AS median_tat_hours,
    ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY tat_hours))::NUMERIC, 2)
        AS p90_tat_hours,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY analytical_hours))::NUMERIC, 2)
        AS median_analytical_hours,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY review_wait_hours))::NUMERIC, 2)
        AS median_review_wait_hours,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY release_lag_hours))::NUMERIC, 2)
        AS median_release_lag_hours,
    COUNT(*) FILTER (WHERE tat_hours <= sla_hours)::INTEGER AS sla_met_count,
    ROUND((100.0 * COUNT(*) FILTER (WHERE tat_hours <= sla_hours) / COUNT(*))::NUMERIC, 2)
        AS sla_met_pct,
    COUNT(*) FILTER (WHERE rerun_count > 0)::INTEGER AS rerun_sample_count,
    ROUND((100.0 * COUNT(*) FILTER (WHERE rerun_count > 0) / COUNT(*))::NUMERIC, 2)
        AS rerun_rate_pct
FROM durations
GROUP BY matrix, priority, sla_hours;

-- 3.4 Rerun bottleneck attribution: compares first-pass vs. rerun samples.
CREATE OR REPLACE VIEW reporting.v_rerun_bottleneck_attribution AS
WITH durations AS (
    SELECT
        matrix,
        priority,
        CASE WHEN rerun_count = 0 THEN 'first_pass' ELSE 'rerun' END AS pass_group,
        sla_hours,
        rerun_count,
        EXTRACT(EPOCH FROM (released_at - received_at)) / 3600.0 AS tat_hours
    FROM validated.samples
    WHERE released_at IS NOT NULL
)
SELECT
    matrix,
    priority,
    pass_group,
    COUNT(*)::INTEGER AS sample_count,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY tat_hours))::NUMERIC, 2)
        AS median_tat_hours,
    ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY tat_hours))::NUMERIC, 2)
        AS p90_tat_hours,
    COUNT(*) FILTER (WHERE tat_hours > sla_hours)::INTEGER AS sla_breach_count,
    ROUND((100.0 * COUNT(*) FILTER (WHERE tat_hours > sla_hours) / COUNT(*))::NUMERIC, 2)
        AS sla_breach_pct,
    ROUND(AVG(rerun_count)::NUMERIC, 2) AS avg_reruns
FROM durations
GROUP BY matrix, priority, pass_group;

-- 3.5 Batch QC: what each batch's checks found and what happened to its results.
CREATE OR REPLACE VIEW reporting.v_batch_qc AS
WITH controls AS (
    SELECT
        batch_id,
        COUNT(*)::INTEGER AS checks_run,
        COUNT(*) FILTER (WHERE NOT passed)::INTEGER AS checks_failed,
        STRING_AGG(
            DISTINCT analyte_code || ' ' || UPPER(control_type), ', '
        ) FILTER (WHERE NOT passed) AS failed_checks
    FROM validated.qc_controls
    GROUP BY batch_id
),
outcomes AS (
    SELECT
        batch_id,
        COUNT(*) FILTER (WHERE qc_outcome = 'released')::INTEGER AS results_released,
        COUNT(*) FILTER (WHERE qc_outcome = 'released_with_flag')::INTEGER AS results_flagged,
        COUNT(*) FILTER (WHERE qc_outcome = 'held')::INTEGER AS results_held
    FROM validated.results
    WHERE batch_id IS NOT NULL
    GROUP BY batch_id
)
SELECT
    b.batch_code,
    b.instrument_type,
    b.qc_status,
    COALESCE(c.checks_run, 0) AS checks_run,
    COALESCE(c.checks_failed, 0) AS checks_failed,
    c.failed_checks,
    COALESCE(o.results_released, 0) AS results_released,
    COALESCE(o.results_flagged, 0) AS results_flagged,
    COALESCE(o.results_held, 0) AS results_held
FROM validated.analytical_batches b
LEFT JOIN controls c USING (batch_id)
LEFT JOIN outcomes o USING (batch_id);
