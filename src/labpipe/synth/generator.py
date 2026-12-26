"""Seeded synthetic BC public-health water-lab dataset & operational generator.

Produces reproducible raw monitoring rows, analytical batches, QC controls, and
lab turnaround timestamps modeled on Health Canada Drinking Water Quality Guidelines
and BC public water-monitoring structure. Explicitly synthetic—no real
clinical/client data.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from labpipe.analysis.batch_qc import QcControl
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


@dataclass(frozen=True)
class SyntheticQcSpec:
    batch_code: str
    unit: str
    control: QcControl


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
    run_position: int | None = None


@dataclass(frozen=True)
class SyntheticDataset:
    source_name: str
    source_license: str
    batches: tuple[SyntheticBatchSpec, ...]
    qc_controls: tuple[SyntheticQcSpec, ...]
    samples: tuple[SyntheticSampleSpec, ...]
    raw_rows: tuple[RawResultRow, ...]


BATCH_SIZE = 20
CCV_EVERY = 10
FIRST_SAMPLE_POSITION = 4  # after the ICV (1), method blank (2) and LCS (3)

_INSTRUMENT_CODES = {
    "ICP-MS": ("ICPMS", "EPA-200.8"),
    "ICP-OES": ("ICPOES", "EPA-200.7"),
    "ION-CHROMATOGRAPHY": ("IC", "EPA-300.0"),
}


def _batch_code(instrument: str, sample_index: int) -> str:
    return f"BATCH-{_INSTRUMENT_CODES[instrument][0]}-{sample_index // BATCH_SIZE + 1:03d}"


def _sample_position(sample_index: int) -> int:
    """Run position within the batch, leaving a slot for a CCV after every 10 samples."""
    k = sample_index % BATCH_SIZE
    return FIRST_SAMPLE_POSITION + k + k // CCV_EVERY


def _ccv_positions(samples_in_batch: int) -> list[int]:
    """One CCV after every 10 samples, and one to close the run."""
    ends = list(range(CCV_EVERY, samples_in_batch, CCV_EVERY)) + [samples_in_batch]
    return [_sample_position(n - 1) + 1 for n in ends]


def _qc_for_batch(
    batch_code: str,
    cfg: dict[str, object],
    sample_codes: list[str],
    lcs_recovery: Decimal,
    *,
    has_problems: bool,
) -> list[SyntheticQcSpec]:
    """QC measurements for one analyte in one batch. Pass or fail is decided at ingest."""
    code, unit = str(cfg["code"]), str(cfg["unit"])
    lor = Decimal(str(cfg["base_lor"]))
    known = lor * 20
    ccvs = _ccv_positions(len(sample_codes))

    def control(kind: str, measured: Decimal, **kw: object) -> QcControl:
        return QcControl(kind, code, measured.quantize(Decimal("0.000001")), lor, **kw)

    controls = [
        control("icv", known * Decimal("1.01"), expected_value=known, run_position=1),
        control("blank", lor * Decimal("0.2"), expected_value=Decimal(0), run_position=2),
        control("lcs", known * lcs_recovery, expected_value=known, run_position=3),
        *(
            control("ccv", known * Decimal("0.98"), expected_value=known, run_position=pos)
            for pos in ccvs
        ),
        # Duplicates in both regimes: well above the LOR (RPD) and near it (absolute difference)
        control(
            "lab_duplicate",
            lor * 15,
            duplicate_value=lor * 15 * Decimal("1.06"),
            parent_sample_code=sample_codes[0],
        ),
        control(
            "lab_duplicate",
            lor * Decimal("1.5"),
            duplicate_value=lor * Decimal("2.4"),
            parent_sample_code=sample_codes[-1],
        ),
        *(
            control(
                kind, known * recovery, expected_value=known, parent_sample_code=sample_codes[0]
            )
            for kind, recovery in (("ms", Decimal("0.95")), ("msd", Decimal("0.97")))
        ),
    ]
    if has_problems:
        # Arsenic: the closing CCV drifts high. Lead: contaminated blank.
        # Copper: low spike recovery in one sample.
        faults = {
            "AS_TOT": ("ccv", ccvs[-1], known * Decimal("1.32")),
            "PB_TOT": ("blank", 2, lor * Decimal("1.2")),
            "CU_TOT": ("ms", None, known * Decimal("0.70")),
        }
        if code in faults:
            kind, position, measured = faults[code]
            controls = [
                replace(c, measured_value=measured.quantize(Decimal("0.000001")))
                if c.control_type == kind and c.run_position == position
                else c
                for c in controls
            ]
    return [SyntheticQcSpec(batch_code, unit, c) for c in controls]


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
    - Batches of up to 20 samples with an ICV, method blank, LCS, a CCV every 10 samples,
      duplicates and matrix spikes. The second batch has three planted problems: arsenic's
      closing CCV reads high, lead's blank is contaminated, and one copper spike recovers low.
    - Intentional dirty raw rows: missing sample_code, invalid numeric value, incompatible
      unit, and duplicate sample+analyte row.
    - One small-cell region ('Northern' with 3 samples < 5) to exercise FIPPA suppression.
    - Realistic lab turnaround timestamps across standard (48h) and rush (24h) SLAs where
      rerun samples drive SLA breaches.
    """
    rng = random.Random(seed)
    t0 = start_time or datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    guidelines = primary_guideline_map(HEALTH_CANADA_GCDWQ_2025)

    # 1. Analytical batches, up to 20 samples each. QC status is decided at ingest.
    batches: list[SyntheticBatchSpec] = []
    for first in range(0, n_samples, BATCH_SIZE):
        for instrument, (_, method) in _INSTRUMENT_CODES.items():
            started = t0 + timedelta(hours=len(batches) * 4)
            batches.append(
                SyntheticBatchSpec(
                    batch_code=_batch_code(instrument, first),
                    instrument_type=instrument,
                    method_code=method,
                    analyst_role="lab_analyst",
                    run_started_at=started,
                    run_completed_at=started + timedelta(hours=5),
                )
            )

    # 2. QC measurements for every analyte in every batch
    first_batch_lcs = {
        str(cfg["code"]): Decimal(str(round(rng.uniform(0.92, 1.08), 3))) for cfg in ANALYTE_CONFIG
    }
    qc_controls: list[SyntheticQcSpec] = []
    for first in range(0, n_samples, BATCH_SIZE):
        codes = [f"BC-DW-{i + 1:04d}" for i in range(first, min(first + BATCH_SIZE, n_samples))]
        for cfg in ANALYTE_CONFIG:
            qc_controls.extend(
                _qc_for_batch(
                    _batch_code(str(cfg["instrument"]), first),
                    cfg,
                    codes,
                    first_batch_lcs[str(cfg["code"])],
                    has_problems=first == BATCH_SIZE,
                )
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

            batch_code = _batch_code(inst, s_idx)
            run_position = _sample_position(s_idx)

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
                        run_position=run_position,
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
                        run_position=run_position,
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
                        run_position=run_position,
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
                        run_position=run_position,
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
