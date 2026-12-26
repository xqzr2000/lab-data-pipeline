"""Auditable Decision-Support & Compliance report built from PostgreSQL reporting.* views."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReportSnapshot:
    ingest_batches: tuple[dict[str, Any], ...]
    compliance_rows: tuple[dict[str, Any], ...]
    quarantine_rows: tuple[dict[str, Any], ...]
    batch_qc_rows: tuple[dict[str, Any], ...]
    tat_sla_rows: tuple[dict[str, Any], ...]
    rerun_attribution_rows: tuple[dict[str, Any], ...]


def _fetch_dicts(conn: Any, query: str) -> tuple[dict[str, Any], ...]:
    with conn.cursor() as cur:
        cur.execute(query)
        cols = [desc[0] for desc in cur.description]
        return tuple(dict(zip(cols, row, strict=True)) for row in cur.fetchall())


def fetch_report_snapshot(conn: Any) -> ReportSnapshot:
    """Query ingest provenance and all five BI-ready reporting.* SQL views."""
    ingest_batches = _fetch_dicts(
        conn,
        """
        SELECT ingest_id, source_name, source_license, file_sha256,
               rule_version, row_count, status, ingested_at
        FROM raw.ingest_batches
        ORDER BY ingest_id DESC;
        """,
    )
    compliance_rows = _fetch_dicts(
        conn,
        """
        SELECT health_region, matrix, analyte_code, analyte_name,
               guideline_set, limit_type, threshold_value, unit,
               suppressed_small_cell, total_results, non_detect_count,
               inadequate_lor_count, exceedance_count, inconclusive_lor_count,
               exceedance_rate_pct, qc_not_supplied_count
        FROM reporting.v_compliance_summary
        ORDER BY health_region, analyte_code;
        """,
    )
    quarantine_rows = _fetch_dicts(
        conn,
        """
        SELECT reason_code, severity, total_items, open_items,
               under_review_items, resolved_items, rejected_items,
               median_resolution_hours
        FROM reporting.v_qc_and_quarantine
        ORDER BY severity DESC, total_items DESC, reason_code;
        """,
    )
    batch_qc_rows = _fetch_dicts(
        conn,
        """
        SELECT batch_code, instrument_type, qc_status, checks_run, checks_failed,
               failed_checks, results_released, results_flagged, results_held
        FROM reporting.v_batch_qc
        ORDER BY batch_code;
        """,
    )
    tat_sla_rows = _fetch_dicts(
        conn,
        """
        SELECT matrix, priority, sla_hours, released_samples,
               median_tat_hours, p90_tat_hours,
               median_analytical_hours, median_review_wait_hours,
               median_release_lag_hours, sla_met_count, sla_met_pct,
               rerun_sample_count, rerun_rate_pct
        FROM reporting.v_lab_turnaround_sla
        ORDER BY matrix, priority;
        """,
    )
    rerun_attribution_rows = _fetch_dicts(
        conn,
        """
        SELECT matrix, priority, pass_group, sample_count,
               median_tat_hours, p90_tat_hours,
               sla_breach_count, sla_breach_pct, avg_reruns
        FROM reporting.v_rerun_bottleneck_attribution
        ORDER BY matrix, priority, pass_group;
        """,
    )
    return ReportSnapshot(
        ingest_batches=ingest_batches,
        compliance_rows=compliance_rows,
        quarantine_rows=quarantine_rows,
        batch_qc_rows=batch_qc_rows,
        tat_sla_rows=tat_sla_rows,
        rerun_attribution_rows=rerun_attribution_rows,
    )


def _fmt(value: Any, suffix: str = "") -> str:
    if value is None:
        return "—"
    return f"{value}{suffix}"


def render_markdown_report(snapshot: ReportSnapshot) -> str:
    """Render an auditable stakeholder Markdown report from a ReportSnapshot."""
    lines: list[str] = [
        "# Lab Compliance & Operational Decision-Support Report",
        "",
        "Generated directly from PostgreSQL `raw.ingest_batches` and `reporting.*` SQL views.",
        "",
        "## 1. Data Lineage & Provenance",
        "",
    ]

    if not snapshot.ingest_batches:
        lines.append("_No ingest batches recorded._")
    else:
        lines.extend(
            [
                "| Ingest ID | Source | License | Rule Version | Staged Rows | Status | SHA-256 (prefix) |",
                "| --- | --- | --- | --- | ---: | --- | --- |",
            ]
        )
        for b in snapshot.ingest_batches:
            lines.append(
                f"| {b['ingest_id']} | `{b['source_name']}` | {b['source_license']} | "
                f"`{b['rule_version']}` | {b['row_count']} | `{b['status']}` | "
                f"`{str(b['file_sha256'])[:12]}` |"
            )

    lines.extend(
        [
            "",
            "## 2. Public-Health Compliance & `<LOR` Adequacy (`reporting.v_compliance_summary`)",
            "",
            (
                "FIPPA-style disclosure control: regional analyte cells with `n < 5` are suppressed (`[n<5]`). "
                "Results whose `<LOR` sits above the guideline threshold are counted as inconclusive rather than compliant. "
                "`QC not supplied` counts results whose source published no batch QC."
            ),
            "",
        ]
    )

    if not snapshot.compliance_rows:
        lines.append("_No accepted results available._")
    else:
        lines.extend(
            [
                "| Region | Matrix | Analyte | Guideline | Total | `<LOR` | Elevated LOR / Inconclusive | Exceedances | Exceedance % | QC not supplied |",
                "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for r in snapshot.compliance_rows:
            g_label = (
                f"{r['limit_type']} {r['threshold_value']} {r['unit']}"
                if r["threshold_value"] is not None
                else "None"
            )
            region = f"{r['health_region']} | `{r['matrix']}`"
            if r["suppressed_small_cell"]:
                lines.append(
                    f"| {region} | {r['analyte_name']} (`{r['analyte_code']}`) | "
                    f"{g_label} | `[n<5]` | `[n<5]` | `[n<5]` | `[n<5]` | `[n<5]` | `[n<5]` |"
                )
            else:
                has_guideline = r["threshold_value"] is not None
                exceedances = r["exceedance_count"] if has_guideline else None
                inconclusive = r["inconclusive_lor_count"] if has_guideline else None
                lines.append(
                    f"| {region} | {r['analyte_name']} (`{r['analyte_code']}`) | "
                    f"{g_label} | {r['total_results']} | {r['non_detect_count']} | "
                    f"{r['inadequate_lor_count']} / {_fmt(inconclusive)} | "
                    f"{_fmt(exceedances)} | {_fmt(r['exceedance_rate_pct'], '%')} | "
                    f"{r['qc_not_supplied_count']} |"
                )

    lines.extend(
        [
            "",
            "## 3. Data Quality & Quarantine Queue (`reporting.v_qc_and_quarantine`)",
            "",
        ]
    )

    if not snapshot.quarantine_rows:
        lines.append("_No quarantine exceptions recorded._")
    else:
        lines.extend(
            [
                "| Reason Code | Severity | Total | Open | Under Review | Resolved | Rejected | Median Resolution (h) |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for q in snapshot.quarantine_rows:
            lines.append(
                f"| `{q['reason_code']}` | `{q['severity']}` | {q['total_items']} | "
                f"{q['open_items']} | {q['under_review_items']} | {q['resolved_items']} | "
                f"{q['rejected_items']} | {_fmt(q['median_resolution_hours'])} |"
            )

    lines.extend(
        [
            "",
            "## 4. Batch QC (`reporting.v_batch_qc`)",
            "",
        ]
    )

    if not snapshot.batch_qc_rows:
        lines.append("_No batch QC supplied._")
    else:
        lines.extend(
            [
                "Status is worked out from each batch's own checks. A failed check affects only the results it covers.",
                "",
                "| Batch | Instrument | Status | Checks Failed | Which | Released | Flagged | Held |",
                "| --- | --- | --- | ---: | --- | ---: | ---: | ---: |",
            ]
        )
        for b in snapshot.batch_qc_rows:
            lines.append(
                f"| `{b['batch_code']}` | {b['instrument_type']} | `{b['qc_status']}` | "
                f"{b['checks_failed']} of {b['checks_run']} | {_fmt(b['failed_checks'])} | "
                f"{b['results_released']} | {b['results_flagged']} | {b['results_held']} |"
            )

    lines.extend(
        [
            "",
            "## 5. Lab Turnaround Time (TAT) & SLA Compliance (`reporting.v_lab_turnaround_sla`)",
            "",
        ]
    )

    if not snapshot.tat_sla_rows:
        lines.append("_No released samples with turnaround timestamps._")
    else:
        lines.extend(
            [
                (
                    "| Matrix | Priority | SLA (h) | Released | Median TAT (h) | P90 TAT (h) | "
                    "Analytical / Review / Release (h) | SLA Met % | Rerun Rate % |"
                ),
                "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |",
            ]
        )
        for t in snapshot.tat_sla_rows:
            stage = (
                f"{t['median_analytical_hours']} / "
                f"{t['median_review_wait_hours']} / "
                f"{t['median_release_lag_hours']}"
            )
            lines.append(
                f"| `{t['matrix']}` | `{t['priority']}` | {t['sla_hours']} | "
                f"{t['released_samples']} | {t['median_tat_hours']} | {t['p90_tat_hours']} | "
                f"{stage} | {t['sla_met_pct']}% | {t['rerun_rate_pct']}% |"
            )

    lines.extend(
        [
            "",
            "## 6. Rerun Bottleneck Attribution (`reporting.v_rerun_bottleneck_attribution`)",
            "",
        ]
    )

    if not snapshot.rerun_attribution_rows:
        lines.append("_No rerun attribution data available._")
    else:
        lines.extend(
            [
                (
                    "| Matrix | Priority | Pass Group | Samples | Median TAT (h) | P90 TAT (h) | "
                    "SLA Breaches | SLA Breach % | Avg Reruns |"
                ),
                "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for a in snapshot.rerun_attribution_rows:
            lines.append(
                f"| `{a['matrix']}` | `{a['priority']}` | `{a['pass_group']}` | "
                f"{a['sample_count']} | {a['median_tat_hours']} | {a['p90_tat_hours']} | "
                f"{a['sla_breach_count']} | {a['sla_breach_pct']}% | {a['avg_reruns']} |"
            )

    lines.extend(
        [
            "",
            "## 7. Governance & Scope Caveats",
            "",
            "- Regulatory thresholds are published Health Canada *Guidelines for Canadian Drinking Water Quality* (Dec 2025).",
            "- Batch QC records and turnaround times come only from the synthetic dataset. Imported public monitoring data has neither, and nothing is filled in for it. No proprietary or private clinical data is used.",
            "- A guideline is applied only when its matrix matches the sample's.",
            "- Results held by batch QC are kept out of `reporting.v_compliance_summary` and tracked in `validated.quarantine_queue`. Exceedance rates can shift until they are reviewed, because the counts are smaller.",
            "",
        ]
    )
    return "\n".join(lines)


def generate_markdown_report(conn: Any) -> str:
    """Convenience helper: query reporting views and render Markdown report."""
    return render_markdown_report(fetch_report_snapshot(conn))
