"""PostgreSQL schema, constraint, and Decision Support SQL view tests."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from labpipe.pipeline.db import apply_schema, load_schema_sql

DATABASE_URL = os.environ.get("DATABASE_URL")


def test_schema_sql_is_non_empty_and_declares_three_layers():
    """Offline check: db/schema.sql declares raw, validated, and reporting layers."""
    ddl = load_schema_sql()
    assert "CREATE SCHEMA IF NOT EXISTS raw;" in ddl
    assert "CREATE SCHEMA IF NOT EXISTS validated;" in ddl
    assert "CREATE SCHEMA IF NOT EXISTS reporting;" in ddl
    for view_name in (
        "reporting.v_compliance_summary",
        "reporting.v_qc_and_quarantine",
        "reporting.v_lab_turnaround_sla",
        "reporting.v_rerun_bottleneck_attribution",
        "reporting.v_batch_qc",
    ):
        assert view_name in ddl


@pytest.fixture()
def pg_conn():
    """Provide a clean PostgreSQL connection with db/schema.sql applied."""
    if not DATABASE_URL:
        pytest.skip("DATABASE_URL not set (no Postgres available)")

    import psycopg

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS reporting, validated, raw CASCADE;")
        conn.commit()
        apply_schema(conn)
        yield conn


def test_schema_objects_exist_in_postgres(pg_conn):
    """All expected tables and BI-ready views are created in PostgreSQL."""
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema IN ('raw', 'validated', 'reporting')
            ORDER BY table_schema, table_name;
            """
        )
        found = {(schema, name, ttype) for schema, name, ttype in cur.fetchall()}

    expected = {
        ("raw", "ingest_batches", "BASE TABLE"),
        ("raw", "incoming_results", "BASE TABLE"),
        ("validated", "guidelines", "BASE TABLE"),
        ("validated", "analytical_batches", "BASE TABLE"),
        ("validated", "samples", "BASE TABLE"),
        ("validated", "qc_controls", "BASE TABLE"),
        ("validated", "results", "BASE TABLE"),
        ("validated", "quarantine_queue", "BASE TABLE"),
        ("validated", "audit_log", "BASE TABLE"),
        ("reporting", "v_compliance_summary", "VIEW"),
        ("reporting", "v_qc_and_quarantine", "VIEW"),
        ("reporting", "v_lab_turnaround_sla", "VIEW"),
        ("reporting", "v_rerun_bottleneck_attribution", "VIEW"),
        ("reporting", "v_batch_qc", "VIEW"),
    }
    assert expected.issubset(found)


