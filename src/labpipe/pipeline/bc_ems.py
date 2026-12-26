"""BC EMS / EnMoDs water-quality CSV adapter for lab-data-pipeline.

Reads CSV exports following the Province of British Columbia Environmental Monitoring
System (EMS) / EnMoDs column conventions (as exposed by bcgov/rems & bcgov/renmods
under the Open Government Licence - British Columbia) and adapts them into the
pipeline's raw-row and sample contract.

Public monitoring exports carry no lab batch QC or turnaround times, so none are added:
batch, QC result, received time and SLA stay empty. A region or matrix the file doesn't
state is recorded as "Not stated" / "other" rather than guessed.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from labpipe.analysis.qc_rules import unit_factor
from labpipe.synth.generator import RawResultRow, SyntheticDataset, SyntheticSampleSpec

NOT_STATED = "Not stated"
KNOWN_MATRICES = frozenset(
    {"drinking_water", "surface_water", "groundwater", "wastewater", "soil", "food", "other"}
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


def _parse_collection_dt(raw: str) -> datetime | None:
    """Parse COLLECTION_START, or return None if it is blank or unreadable."""
    text = raw.strip().replace("/", "-")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _lor_in_result_unit(mdl_raw: str, mdl_unit: str, unit: str) -> str:
    """Express METHOD_DETECTION_LIMIT in the result's unit; EMS often reports them differently.

    Returns "" when the two units can't be reconciled, so the row is never judged
    against a detection limit in the wrong unit.
    """
    if not mdl_raw or not mdl_unit or mdl_unit == unit:
        return mdl_raw
    mdl_factor, factor = unit_factor(mdl_unit, "mg/L"), unit_factor(unit, "mg/L")
    if mdl_factor is None or factor is None:
        return ""
    try:
        return format((Decimal(mdl_raw) * mdl_factor / factor).normalize(), "f")
    except InvalidOperation:
        return mdl_raw


def load_bc_ems_csv(
    csv_path: Path,
    *,
    source_name: str = "bc_ems_csv_import",
    source_license: str = NOT_STATED,
) -> SyntheticDataset:
    """Parse a BC EMS / EnMoDs-formatted CSV into a pipeline-ready dataset.

    - Non-detects place '<' in RESULT_LETTER while RESULT holds the detection limit.
    - Unrecognized parameters and units are kept verbatim so ingest quarantines them.
    - A sample with no readable collection date isn't registered, so its rows are
      quarantined rather than given a date.
    - HEALTH_REGION and MATRIX are optional extra columns, not part of a standard export.
    """
    raw_rows: list[RawResultRow] = []
    samples_by_code: dict[str, SyntheticSampleSpec] = {}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        for idx, rec in enumerate(csv.DictReader(fh), start=1):

            def col(name: str, _rec: dict[str, str | None] = rec) -> str:
                return (_rec.get(name) or "").strip()

            ems_id, req_id = col("EMS_ID"), col("REQUISITION_ID")
            sample_code = "-".join(part for part in (ems_id, req_id) if part)
            matrix = col("MATRIX") if col("MATRIX") in KNOWN_MATRICES else "other"
            param_raw = col("PARAMETER")
            letter, result, unit = col("RESULT_LETTER"), col("RESULT"), col("UNIT")
            non_detect = letter == "<"

            collected = _parse_collection_dt(col("COLLECTION_START"))
            if sample_code and collected and sample_code not in samples_by_code:
                samples_by_code[sample_code] = SyntheticSampleSpec(
                    sample_code=sample_code,
                    station_code=ems_id or NOT_STATED,
                    health_region=col("HEALTH_REGION") or NOT_STATED,
                    matrix=matrix,
                    priority="standard",
                    sla_hours=None,
                    collected_at=collected,
                    received_at=None,
                    analyzed_at=None,
                    reviewed_at=None,
                    released_at=None,
                    rerun_count=0,
                )

            lor_raw = _lor_in_result_unit(col("METHOD_DETECTION_LIMIT"), col("MDL_UNIT"), unit)
            if non_detect and result and not result.startswith("<"):
                result = f"<{result}"

            raw_rows.append(
                RawResultRow(
                    source_row_num=idx,
                    station_code=ems_id or None,
                    sample_code=sample_code or None,
                    matrix=matrix,
                    analyte_raw=BC_EMS_PARAMETER_MAP.get(param_raw.lower(), param_raw) or None,
                    result_raw=result or None,
                    qualifier_raw=("<LOR" if non_detect else letter) or None,
                    lor_raw=lor_raw or None,
                    unit_raw=unit or None,
                    collected_at_raw=col("COLLECTION_START") or None,
                    method_raw=col("ANALYTICAL_METHOD") or None,
                    batch_code=None,
                )
            )

    return SyntheticDataset(
        source_name=source_name,
        source_license=source_license,
        batches=(),
        qc_controls=(),
        samples=tuple(samples_by_code.values()),
        raw_rows=tuple(raw_rows),
    )
