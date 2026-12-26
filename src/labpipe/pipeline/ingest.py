"""End-to-end PostgreSQL ingestion, validation, quarantine, and audit pipeline."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from labpipe.analysis.batch_qc import (
    FLAGGED,
    HELD,
    EvaluatedControl,
    batch_status,
    decide_result,
    evaluate_control,
)
from labpipe.analysis.qc_rules import (
    RULE_VERSION,
    evaluate_lor_and_compliance,
    parse_raw_measurement,
)
from labpipe.pipeline.guidelines import (
    HEALTH_CANADA_GCDWQ_2025,
    primary_guideline_map,
    seed_guidelines,
)
from labpipe.synth.generator import ANALYTE_CONFIG, RawResultRow, SyntheticDataset


@dataclass(frozen=True)
class IngestSummary:
    ingest_id: int
    file_sha256: str
    rule_version: str
    staged_rows: int
    accepted_results: int
    qc_held_results: int
    qc_flagged_results: int
    rejected_to_quarantine: int
    warning_quarantine_items: int
    quarantine_by_reason: dict[str, int]
    ingest_status: str


def _compute_dataset_sha256(rows: tuple[RawResultRow, ...]) -> str:
    """Compute a deterministic SHA-256 digest over the staged raw rows."""
    canonical = [
        {
            "row": r.source_row_num,
            "station": r.station_code,
            "sample": r.sample_code,
            "matrix": r.matrix,
            "analyte": r.analyte_raw,
            "result": r.result_raw,
            "qualifier": r.qualifier_raw,
            "lor": r.lor_raw,
            "unit": r.unit_raw,
            "collected_at": r.collected_at_raw,
            "method": r.method_raw,
            "batch": r.batch_code,
            "dilution": str(r.dilution_factor),
            "position": r.run_position,
        }
        for r in rows
    ]
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def run_ingest_pipeline(
    conn: Any,
    dataset: SyntheticDataset,
    *,
    rule_version: str = RULE_VERSION,
    source_url: str | None = None,
) -> IngestSummary:
    """Load a dataset through raw -> validate -> quarantine / validated -> audit_log.

    Every raw row is staged verbatim into raw.incoming_results before validation.
    Invalid rows are never silently dropped: they are routed to validated.quarantine_queue
    with explicit reason codes and logged in validated.audit_log.
    """
    guideline_ids = seed_guidelines(conn, HEALTH_CANADA_GCDWQ_2025)
    primary_guidelines = primary_guideline_map(HEALTH_CANADA_GCDWQ_2025)
    analyte_meta = {str(cfg["code"]): cfg for cfg in ANALYTE_CONFIG}

    file_sha256 = _compute_dataset_sha256(dataset.raw_rows)
    quarantine_counts: Counter[str] = Counter()
    accepted_results = 0
    qc_held_results = 0
    qc_flagged_results = 0
    rejected_to_quarantine = 0
    warning_quarantine_items = 0

    with conn.cursor() as cur:
        # 1. Record immutable ingest batch in raw.ingest_batches
        cur.execute(
            """
            INSERT INTO raw.ingest_batches (
                source_name, source_license, source_url, file_sha256,
                rule_version, row_count, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'staged')
            RETURNING ingest_id;
            """,
            (
                dataset.source_name,
                dataset.source_license,
                source_url,
                file_sha256,
                rule_version,
                len(dataset.raw_rows),
            ),
        )
        ingest_id: int = cur.fetchone()[0]

        cur.execute(
            """
            INSERT INTO validated.audit_log
                (entity_type, entity_id, action, actor_role, rule_version, reason)
            VALUES ('ingest_batch', %s, 'INGEST_STAGED', 'pipeline', %s, %s);
            """,
            (ingest_id, rule_version, f"Staged {len(dataset.raw_rows)} rows (sha256={file_sha256[:12]})"),
        )

        # 2. Load analytical batches and QC controls
        batch_id_map: dict[str, int] = {}
        controls: dict[str, list[EvaluatedControl]] = {}
        outcomes: dict[str, list[str]] = {}
        for batch in dataset.batches:
            cur.execute(
                """
                INSERT INTO validated.analytical_batches (
                    batch_code, instrument_type, method_code, analyst_role,
                    run_started_at, run_completed_at, qc_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, 'pending')
                ON CONFLICT (batch_code) DO UPDATE SET qc_status = 'pending'
                RETURNING batch_id;
                """,
                (
                    batch.batch_code,
                    batch.instrument_type,
                    batch.method_code,
                    batch.analyst_role,
                    batch.run_started_at,
                    batch.run_completed_at,
                ),
            )
            bid = cur.fetchone()[0]
            batch_id_map[batch.batch_code] = bid
            controls[batch.batch_code] = []
            outcomes[batch.batch_code] = []

        # Pass or fail is worked out here from the measured values.
        for qc in dataset.qc_controls:
            checked = evaluate_control(qc.control)
            controls[qc.batch_code].append(checked)
            cur.execute(
                """
                INSERT INTO validated.qc_controls (
                    batch_id, control_type, analyte_code, run_position,
                    parent_sample_code, expected_value,
                    measured_value, duplicate_value, lor_value, unit,
                    recovery_pct, rpd_pct, evaluation_basis, passed
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    batch_id_map[qc.batch_code],
                    qc.control.control_type,
                    qc.control.analyte_code,
                    qc.control.run_position,
                    qc.control.parent_sample_code,
                    qc.control.expected_value,
                    qc.control.measured_value,
                    qc.control.duplicate_value,
                    qc.control.lor_value,
                    qc.unit,
                    checked.evaluation.recovery_pct,
                    checked.evaluation.rpd_pct,
                    checked.evaluation.evaluation_basis,
                    checked.evaluation.passed,
                ),
            )

        # 3. Load samples (including lifecycle timestamps for TAT/SLA reporting)
        sample_id_map: dict[str, int] = {}
        sample_matrix = {s.sample_code: s.matrix for s in dataset.samples}
        for sample in dataset.samples:
            cur.execute(
                """
                INSERT INTO validated.samples (
                    sample_code, station_code, health_region, matrix, priority,
                    sla_hours, collected_at, received_at, analyzed_at,
                    reviewed_at, released_at, rerun_count
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (sample_code) DO UPDATE SET
                    released_at = EXCLUDED.released_at,
                    rerun_count = EXCLUDED.rerun_count
                RETURNING sample_id;
                """,
                (
                    sample.sample_code,
                    sample.station_code,
                    sample.health_region,
                    sample.matrix,
                    sample.priority,
                    sample.sla_hours,
                    sample.collected_at,
                    sample.received_at,
                    sample.analyzed_at,
                    sample.reviewed_at,
                    sample.released_at,
                    sample.rerun_count,
                ),
            )
            sample_id_map[sample.sample_code] = cur.fetchone()[0]

        # 4. Stage raw rows verbatim, then validate -> load or quarantine
        seen_keys: set[tuple[str, str]] = set()
        for row in dataset.raw_rows:
            cur.execute(
                """
                INSERT INTO raw.incoming_results (
                    ingest_id, source_row_num, station_code, sample_code, matrix,
                    analyte_raw, result_raw, qualifier_raw, lor_raw, unit_raw,
                    collected_at_raw, method_raw, payload
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                RETURNING raw_row_id;
                """,
                (
                    ingest_id,
                    row.source_row_num,
                    row.station_code,
                    row.sample_code,
                    row.matrix,
                    row.analyte_raw,
                    row.result_raw,
                    row.qualifier_raw,
                    row.lor_raw,
                    row.unit_raw,
                    row.collected_at_raw,
                    row.method_raw,
                    json.dumps(
                        {
                            "batch_code": row.batch_code,
                            "dilution_factor": str(row.dilution_factor),
                            "run_position": row.run_position,
                        }
                    ),
                ),
            )
            raw_row_id: int = cur.fetchone()[0]

            def _quarantine(
                reason_code: str,
                detail: str,
                severity: str,
                *,
                _raw_row_id: int = raw_row_id,
                _row: RawResultRow = row,
            ) -> None:
                cur.execute(
                    """
                    INSERT INTO validated.quarantine_queue (
                        ingest_id, raw_row_id, sample_code, analyte_raw,
                        reason_code, reason_detail, severity, status
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'open')
                    RETURNING quarantine_id;
                    """,
                    (
                        ingest_id,
                        _raw_row_id,
                        _row.sample_code,
                        _row.analyte_raw,
                        reason_code,
                        detail,
                        severity,
                    ),
                )
                qid = cur.fetchone()[0]
                cur.execute(
                    """
                    INSERT INTO validated.audit_log
                        (entity_type, entity_id, action, actor_role, rule_version, reason)
                    VALUES ('quarantine_item', %s, 'QUARANTINED', 'pipeline', %s, %s);
                    """,
                    (qid, rule_version, f"{reason_code}: {detail}"),
                )
                quarantine_counts[reason_code] += 1

            # Rule A: required sample_code & known analyte
            sample_code = (row.sample_code or "").strip()
            analyte_code = (row.analyte_raw or "").strip()
            if not sample_code or sample_code not in sample_id_map:
                _quarantine(
                    "MISSING_REQUIRED_FIELD",
                    (
                        f"Missing or unregistered sample_code='{row.sample_code}' "
                        f"(collected_at='{row.collected_at_raw}')"
                    ),
                    "error",
                )
                rejected_to_quarantine += 1
                continue

            if analyte_code not in analyte_meta:
                _quarantine(
                    "MISSING_REQUIRED_FIELD",
                    f"Unknown analyte_code='{row.analyte_raw}'",
                    "error",
                )
                rejected_to_quarantine += 1
                continue

            # Rule B: parse raw value, LOR, and unit normalization before uniqueness checks
            meta = analyte_meta[analyte_code]
            expected_unit = str(meta["unit"])
            parsed = parse_raw_measurement(
                row.result_raw,
                row.qualifier_raw,
                row.lor_raw,
                row.unit_raw,
                expected_unit=expected_unit,
            )
            if not parsed.ok:
                _quarantine(
                    parsed.error_code or "INVALID_NUMERIC_VALUE",
                    parsed.error_detail,
                    "error",
                )
                rejected_to_quarantine += 1
                continue

            # Rule C: duplicate (sample_code, analyte_code) in same ingest
            pair_key = (sample_code, analyte_code)
            if pair_key in seen_keys:
                _quarantine(
                    "DUPLICATE_SAMPLE_ANALYTE",
                    f"Duplicate measurement for ({sample_code}, {analyte_code})",
                    "error",
                )
                rejected_to_quarantine += 1
                continue

            seen_keys.add(pair_key)

            # Rule D: guideline lookup, LOR adequacy, and batch QC propagation
            # A guideline applies only to the matrix it was published for.
            guideline_spec = primary_guidelines.get(analyte_code)
            if guideline_spec and guideline_spec.matrix != sample_matrix[sample_code]:
                guideline_spec = None
            guideline_id = (
                guideline_ids.get((guideline_spec.analyte_code, guideline_spec.limit_type))
                if guideline_spec
                else None
            )
            required_lor = Decimal(str(meta["required_lor"]))
            assert parsed.reported_lor is not None
            lor_adequate, exceeds_guideline = evaluate_lor_and_compliance(
                result_numeric=parsed.result_numeric,
                is_non_detect=parsed.is_non_detect,
                reported_lor=parsed.reported_lor,
                required_lor=required_lor,
                guideline_threshold=guideline_spec.threshold_value if guideline_spec else None,
            )

            # The outcome stays None when the source supplies no batch QC: unknown, not passed.
            decision = None
            if row.batch_code is not None:
                decision = decide_result(
                    controls[row.batch_code],
                    analyte_code=analyte_code,
                    sample_code=sample_code,
                    run_position=row.run_position,
                    result_numeric=parsed.result_numeric,
                    is_non_detect=parsed.is_non_detect,
                )
                outcomes[row.batch_code].append(decision.outcome)
            held = decision is not None and decision.outcome == HELD
            if decision is not None and decision.outcome == FLAGGED:
                qc_flagged_results += 1
            # A held result waits for a reviewer; it is never accepted automatically.
            review_status = "pending" if held else "accepted"
            qualifier = "<LOR" if parsed.is_non_detect else (row.qualifier_raw or None)

            cur.execute(
                """
                INSERT INTO validated.results (
                    sample_id, batch_id, ingest_id, raw_row_id, guideline_id,
                    analyte_code, analyte_name, result_numeric, is_non_detect,
                    reported_lor, required_lor, unit, dilution_factor,
                    qualifier_code, lor_adequate, exceeds_guideline, run_position,
                    qc_outcome, qc_reason, review_status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    sample_id_map[sample_code],
                    None if row.batch_code is None else batch_id_map[row.batch_code],
                    ingest_id,
                    raw_row_id,
                    guideline_id,
                    analyte_code,
                    str(meta["name"]),
                    parsed.result_numeric,
                    parsed.is_non_detect,
                    parsed.reported_lor,
                    required_lor,
                    parsed.unit,
                    row.dilution_factor,
                    qualifier,
                    lor_adequate,
                    exceeds_guideline,
                    row.run_position,
                    decision.outcome if decision else None,
                    (decision.reason or None) if decision else None,
                    review_status,
                ),
            )

            if held:
                qc_held_results += 1
                _quarantine(
                    "QC_HOLD",
                    f"{row.batch_code}: {decision.reason}",
                    "critical",
                )
            else:
                accepted_results += 1
                if not lor_adequate:
                    warning_quarantine_items += 1
                    _quarantine(
                        "LOR_ABOVE_GUIDELINE",
                        (
                            f"Reported LOR {parsed.reported_lor} {parsed.unit} exceeds "
                            f"required/guideline threshold for {analyte_code}"
                        ),
                        "warning",
                    )

        # 5. Batch QC status follows from the checks and what happened to the results
        for code, bid in batch_id_map.items():
            status = batch_status(controls[code], outcomes[code])
            failed = sum(c.failed for c in controls[code])
            cur.execute(
                "UPDATE validated.analytical_batches SET qc_status = %s WHERE batch_id = %s;",
                (status, bid),
            )
            cur.execute(
                """
                INSERT INTO validated.audit_log
                    (entity_type, entity_id, action, actor_role, rule_version, reason)
                VALUES ('analytical_batch', %s, 'QC_EVALUATED', 'pipeline', %s, %s);
                """,
                (
                    bid,
                    rule_version,
                    (
                        f"status={status}; checks_failed={failed}/{len(controls[code])}; "
                        f"held={outcomes[code].count(HELD)}/{len(outcomes[code])}"
                    ),
                ),
            )

        ingest_status = (
            "partial"
            if (rejected_to_quarantine > 0 or qc_held_results > 0)
            else "loaded"
        )
        cur.execute(
            "UPDATE raw.ingest_batches SET status = %s WHERE ingest_id = %s;",
            (ingest_status, ingest_id),
        )
        cur.execute(
            """
            INSERT INTO validated.audit_log
                (entity_type, entity_id, action, actor_role, rule_version, reason)
            VALUES ('ingest_batch', %s, 'INGEST_COMPLETED', 'pipeline', %s, %s);
            """,
            (
                ingest_id,
                rule_version,
                (
                    f"status={ingest_status}; accepted={accepted_results}; "
                    f"qc_held={qc_held_results}; rejected={rejected_to_quarantine}"
                ),
            ),
        )

    conn.commit()
    return IngestSummary(
        ingest_id=ingest_id,
        file_sha256=file_sha256,
        rule_version=rule_version,
        staged_rows=len(dataset.raw_rows),
        accepted_results=accepted_results,
        qc_held_results=qc_held_results,
        qc_flagged_results=qc_flagged_results,
        rejected_to_quarantine=rejected_to_quarantine,
        warning_quarantine_items=warning_quarantine_items,
        quarantine_by_reason=dict(quarantine_counts),
        ingest_status=ingest_status,
    )
