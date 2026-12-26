"""Seeded synthetic BC public-health water-lab dataset & operational generator.

Produces reproducible raw monitoring rows, analytical batches, QC controls, and
lab turnaround timestamps modeled on Health Canada Drinking Water Quality Guidelines
and BC public water-monitoring structure. Explicitly synthetic—no real
clinical/client data.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from labpipe.analysis.qc_rules import evaluate_blank, evaluate_duplicate, evaluate_recovery
from labpipe.pipeline.guidelines import HEALTH_CANADA_GCDWQ_2025, primary_guideline_map

ANALYTE_CONFIG: tuple[dict[str, object], ...] = (
    {
        "code": "AS_TOT",
        "name": "Arsenic Total",
        "instrument": "ICP-MS",
        "method": "EPA-200.8",
        "unit": "mg/L",
        "base_lor": Decimal("0.0010"),
        "required_lor": Decimal("0.0020"),
        "typical_mean": Decimal("0.0035"),
    },
    {
        "code": "PB_TOT",
        "name": "Lead Total",
        "instrument": "ICP-MS",
        "method": "EPA-200.8",
        "unit": "mg/L",
        "base_lor": Decimal("0.0005"),
        "required_lor": Decimal("0.0010"),
        "typical_mean": Decimal("0.0018"),
    },
    {
        "code": "MN_TOT",
        "name": "Manganese Total",
        "instrument": "ICP-MS",
        "method": "EPA-200.8",
        "unit": "mg/L",
        "base_lor": Decimal("0.0020"),
        "required_lor": Decimal("0.0050"),
        "typical_mean": Decimal("0.0350"),
    },
    {
        "code": "CU_TOT",
        "name": "Copper Total",
        "instrument": "ICP-OES",
        "method": "EPA-200.7",
        "unit": "mg/L",
        "base_lor": Decimal("0.0050"),
        "required_lor": Decimal("0.0100"),
        "typical_mean": Decimal("0.1800"),
    },
    {
        "code": "FE_TOT",
        "name": "Iron Total",
        "instrument": "ICP-OES",
        "method": "EPA-200.7",
        "unit": "mg/L",
        "base_lor": Decimal("0.0100"),
        "required_lor": Decimal("0.0200"),
        "typical_mean": Decimal("0.0650"),
    },
    {
        "code": "NO3_N",
        "name": "Nitrate (as N)",
        "instrument": "ION-CHROMATOGRAPHY",
        "method": "EPA-300.0",
        "unit": "mg/L",
        "base_lor": Decimal("0.0500"),
        "required_lor": Decimal("0.1000"),
        "typical_mean": Decimal("2.4000"),
    },
)

HEALTH_REGIONS: tuple[str, ...] = (
    "Lower Mainland",
    "Vancouver Island",
    "Interior",
    "Northern",
)


@dataclass(frozen=True)
class SyntheticBatchSpec:
    batch_code: str
    instrument_type: str
    method_code: str
    analyst_role: str
    run_started_at: datetime
    run_completed_at: datetime
    qc_status: str
    qc_notes: str


@dataclass(frozen=True)
class SyntheticQcSpec:
    batch_code: str
    control_type: str
    analyte_code: str
    expected_value: Decimal | None
    measured_value: Decimal
    duplicate_value: Decimal | None
    lor_value: Decimal
    unit: str
    recovery_pct: Decimal | None
    rpd_pct: Decimal | None
    evaluation_basis: str
    passed: bool


@dataclass(frozen=True)
class SyntheticSampleSpec:
    sample_code: str
    station_code: str
    health_region: str
    matrix: str
    priority: str
    sla_hours: Decimal | None
    collected_at: datetime
    received_at: datetime | None
    analyzed_at: datetime | None
    reviewed_at: datetime | None
    released_at: datetime | None
    rerun_count: int


@dataclass(frozen=True)
class RawResultRow:
    source_row_num: int
    station_code: str | None
    sample_code: str | None
    matrix: str | None
    analyte_raw: str | None
    result_raw: str | None
    qualifier_raw: str | None
    lor_raw: str | None
    unit_raw: str | None
    collected_at_raw: str | None
    method_raw: str | None
    batch_code: str | None  # None = source supplies no batch QC
    dilution_factor: Decimal = Decimal("1.0")


@dataclass(frozen=True)
class SyntheticDataset:
    source_name: str
    source_license: str
    batches: tuple[SyntheticBatchSpec, ...]
    qc_controls: tuple[SyntheticQcSpec, ...]
    samples: tuple[SyntheticSampleSpec, ...]
    raw_rows: tuple[RawResultRow, ...]


def generate_synthetic_lab_dataset(
    *,
    seed: int = 20261225,
    n_samples: int = 36,
    start_time: datetime | None = None,
) -> SyntheticDataset:
    """Generate a deterministic BC drinking-water lab dataset with realistic edge cases.

    Built-in test conditions exercised across the pipeline and reporting views:
    - Non-detects (<LOR), unit conversion (ug/L -> mg/L), and MAC/AO exceedances.
    - Dilution-driven elevated LORs where reported_lor > guideline (inconclusive <LOR).
    - Both duplicate QC regimes: rpd_above_lor (>= 5x LOR) and abs_diff_near_lor (< 5x LOR).
    - One intentionally failed analytical batch (blank contamination + bad CCV recovery)
      to verify QC_BATCH_FAILED quarantine handling.
    - Intentional dirty raw rows: missing sample_code, invalid numeric value, incompatible
      unit, and duplicate sample+analyte row.
    - One small-cell region ('Northern' with 3 samples < 5) to exercise FIPPA suppression.
    - Realistic lab turnaround timestamps across standard (48h) and rush (24h) SLAs where
      rerun samples drive SLA breaches.
    """
    rng = random.Random(seed)
    t0 = start_time or datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    guidelines = primary_guideline_map(HEALTH_CANADA_GCDWQ_2025)

    # 1. Analytical batches (3 passing + 1 failing batch)
    batch_defs = [
        ("BATCH-ICPMS-001", "ICP-MS", "EPA-200.8", "pass", "All blanks, LCS, CCV, duplicates pass"),
        ("BATCH-ICPOES-001", "ICP-OES", "EPA-200.7", "pass", "All batch QC within control limits"),
        ("BATCH-IC-001", "ION-CHROMATOGRAPHY", "EPA-300.0", "pass", "IC calibration & QC passed"),
        (
            "BATCH-ICPMS-FAIL",
            "ICP-MS",
            "EPA-200.8",
            "fail",
            "Method blank exceeded LOR and CCV recovery drifted to 132%",
        ),
    ]
    batches: list[SyntheticBatchSpec] = []
    for idx, (code, inst, method, status, notes) in enumerate(batch_defs):
        started = t0 + timedelta(hours=idx * 4)
        batches.append(
            SyntheticBatchSpec(
                batch_code=code,
                instrument_type=inst,
                method_code=method,
                analyst_role="lab_analyst",
                run_started_at=started,
                run_completed_at=started + timedelta(hours=5),
                qc_status=status,
                qc_notes=notes,
            )
        )

    # 2. QC controls covering blank, LCS/CCV recovery, rpd_above_lor, and abs_diff_near_lor
    qc_controls: list[SyntheticQcSpec] = []
    for cfg in ANALYTE_CONFIG:
        code = str(cfg["code"])
        unit = str(cfg["unit"])
        lor = Decimal(str(cfg["base_lor"]))
        inst = str(cfg["instrument"])
        pass_batch = {
            "ICP-MS": "BATCH-ICPMS-001",
            "ICP-OES": "BATCH-ICPOES-001",
            "ION-CHROMATOGRAPHY": "BATCH-IC-001",
        }[inst]

        # Clean blank
        blank_meas = (lor * Decimal("0.20")).quantize(Decimal("0.000001"))
        ev_blank = evaluate_blank(blank_meas, lor)
        qc_controls.append(
            SyntheticQcSpec(
                batch_code=pass_batch,
                control_type="blank",
                analyte_code=code,
                expected_value=Decimal(0),
                measured_value=blank_meas,
                duplicate_value=None,
                lor_value=lor,
                unit=unit,
                recovery_pct=None,
                rpd_pct=None,
                evaluation_basis=ev_blank.evaluation_basis,
                passed=ev_blank.passed,
            )
        )

        # Clean LCS recovery
        lcs_exp = (lor * Decimal(20)).quantize(Decimal("0.000001"))
        lcs_meas = (lcs_exp * Decimal(str(round(rng.uniform(0.92, 1.08), 3)))).quantize(
            Decimal("0.000001")
        )
        ev_lcs = evaluate_recovery(lcs_exp, lcs_meas)
        qc_controls.append(
            SyntheticQcSpec(
                batch_code=pass_batch,
                control_type="lcs",
                analyte_code=code,
                expected_value=lcs_exp,
                measured_value=lcs_meas,
                duplicate_value=None,
                lor_value=lor,
                unit=unit,
                recovery_pct=ev_lcs.recovery_pct,
                rpd_pct=None,
                evaluation_basis=ev_lcs.evaluation_basis,
                passed=ev_lcs.passed,
            )
        )

        # Duplicate well above LOR (triggers rpd_above_lor)
        dup_high_a = (lor * Decimal(15)).quantize(Decimal("0.000001"))
        dup_high_b = (dup_high_a * Decimal("1.06")).quantize(Decimal("0.000001"))
        ev_dup_high = evaluate_duplicate(dup_high_a, dup_high_b, lor)
        qc_controls.append(
            SyntheticQcSpec(
                batch_code=pass_batch,
                control_type="lab_duplicate",
                analyte_code=code,
                expected_value=None,
                measured_value=dup_high_a,
                duplicate_value=dup_high_b,
                lor_value=lor,
                unit=unit,
                recovery_pct=None,
                rpd_pct=ev_dup_high.rpd_pct,
                evaluation_basis=ev_dup_high.evaluation_basis,
                passed=ev_dup_high.passed,
            )
        )

        # Duplicate near LOR (triggers abs_diff_near_lor, where RPD would exceed 20%!)
        dup_near_a = (lor * Decimal("1.5")).quantize(Decimal("0.000001"))
        dup_near_b = (lor * Decimal("2.4")).quantize(Decimal("0.000001"))
        ev_dup_near = evaluate_duplicate(dup_near_a, dup_near_b, lor)
        qc_controls.append(
            SyntheticQcSpec(
                batch_code=pass_batch,
                control_type="lab_duplicate",
                analyte_code=code,
                expected_value=None,
                measured_value=dup_near_a,
                duplicate_value=dup_near_b,
                lor_value=lor,
                unit=unit,
                recovery_pct=None,
                rpd_pct=ev_dup_near.rpd_pct,
                evaluation_basis=ev_dup_near.evaluation_basis,
                passed=ev_dup_near.passed,
            )
        )

    # Failed batch QC controls (Arsenic blank contamination + CCV drift)
    as_lor = Decimal("0.0010")
    fail_blank = evaluate_blank(Decimal("0.0025"), as_lor)
    fail_ccv = evaluate_recovery(Decimal("0.0200"), Decimal("0.0264"))
    qc_controls.extend(
        [
            SyntheticQcSpec(
                batch_code="BATCH-ICPMS-FAIL",
                control_type="blank",
                analyte_code="AS_TOT",
                expected_value=Decimal(0),
                measured_value=Decimal("0.0025"),
                duplicate_value=None,
                lor_value=as_lor,
                unit="mg/L",
                recovery_pct=None,
                rpd_pct=None,
                evaluation_basis=fail_blank.evaluation_basis,
                passed=fail_blank.passed,
            ),
            SyntheticQcSpec(
                batch_code="BATCH-ICPMS-FAIL",
                control_type="ccv",
                analyte_code="AS_TOT",
                expected_value=Decimal("0.0200"),
                measured_value=Decimal("0.0264"),
                duplicate_value=None,
                lor_value=as_lor,
                unit="mg/L",
                recovery_pct=fail_ccv.recovery_pct,
                rpd_pct=None,
                evaluation_basis=fail_ccv.evaluation_basis,
                passed=fail_ccv.passed,
            ),
        ]
    )

    # 3. Samples: keep 'Northern' intentionally at 3 samples (< 5) to exercise FIPPA suppression
    samples: list[SyntheticSampleSpec] = []
    for i in range(1, n_samples + 1):
        if i <= 3:
            region = "Northern"
        else:
            region = HEALTH_REGIONS[(i - 4) % 3]
        priority = "rush" if i % 4 == 0 else "standard"
        sla_hours = Decimal("24.0") if priority == "rush" else Decimal("48.0")
        is_rerun = i % 5 == 0
        rerun_count = rng.choice([1, 2]) if is_rerun else 0

        collected = t0 + timedelta(hours=i * 3)
        received = collected + timedelta(hours=rng.randint(2, 6))

        if priority == "rush":
            ana_h = rng.randint(20, 28) if is_rerun else rng.randint(6, 12)
            rev_h = rng.randint(6, 10) if is_rerun else rng.randint(2, 5)
            rel_h = rng.randint(2, 4) if is_rerun else rng.randint(1, 2)
        else:
            ana_h = rng.randint(36, 48) if is_rerun else rng.randint(10, 22)
            rev_h = rng.randint(12, 20) if is_rerun else rng.randint(4, 10)
            rel_h = rng.randint(3, 6) if is_rerun else rng.randint(1, 3)

        analyzed = received + timedelta(hours=ana_h)
        reviewed = analyzed + timedelta(hours=rev_h)
        released = reviewed + timedelta(hours=rel_h)

        samples.append(
            SyntheticSampleSpec(
                sample_code=f"BC-DW-{i:04d}",
                station_code=f"ST-{region[:3].upper()}-{(i % 6) + 1:02d}",
                health_region=region,
                matrix="drinking_water",
                priority=priority,
                sla_hours=sla_hours,
                collected_at=collected,
                received_at=received,
                analyzed_at=analyzed,
                reviewed_at=reviewed,
                released_at=released,
                rerun_count=rerun_count,
            )
        )

    # 4. Raw analytical rows (clean + realistic edge cases)
    raw_rows: list[RawResultRow] = []
    row_num = 1
    for s_idx, sample in enumerate(samples):
        for cfg in ANALYTE_CONFIG:
            code = str(cfg["code"])
            unit = str(cfg["unit"])
            base_lor = Decimal(str(cfg["base_lor"]))
            typical = Decimal(str(cfg["typical_mean"]))
            inst = str(cfg["instrument"])
            method = str(cfg["method"])
            guideline = guidelines[code]

            batch_code = {
                "ICP-MS": "BATCH-ICPMS-001",
                "ICP-OES": "BATCH-ICPOES-001",
                "ION-CHROMATOGRAPHY": "BATCH-IC-001",
            }[inst]

            # Route last sample's Arsenic through the failed batch
            if s_idx == len(samples) - 1 and code == "AS_TOT":
                batch_code = "BATCH-ICPMS-FAIL"

            # Dilution-elevated LOR above MAC on sample index 7 for Lead (inconclusive <LOR)
            if s_idx == 7 and code == "PB_TOT":
                raw_rows.append(
                    RawResultRow(
                        source_row_num=row_num,
                        station_code=sample.station_code,
                        sample_code=sample.sample_code,
                        matrix=sample.matrix,
                        analyte_raw=code,
                        result_raw="<0.0100",
                        qualifier_raw="<LOR",
                        lor_raw="0.0100",
                        unit_raw=unit,
                        collected_at_raw=sample.collected_at.isoformat(),
                        method_raw=method,
                        batch_code=batch_code,
                        dilution_factor=Decimal("20.0"),
                    )
                )
                row_num += 1
                continue

            # Exercise ug/L -> mg/L unit normalization on every 6th Arsenic result
            use_ug_l = code == "AS_TOT" and s_idx % 6 == 2
            roll = rng.random()
            if roll < 0.30:
                # Non-detect (<LOR)
                lor_out = base_lor * Decimal(1000) if use_ug_l else base_lor
                raw_rows.append(
                    RawResultRow(
                        source_row_num=row_num,
                        station_code=sample.station_code,
                        sample_code=sample.sample_code,
                        matrix=sample.matrix,
                        analyte_raw=code,
                        result_raw=f"<{lor_out:.4f}",
                        qualifier_raw="<LOR",
                        lor_raw=f"{lor_out:.4f}",
                        unit_raw="ug/L" if use_ug_l else unit,
                        collected_at_raw=sample.collected_at.isoformat(),
                        method_raw=method,
                        batch_code=batch_code,
                    )
                )
            elif roll < 0.44:
                # Exceedance above guideline threshold
                val = (
                    guideline.threshold_value * Decimal(str(round(rng.uniform(1.15, 2.20), 3)))
                ).quantize(Decimal("0.0001"))
                val_out = val * Decimal(1000) if use_ug_l else val
                lor_out = base_lor * Decimal(1000) if use_ug_l else base_lor
                raw_rows.append(
                    RawResultRow(
                        source_row_num=row_num,
                        station_code=sample.station_code,
                        sample_code=sample.sample_code,
                        matrix=sample.matrix,
                        analyte_raw=code,
                        result_raw=f"{val_out:.4f}",
                        qualifier_raw="",
                        lor_raw=f"{lor_out:.4f}",
                        unit_raw="ug/L" if use_ug_l else unit,
                        collected_at_raw=sample.collected_at.isoformat(),
                        method_raw=method,
                        batch_code=batch_code,
                    )
                )
            else:
                # Normal detected compliant concentration
                val = max(
                    base_lor * Decimal("1.1"),
                    (typical * Decimal(str(round(rng.uniform(0.35, 1.30), 3)))),
                ).quantize(Decimal("0.0001"))
                val = min(val, (guideline.threshold_value * Decimal("0.92")).quantize(Decimal("0.0001")))
                val_out = val * Decimal(1000) if use_ug_l else val
                lor_out = base_lor * Decimal(1000) if use_ug_l else base_lor
                raw_rows.append(
                    RawResultRow(
                        source_row_num=row_num,
                        station_code=sample.station_code,
                        sample_code=sample.sample_code,
                        matrix=sample.matrix,
                        analyte_raw=code,
                        result_raw=f"{val_out:.4f}",
                        qualifier_raw="",
                        lor_raw=f"{lor_out:.4f}",
                        unit_raw="ug/L" if use_ug_l else unit,
                        collected_at_raw=sample.collected_at.isoformat(),
                        method_raw=method,
                        batch_code=batch_code,
                    )
                )
            row_num += 1

    # 5. Four intentional data-quality failure rows to exercise quarantine_queue
    dirty_rows = [
        RawResultRow(
            source_row_num=row_num,
            station_code="ST-LOW-01",
            sample_code="",  # MISSING_REQUIRED_FIELD
            matrix="drinking_water",
            analyte_raw="AS_TOT",
            result_raw="0.0040",
            qualifier_raw="",
            lor_raw="0.0010",
            unit_raw="mg/L",
            collected_at_raw=t0.isoformat(),
            method_raw="EPA-200.8",
            batch_code="BATCH-ICPMS-001",
        ),
        RawResultRow(
            source_row_num=row_num + 1,
            station_code="ST-LOW-01",
            sample_code=samples[0].sample_code,
            matrix="drinking_water",
            analyte_raw="CU_TOT",
            result_raw="N/A_INSTRUMENT_ERR",  # INVALID_NUMERIC_VALUE
            qualifier_raw="",
            lor_raw="0.0050",
            unit_raw="mg/L",
            collected_at_raw=samples[0].collected_at.isoformat(),
            method_raw="EPA-200.7",
            batch_code="BATCH-ICPOES-001",
        ),
        RawResultRow(
            source_row_num=row_num + 2,
            station_code="ST-LOW-01",
            sample_code=samples[1].sample_code,
            matrix="drinking_water",
            analyte_raw="PB_TOT",
            result_raw="2.5",
            qualifier_raw="",
            lor_raw="0.5",
            unit_raw="mg/kg",  # UNIT_MISMATCH for water
            collected_at_raw=samples[1].collected_at.isoformat(),
            method_raw="EPA-200.8",
            batch_code="BATCH-ICPMS-001",
        ),
        RawResultRow(
            source_row_num=row_num + 3,
            station_code=samples[2].station_code,
            sample_code=samples[2].sample_code,
            matrix="drinking_water",
            analyte_raw="AS_TOT",  # DUPLICATE_SAMPLE_ANALYTE (already present above)
            result_raw="0.0030",
            qualifier_raw="",
            lor_raw="0.0010",
            unit_raw="mg/L",
            collected_at_raw=samples[2].collected_at.isoformat(),
            method_raw="EPA-200.8",
            batch_code="BATCH-ICPMS-001",
        ),
    ]
    raw_rows.extend(dirty_rows)

    return SyntheticDataset(
        source_name="bc_drinking_water_synthetic_v1",
        source_license="Synthetic (modeled on Health Canada GCDWQ 2025 & BC EnMoDs structure)",
        batches=tuple(batches),
        qc_controls=tuple(qc_controls),
        samples=tuple(samples),
        raw_rows=tuple(raw_rows),
    )
