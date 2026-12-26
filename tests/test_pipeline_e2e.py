"""End-to-end PostgreSQL 16 integration tests for the full v1 ingest & reporting pipeline."""

from __future__ import annotations

import os
from dataclasses import replace
from decimal import Decimal

import pytest

from labpipe.pipeline.db import apply_schema
from labpipe.pipeline.ingest import run_ingest_pipeline
from labpipe.synth.generator import generate_synthetic_lab_dataset

DATABASE_URL = os.environ.get("DATABASE_URL")


@pytest.fixture()
def clean_pg():
    if not DATABASE_URL:
        pytest.skip("DATABASE_URL not set (no Postgres available)")

    import psycopg

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS reporting, validated, raw CASCADE;")
        conn.commit()
        apply_schema(conn)
        yield conn


def test_end_to_end_pipeline_and_all_reporting_views(clean_pg):
    """Run synthetic BC drinking-water data through raw -> validated -> reporting views."""
    dataset = generate_synthetic_lab_dataset(seed=20261225, n_samples=36)
    summary = run_ingest_pipeline(clean_pg, dataset)

    # 1. Exact row accounting: zero silently dropped raw rows
    assert summary.staged_rows == len(dataset.raw_rows)
    assert (
        summary.accepted_results + summary.qc_held_results + summary.rejected_to_quarantine
        == summary.staged_rows
    )
    assert summary.ingest_status == "partial"
    assert summary.rejected_to_quarantine == 4
    assert summary.qc_held_results == 12
    assert summary.qc_flagged_results == 8
    assert summary.warning_quarantine_items >= 1
    assert len(summary.file_sha256) == 64

    # 2. Verify both duplicate QC regimes exist in validated.qc_controls
    with clean_pg.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT evaluation_basis
            FROM validated.qc_controls
            WHERE control_type = 'lab_duplicate';
            """
        )
        dup_bases = {row[0] for row in cur.fetchall()}
    assert dup_bases == {"rpd_above_lor", "abs_diff_near_lor"}

    # 3. Verify quarantine view captures all six exercised reason codes
    with clean_pg.cursor() as cur:
        cur.execute("SELECT reason_code, total_items FROM reporting.v_qc_and_quarantine;")
        q_counts = dict(cur.fetchall())
    expected_reasons = {
        "MISSING_REQUIRED_FIELD",
        "INVALID_NUMERIC_VALUE",
        "UNIT_MISMATCH",
        "DUPLICATE_SAMPLE_ANALYTE",
        "QC_HOLD",
        "LOR_ABOVE_GUIDELINE",
    }
    assert expected_reasons.issubset(q_counts.keys())

    # 4. Verify v_compliance_summary FIPPA small-cell suppression (Northern n=3 < 5)
    with clean_pg.cursor() as cur:
        cur.execute(
            """
            SELECT health_region, analyte_code, suppressed_small_cell,
                   total_results, inadequate_lor_count, inconclusive_lor_count
            FROM reporting.v_compliance_summary;
            """
        )
        comp_rows = cur.fetchall()

    northern_rows = [r for r in comp_rows if r[0] == "Northern"]
    assert len(northern_rows) == 6
    assert all(r[2] is True and r[3] is None for r in northern_rows)

    non_northern_rows = [r for r in comp_rows if r[0] != "Northern"]
    assert len(non_northern_rows) > 0
    assert all(r[2] is False and r[3] >= 5 for r in non_northern_rows)

    # At least one Lead regional slice carries the dilution-elevated inconclusive <LOR
    lead_inconclusive = [r for r in non_northern_rows if r[1] == "PB_TOT" and r[5] > 0]
    assert len(lead_inconclusive) == 1

    # 5. Verify v_lab_turnaround_sla covers standard (48h) and rush (24h)
    with clean_pg.cursor() as cur:
        cur.execute(
            """
            SELECT priority, released_samples, median_tat_hours, p90_tat_hours, sla_met_pct
            FROM reporting.v_lab_turnaround_sla
            WHERE matrix = 'drinking_water'
            ORDER BY priority;
            """
        )
        sla_rows = {r[0]: r[1:] for r in cur.fetchall()}
    assert set(sla_rows.keys()) == {"rush", "standard"}
    assert sla_rows["rush"][0] + sla_rows["standard"][0] == 36

    # 6. Verify v_rerun_bottleneck_attribution proves reruns drive longer TAT and SLA breaches
    with clean_pg.cursor() as cur:
        cur.execute(
            """
            SELECT priority, pass_group, median_tat_hours, sla_breach_pct
            FROM reporting.v_rerun_bottleneck_attribution
            WHERE matrix = 'drinking_water';
            """
        )
        attr = {(r[0], r[1]): (r[2], r[3]) for r in cur.fetchall()}

    for priority in ("standard", "rush"):
        fp_tat, fp_breach = attr[(priority, "first_pass")]
        rr_tat, rr_breach = attr[(priority, "rerun")]
        assert rr_tat > fp_tat
        assert rr_breach > fp_breach

    # 7. Verify audit trail recorded full lifecycle
    with clean_pg.cursor() as cur:
        cur.execute("SELECT DISTINCT action FROM validated.audit_log;")
        actions = {r[0] for r in cur.fetchall()}
    assert {"INGEST_STAGED", "QC_EVALUATED", "QUARANTINED", "INGEST_COMPLETED"}.issubset(
        actions
    )


def test_failed_checks_reach_the_results_without_any_typed_in_status(clean_pg):
    """Break every arsenic and lead check in one batch: none of those results may be accepted."""
    dataset = generate_synthetic_lab_dataset(seed=20261225, n_samples=20)
    broken = tuple(
        replace(qc, control=replace(qc.control, measured_value=qc.control.measured_value / 9))
        if qc.batch_code == "BATCH-ICPMS-001" and qc.control.analyte_code in ("AS_TOT", "PB_TOT")
        else qc
        for qc in dataset.qc_controls
    )
    run_ingest_pipeline(clean_pg, replace(dataset, qc_controls=broken))

    with clean_pg.cursor() as cur:
        cur.execute(
            """
            SELECT analyte_code, ARRAY_AGG(DISTINCT qc_outcome), ARRAY_AGG(DISTINCT review_status)
            FROM validated.results JOIN validated.analytical_batches USING (batch_id)
            WHERE batch_code = 'BATCH-ICPMS-001'
            GROUP BY analyte_code;
            """
        )
        by_analyte = {row[0]: row[1:] for row in cur.fetchall()}
        cur.execute(
            "SELECT qc_status FROM validated.analytical_batches WHERE batch_code = 'BATCH-ICPMS-001';"
        )
        status = cur.fetchone()[0]

    assert by_analyte["AS_TOT"] == (["held"], ["pending"])
    assert by_analyte["PB_TOT"] == (["held"], ["pending"])
    assert by_analyte["MN_TOT"] == (["released"], ["accepted"])
    assert status == "conditional"


def test_planted_problems_affect_only_the_results_they_should(clean_pg):
    run_ingest_pipeline(clean_pg, generate_synthetic_lab_dataset(seed=20261225, n_samples=36))
    with clean_pg.cursor() as cur:
        cur.execute(
            """
            SELECT analyte_code, run_position, is_non_detect, result_numeric, qc_outcome
            FROM validated.results JOIN validated.analytical_batches USING (batch_id)
            WHERE batch_code = 'BATCH-ICPMS-002';
            """
        )
        rows = cur.fetchall()

    for analyte, position, non_detect, value, outcome in rows:
        if analyte == "AS_TOT" and position > 14:  # after the last good CCV
            assert outcome == ("released_with_flag" if non_detect else "held")
        elif analyte == "PB_TOT" and not non_detect:  # blank 0.0006, so the cut-off is 0.0030
            assert outcome == ("held" if value < Decimal("0.0030") else "released_with_flag")
        else:
            assert outcome == "released"


def test_database_refuses_to_accept_a_held_result(clean_pg):
    import psycopg

    run_ingest_pipeline(clean_pg, generate_synthetic_lab_dataset(seed=20261225, n_samples=36))
    with pytest.raises(psycopg.errors.CheckViolation), clean_pg.cursor() as cur:
        cur.execute(
            "UPDATE validated.results SET review_status = 'accepted' WHERE qc_outcome = 'held';"
        )
    clean_pg.rollback()