def test_censored_non_detect_constraint_blocks_numeric_value(pg_conn):
    """<LOR non-detect rows must keep result_numeric NULL to prevent silent averaging."""
    import psycopg

    now = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO raw.ingest_batches
                (source_name, source_license, file_sha256, rule_version, row_count, status)
            VALUES (%s, %s, %s, %s, 1, 'loaded')
            RETURNING ingest_id;
            """,
            ("synthetic_fixture", "Synthetic", "a" * 64, "v1.0.0"),
        )
        ingest_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO validated.analytical_batches
                (batch_code, instrument_type, method_code, analyst_role, run_started_at, qc_status)
            VALUES ('B-001', 'ICP-MS', 'EPA-200.8', 'lab_analyst', %s, 'pass')
            RETURNING batch_id;
            """,
            (now,),
        )
        batch_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO validated.samples
                (sample_code, station_code, health_region, matrix, priority, sla_hours,
                 collected_at, received_at)
            VALUES ('S-001', 'ST-100', 'Lower Mainland', 'drinking_water', 'standard', 48, %s, %s)
            RETURNING sample_id;
            """,
            (now, now + timedelta(hours=1)),
        )
        sample_id = cur.fetchone()[0]
    pg_conn.commit()

    with pytest.raises(psycopg.errors.CheckViolation), pg_conn.cursor() as cur:
        cur.execute(
            """
                INSERT INTO validated.results
                    (sample_id, batch_id, ingest_id, analyte_code, analyte_name,
                     result_numeric, is_non_detect, reported_lor, unit,
                     lor_adequate, exceeds_guideline, qc_outcome, review_status)
                VALUES (%s, %s, %s, 'AS_TOT', 'Arsenic Total',
                        0.005, TRUE, 0.005, 'mg/L', TRUE, FALSE, 'released', 'accepted');
                """,
            (sample_id, batch_id, ingest_id),
        )
    pg_conn.rollback()


def test_reporting_views_compliance_small_cell_quarantine_and_tat_sla(pg_conn):
    """End-to-end check of the reporting views on realistic public-health fixtures."""
    base = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)

    with pg_conn.cursor() as cur:
        # 1. Ingest batch + Health Canada Arsenic MAC (0.010 mg/L) and Lead MAC (0.005 mg/L)
        cur.execute(
            """
            INSERT INTO raw.ingest_batches
                (source_name, source_license, file_sha256, rule_version, row_count, status)
            VALUES ('bc_water_fixture', 'Open Government Licence - British Columbia',
                    %s, 'v1.0.0', 7, 'loaded')
            RETURNING ingest_id;
            """,
            ("b" * 64,),
        )
        ingest_id = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO validated.guidelines
                (guideline_set, analyte_code, analyte_name, matrix, limit_type,
                 threshold_value, unit, effective_date, source_citation)
            VALUES
                ('Health Canada GCDWQ 2025', 'AS_TOT', 'Arsenic Total', 'drinking_water',
                 'MAC', 0.010, 'mg/L', '2025-12-01', 'Health Canada Summary Tables 2025'),
                ('Health Canada GCDWQ 2025', 'PB_TOT', 'Lead Total', 'drinking_water',
                 'MAC', 0.005, 'mg/L', '2025-12-01', 'Health Canada Summary Tables 2025')
            RETURNING guideline_id, analyte_code;
            """
        )
        guidelines = {code: gid for gid, code in cur.fetchall()}

        cur.execute(
            """
            INSERT INTO validated.analytical_batches
                (batch_code, instrument_type, method_code, analyst_role,
                 run_started_at, run_completed_at, qc_status)
            VALUES ('B-100', 'ICP-MS', 'EPA-200.8', 'lab_analyst', %s, %s, 'pass')
            RETURNING batch_id;
            """,
            (base, base + timedelta(hours=6)),
        )
        batch_id = cur.fetchone()[0]

        # 2. Five drinking-water standard samples (SLA 48h):
        #    3 first-pass meeting SLA (TAT = 20h, 24h, 30h)
        #    2 rerun samples breaching SLA (TAT = 56h, 64h)
        sample_specs = [
            # code, analytical_h, review_wait_h, release_lag_h, reruns,
            # as_num, as_nd, as_lor, as_lor_ok, as_exc
            ("S-1", 12, 6, 2, 0, None, True, Decimal("0.001"), True, False),
            ("S-2", 14, 8, 2, 0, Decimal("0.004"), False, Decimal("0.001"), True, False),
            ("S-3", 18, 10, 2, 0, Decimal("0.015"), False, Decimal("0.001"), True, True),
            ("S-4", 36, 16, 4, 1, None, True, Decimal("0.020"), False, None),
            ("S-5", 40, 20, 4, 2, Decimal("0.012"), False, Decimal("0.001"), True, True),
        ]

        sample_ids = []
        for (
            code,
            ana_h,
            rev_h,
            rel_h,
            reruns,
            as_num,
            as_nd,
            as_lor,
            as_lor_ok,
            as_exc,
        ) in sample_specs:
            collected = base
            received = base + timedelta(hours=2)
            analyzed = received + timedelta(hours=ana_h)
            reviewed = analyzed + timedelta(hours=rev_h)
            released = reviewed + timedelta(hours=rel_h)
            cur.execute(
                """
                INSERT INTO validated.samples
                    (sample_code, station_code, health_region, matrix, priority, sla_hours,
                     collected_at, received_at, analyzed_at, reviewed_at, released_at, rerun_count)
                VALUES (%s, 'ST-01', 'Lower Mainland', 'drinking_water', 'standard', 48,
                        %s, %s, %s, %s, %s, %s)
                RETURNING sample_id;
                """,
                (code, collected, received, analyzed, reviewed, released, reruns),
            )
            sid = cur.fetchone()[0]
            sample_ids.append(sid)

            cur.execute(
                """
                INSERT INTO validated.results
                    (sample_id, batch_id, ingest_id, guideline_id, analyte_code, analyte_name,
                     result_numeric, is_non_detect, reported_lor, required_lor, unit,
                     lor_adequate, exceeds_guideline, qc_outcome, review_status)
                VALUES (%s, %s, %s, %s, 'AS_TOT', 'Arsenic Total',
                        %s, %s, %s, 0.002, 'mg/L', %s, %s, 'released', 'accepted');
                """,
                (
                    sid,
                    batch_id,
                    ingest_id,
                    guidelines["AS_TOT"],
                    as_num,
                    as_nd,
                    as_lor,
                    as_lor_ok,
                    as_exc,
                ),
            )

        # 3. Add only 2 Lead results -> triggers FIPPA small-cell suppression (n < 5)
        for sid in sample_ids[:2]:
            cur.execute(
                """
                INSERT INTO validated.results
                    (sample_id, batch_id, ingest_id, guideline_id, analyte_code, analyte_name,
                     result_numeric, is_non_detect, reported_lor, required_lor, unit,
                     lor_adequate, exceeds_guideline, qc_outcome, review_status)
                VALUES (%s, %s, %s, %s, 'PB_TOT', 'Lead Total',
                        0.002, FALSE, 0.0005, 0.001, 'mg/L', TRUE, FALSE, 'released', 'accepted');
                """,
                (sid, batch_id, ingest_id, guidelines["PB_TOT"]),
            )

        # 4. Quarantine items (1 resolved in 4h, 1 open)
        cur.execute(
            """
            INSERT INTO validated.quarantine_queue
                (ingest_id, sample_code, analyte_raw, reason_code, reason_detail,
                 severity, status, created_at, resolved_at, resolution_note)
            VALUES
                (%s, 'S-4', 'Arsenic Total', 'LOR_ABOVE_GUIDELINE',
                 'Dilution raised LOR (0.020) above MAC (0.010)', 'warning', 'resolved',
                 %s, %s, 'Flagged inconclusive in compliance report'),
                (%s, 'S-99', 'Lead Total', 'UNIT_MISMATCH',
                 'Expected mg/L, received ug/L without conversion rule', 'error', 'open',
                 %s, NULL, NULL);
            """,
            (ingest_id, base, base + timedelta(hours=4), ingest_id, base),
        )
    pg_conn.commit()

    # Check 1: v_compliance_summary (Arsenic unsuppressed n=5; Lead suppressed n=2)
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT analyte_code, suppressed_small_cell, total_results, non_detect_count,
                   inadequate_lor_count, exceedance_count, inconclusive_lor_count,
                   exceedance_rate_pct
            FROM reporting.v_compliance_summary
            ORDER BY analyte_code;
            """
        )
        rows = {r[0]: r[1:] for r in cur.fetchall()}

    # Arsenic: 5 total, 2 <LOR, 1 inadequate LOR (inconclusive), 2 exceedances out of 4 evaluable = 50%
    assert rows["AS_TOT"] == (False, 5, 2, 1, 2, 1, Decimal("50.00"))
    # Lead: n=2 < 5 -> suppressed!
    assert rows["PB_TOT"] == (True, None, None, None, None, None, None)

    # Check 2: v_qc_and_quarantine
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT reason_code, total_items, open_items, resolved_items, median_resolution_hours
            FROM reporting.v_qc_and_quarantine
            ORDER BY reason_code;
            """
        )
        q_rows = {r[0]: r[1:] for r in cur.fetchall()}

    assert q_rows["LOR_ABOVE_GUIDELINE"] == (1, 0, 1, Decimal("4.00"))
    assert q_rows["UNIT_MISMATCH"] == (1, 1, 0, None)

    # Check 3: v_lab_turnaround_sla
    # TATs: 20, 24, 30, 56, 64 -> median=30.00, 3 of 5 meet 48h SLA (60.00%), 2 of 5 reruns (40.00%)
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT released_samples, median_tat_hours, median_analytical_hours,
                   median_review_wait_hours, median_release_lag_hours,
                   sla_met_count, sla_met_pct, rerun_sample_count, rerun_rate_pct
            FROM reporting.v_lab_turnaround_sla
            WHERE matrix = 'drinking_water' AND priority = 'standard';
            """
        )
        tat_row = cur.fetchone()

    assert tat_row == (
        5,
        Decimal("30.00"),
        Decimal("18.00"),
        Decimal("10.00"),
        Decimal("2.00"),
        3,
        Decimal("60.00"),
        2,
        Decimal("40.00"),
    )

    # Check 4: v_rerun_bottleneck_attribution
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT pass_group, sample_count, median_tat_hours,
                   sla_breach_count, sla_breach_pct, avg_reruns
            FROM reporting.v_rerun_bottleneck_attribution
            WHERE matrix = 'drinking_water' AND priority = 'standard'
            ORDER BY pass_group;
            """
        )
        attr_rows = {r[0]: r[1:] for r in cur.fetchall()}

    assert attr_rows["first_pass"] == (3, Decimal("24.00"), 0, Decimal("0.00"), Decimal("0.00"))
    assert attr_rows["rerun"] == (2, Decimal("60.00"), 2, Decimal("100.00"), Decimal("1.50"))
