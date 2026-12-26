"""BC EMS / EnMoDs water-quality CSV adapter for lab-data-pipeline.

Reads CSV exports following the Province of British Columbia Environmental Monitoring
System (EMS) / EnMoDs column conventions (as exposed by bcgov/rems & bcgov/renmods
under the Open Government Licence - British Columbia) and adapts them into the
pipeline's RawResultRow + batch/sample contract.

Because public environmental monitoring exports do not include internal lab batch-QC
or turnaround timestamps, this adapter attaches an explicitly synthetic operational
and QC overlay when building a SyntheticDataset for end-to-end PostgreSQL runs.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from labpipe.analysis.qc_rules import evaluate_blank, evaluate_duplicate, evaluate_recovery
from labpipe.synth.generator import (
    ANALYTE_CONFIG,
    RawResultRow,
    SyntheticBatchSpec,
    SyntheticDataset,
    SyntheticQcSpec,
    SyntheticSampleSpec,
)

# Canonical BC EMS parameter names (case-insensitive) -> internal analyte_code
BC_EMS_PARAMETER_MAP: dict[str, str] = {
    "arsenic total": "AS_TOT",
    "arsenic-t": "AS_TOT",
    "as_tot": "AS_TOT",
    "lead total": "PB_TOT",
    "lead-t": "PB_TOT",
    "pb_tot": "PB_TOT",
    "manganese total": "MN_TOT",
    "manganese-t": "MN_TOT",
    "mn_tot": "MN_TOT",
    "copper total": "CU_TOT",
    "copper-t": "CU_TOT",
    "cu_tot": "CU_TOT",
    "iron total": "FE_TOT",
    "iron-t": "FE_TOT",
    "fe_tot": "FE_TOT",
    "nitrate (as n)": "NO3_N",
    "nitrate total": "NO3_N",
    "nitrogen-nitrate": "NO3_N",
    "no3_n": "NO3_N",
}


def _parse_collection_dt(raw: str | None, fallback: datetime) -> datetime:
    if not raw or not raw.strip():
        return fallback
    text = raw.strip().replace("/", "-")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    except ValueError:
        return fallback


def load_bc_ems_csv(
    csv_path: Path,
    *,
    source_name: str = "bc_ems_csv_import",
    source_license: str = "Open Government Licence - British Columbia",
    default_region: str = "Lower Mainland",
    default_matrix: str = "drinking_water",
) -> SyntheticDataset:
    """Parse a BC EMS / EnMoDs-formatted CSV into a pipeline-ready dataset.

    Notes on BC EMS conventions:
    - Non-detects place '<' in RESULT_LETTER while RESULT holds the detection limit.
    - Unrecognized parameters or malformed units are preserved verbatim so the
      ingestion pipeline routes them to validated.quarantine_queue rather than
      silently dropping rows.
    """
    analyte_by_code = {str(cfg["code"]): cfg for cfg in ANALYTE_CONFIG}
    fallback_dt = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)

    raw_rows: list[RawResultRow] = []
    samples_by_code: dict[str, SyntheticSampleSpec] = {}

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, rec in enumerate(reader, start=1):
            ems_id = (rec.get("EMS_ID") or "").strip()
            req_id = (rec.get("REQUISITION_ID") or "").strip()
            col_raw = (rec.get("COLLECTION_START") or "").strip()
            param_raw = (rec.get("PARAMETER") or "").strip()
            res_letter = (rec.get("RESULT_LETTER") or "").strip()
            res_val = (rec.get("RESULT") or "").strip()
            mdl_raw = (rec.get("METHOD_DETECTION_LIMIT") or "").strip()
            unit_raw = (rec.get("UNIT") or "").strip()
            method_raw = (rec.get("ANALYTICAL_METHOD") or "BC-EMS-STD").strip()
            region = (rec.get("HEALTH_REGION") or default_region).strip() or default_region
            matrix = (rec.get("MATRIX") or default_matrix).strip() or default_matrix

            sample_code = f"{ems_id}-{req_id}" if (ems_id and req_id) else (req_id or ems_id)
            analyte_code = BC_EMS_PARAMETER_MAP.get(param_raw.lower(), param_raw)

            # In BC EMS, RESULT_LETTER='<' indicates a non-detect censored at MDL/RESULT
            if res_letter == "<" and res_val and not res_val.startswith("<"):
                result_raw = f"<{res_val}"
                qualifier_raw = "<LOR"
            else:
                result_raw = res_val
                qualifier_raw = res_letter

            lor_raw = mdl_raw or (res_val if res_letter == "<" else "")

            cfg = analyte_by_code.get(analyte_code)
            inst = str(cfg["instrument"]) if cfg else "ICP-MS"
            batch_code = {
                "ICP-MS": "BC-EMS-BATCH-ICPMS",
                "ICP-OES": "BC-EMS-BATCH-ICPOES",
                "ION-CHROMATOGRAPHY": "BC-EMS-BATCH-IC",
            }.get(inst, "BC-EMS-BATCH-ICPMS")

            if sample_code and sample_code not in samples_by_code:
                collected = _parse_collection_dt(col_raw, fallback_dt)
                received = collected + timedelta(hours=3)
                analyzed = received + timedelta(hours=14)
                reviewed = analyzed + timedelta(hours=6)
                released = reviewed + timedelta(hours=2)
                samples_by_code[sample_code] = SyntheticSampleSpec(
                    sample_code=sample_code,
                    station_code=ems_id or "ST-BC-UNK",
                    health_region=region,
                    matrix=matrix,
                    priority="standard",
                    sla_hours=Decimal(48),
                    collected_at=collected,
                    received_at=received,
                    analyzed_at=analyzed,
                    reviewed_at=reviewed,
                    released_at=released,
                    rerun_count=0,
                )

            raw_rows.append(
                RawResultRow(
                    source_row_num=idx,
                    station_code=ems_id or None,
                    sample_code=sample_code or None,
                    matrix=matrix,
                    analyte_raw=analyte_code or None,
                    result_raw=result_raw or None,
                    qualifier_raw=qualifier_raw or None,
                    lor_raw=lor_raw or None,
                    unit_raw=unit_raw or None,
                    collected_at_raw=col_raw or None,
                    method_raw=method_raw,
                    batch_code=batch_code,
                )
            )

    batches = (
        SyntheticBatchSpec(
            batch_code="BC-EMS-BATCH-ICPMS",
            instrument_type="ICP-MS",
            method_code="EPA-200.8",
            analyst_role="lab_analyst",
            run_started_at=fallback_dt,
            run_completed_at=fallback_dt + timedelta(hours=4),
            qc_status="pass",
            qc_notes="Synthetic QC overlay for BC EMS/EnMoDs CSV import",
        ),
        SyntheticBatchSpec(
            batch_code="BC-EMS-BATCH-ICPOES",
            instrument_type="ICP-OES",
            method_code="EPA-200.7",
            analyst_role="lab_analyst",
            run_started_at=fallback_dt,
            run_completed_at=fallback_dt + timedelta(hours=4),
            qc_status="pass",
            qc_notes="Synthetic QC overlay for BC EMS/EnMoDs CSV import",
        ),
        SyntheticBatchSpec(
            batch_code="BC-EMS-BATCH-IC",
            instrument_type="ION-CHROMATOGRAPHY",
            method_code="EPA-300.0",
            analyst_role="lab_analyst",
            run_started_at=fallback_dt,
            run_completed_at=fallback_dt + timedelta(hours=4),
            qc_status="pass",
            qc_notes="Synthetic QC overlay for BC EMS/EnMoDs CSV import",
        ),
    )

    # Minimal synthetic QC overlay for the imported batches
    qc_controls: list[SyntheticQcSpec] = []
    for cfg in ANALYTE_CONFIG:
        code = str(cfg["code"])
        unit = str(cfg["unit"])
        lor = Decimal(str(cfg["base_lor"]))
        bcode = {
            "ICP-MS": "BC-EMS-BATCH-ICPMS",
            "ICP-OES": "BC-EMS-BATCH-ICPOES",
            "ION-CHROMATOGRAPHY": "BC-EMS-BATCH-IC",
        }[str(cfg["instrument"])]
        ev_b = evaluate_blank((lor * Decimal("0.2")).quantize(Decimal("0.000001")), lor)
        ev_r = evaluate_recovery(
            (lor * Decimal(10)).quantize(Decimal("0.000001")),
            (lor * Decimal("10.2")).quantize(Decimal("0.000001")),
        )
        ev_d = evaluate_duplicate(
            (lor * Decimal(12)).quantize(Decimal("0.000001")),
            (lor * Decimal("12.6")).quantize(Decimal("0.000001")),
            lor,
        )
        qc_controls.extend(
            [
                SyntheticQcSpec(
                    batch_code=bcode,
                    control_type="blank",
                    analyte_code=code,
                    expected_value=Decimal(0),
                    measured_value=(lor * Decimal("0.2")).quantize(Decimal("0.000001")),
                    duplicate_value=None,
                    lor_value=lor,
                    unit=unit,
                    recovery_pct=None,
                    rpd_pct=None,
                    evaluation_basis=ev_b.evaluation_basis,
                    passed=ev_b.passed,
                ),
                SyntheticQcSpec(
                    batch_code=bcode,
                    control_type="lcs",
                    analyte_code=code,
                    expected_value=(lor * Decimal(10)).quantize(Decimal("0.000001")),
                    measured_value=(lor * Decimal("10.2")).quantize(Decimal("0.000001")),
                    duplicate_value=None,
                    lor_value=lor,
                    unit=unit,
                    recovery_pct=ev_r.recovery_pct,
                    rpd_pct=None,
                    evaluation_basis=ev_r.evaluation_basis,
                    passed=ev_r.passed,
                ),
                SyntheticQcSpec(
                    batch_code=bcode,
                    control_type="lab_duplicate",
                    analyte_code=code,
                    expected_value=None,
                    measured_value=(lor * Decimal(12)).quantize(Decimal("0.000001")),
                    duplicate_value=(lor * Decimal("12.6")).quantize(Decimal("0.000001")),
                    lor_value=lor,
                    unit=unit,
                    recovery_pct=None,
                    rpd_pct=ev_d.rpd_pct,
                    evaluation_basis=ev_d.evaluation_basis,
                    passed=ev_d.passed,
                ),
            ]
        )

    return SyntheticDataset(
        source_name=source_name,
        source_license=source_license,
        batches=batches,
        qc_controls=tuple(qc_controls),
        samples=tuple(samples_by_code.values()),
        raw_rows=tuple(raw_rows),
    )
