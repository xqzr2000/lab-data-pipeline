"""Tests for the BC EMS/EnMoDs CSV adapter and Decision-Support report generator."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from labpipe.pipeline.bc_ems import load_bc_ems_csv
from labpipe.pipeline.db import apply_schema
from labpipe.pipeline.ingest import run_ingest_pipeline
from labpipe.report.cli import main as report_cli_main
from labpipe.report.decision_support import generate_markdown_report
from labpipe.synth.generator import generate_synthetic_lab_dataset

DATABASE_URL = os.environ.get("DATABASE_URL")
FIXTURE_CSV = Path(__file__).parent / "fixtures" / "bc_ems_sample.csv"


def test_bc_ems_csv_adapter_parses_non_detects_and_preserves_dirty_units():
    dataset = load_bc_ems_csv(
        FIXTURE_CSV,
        source_name="bc_ems_fixture_test",
        source_license="Synthetic BC-EMS-schema test fixture",
    )
    assert len(dataset.raw_rows) == 9
    assert len(dataset.samples) == 5

    # Row 1: RESULT_LETTER='<' becomes '<0.0010' with '<LOR' qualifier
    first = dataset.raw_rows[0]
    assert first.analyte_raw == "AS_TOT"
    assert first.result_raw == "<0.0010"
    assert first.qualifier_raw == "<LOR"

    # Row 9: incompatible unit 'mg/kg' preserved verbatim for quarantine routing
    last = dataset.raw_rows[-1]
    assert last.analyte_raw == "CU_TOT"
    assert last.unit_raw == "mg/kg"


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


def test_bc_ems_csv_runs_end_to_end_into_postgres_and_report(clean_pg):
    dataset = load_bc_ems_csv(
        FIXTURE_CSV,
        source_name="bc_ems_fixture_test",
        source_license="Synthetic BC-EMS-schema test fixture",
    )
    summary = run_ingest_pipeline(clean_pg, dataset)

    # 8 valid rows accepted (including ug/L -> mg/L Arsenic exceedance 0.0125 > 0.010),
    # 1 bad-unit Copper row ('mg/kg') quarantined as UNIT_MISMATCH
    assert summary.staged_rows == 9
    assert summary.accepted_results == 8
    assert summary.rejected_to_quarantine == 1
    assert summary.quarantine_by_reason == {"UNIT_MISMATCH": 1}

    report_md = generate_markdown_report(clean_pg)
    assert "## 1. Data Lineage & Provenance" in report_md
    assert "`bc_ems_fixture_test`" in report_md
    assert "`UNIT_MISMATCH`" in report_md
    # Arsenic has n=5 -> unsuppressed with 1 exceedance (20.00%); Lead/Mn/Fe have n=1 -> [n<5]
    assert "Arsenic Total (`AS_TOT`)" in report_md
    assert "20.00%" in report_md
    assert "`[n<5]`" in report_md


def test_report_cli_writes_markdown_file(tmp_path):
    if not DATABASE_URL:
        pytest.skip("DATABASE_URL not set (no Postgres available)")

    out_path = tmp_path / "report.md"
    exit_code = report_cli_main(
        [
            "--database-url",
            DATABASE_URL,
            "--reset-schema",
            "--seed",
            "20261225",
            "--n-samples",
            "36",
            "--out",
            str(out_path),
        ]
    )
    assert exit_code == 0
    content = out_path.read_text(encoding="utf-8")
    assert "# Lab Compliance & Operational Decision-Support Report" in content
    assert "## 4. Lab Turnaround Time (TAT) & SLA Compliance" in content
    assert "## 5. Rerun Bottleneck Attribution" in content
    assert "`first_pass`" in content
    assert "`rerun`" in content
    assert "`[n<5]`" in content


def test_synthetic_report_snapshot_contains_all_sections(clean_pg):
    dataset = generate_synthetic_lab_dataset(seed=20261225, n_samples=36)
    run_ingest_pipeline(clean_pg, dataset)
    report_md = generate_markdown_report(clean_pg)
    for heading in (
        "## 1. Data Lineage & Provenance",
        "## 2. Public-Health Compliance",
        "## 3. Data Quality & Quarantine Queue",
        "## 4. Lab Turnaround Time (TAT) & SLA Compliance",
        "## 5. Rerun Bottleneck Attribution",
        "## 6. Governance & Scope Caveats",
    ):
        assert heading in report_md
