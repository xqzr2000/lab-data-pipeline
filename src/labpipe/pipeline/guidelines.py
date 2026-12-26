"""Published Health Canada Drinking Water Quality Guidelines (public reference data).

BC Health Authorities administer the Drinking Water Protection Act using Health Canada's
Guidelines for Canadian Drinking Water Quality (Summary Tables, December 2025 / January 2026).
All values below are public regulatory thresholds, never employer data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

GUIDELINE_SET_NAME = "Health Canada GCDWQ 2025"
GUIDELINE_CITATION = (
    "Health Canada, Guidelines for Canadian Drinking Water Quality - Summary Tables (Dec 2025)"
)


@dataclass(frozen=True)
class GuidelineSpec:
    analyte_code: str
    analyte_name: str
    matrix: str
    limit_type: str  # MAC, AO, OG
    threshold_value: Decimal
    unit: str
    effective_date: date
    guideline_set: str = GUIDELINE_SET_NAME
    source_citation: str = GUIDELINE_CITATION


HEALTH_CANADA_GCDWQ_2025: tuple[GuidelineSpec, ...] = (
    GuidelineSpec(
        analyte_code="AS_TOT",
        analyte_name="Arsenic Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("0.010"),
        unit="mg/L",
        effective_date=date(2006, 5, 1),
    ),
    GuidelineSpec(
        analyte_code="PB_TOT",
        analyte_name="Lead Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("0.005"),
        unit="mg/L",
        effective_date=date(2019, 3, 1),
    ),
    GuidelineSpec(
        analyte_code="MN_TOT",
        analyte_name="Manganese Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("0.120"),
        unit="mg/L",
        effective_date=date(2019, 5, 1),
    ),
    GuidelineSpec(
        analyte_code="MN_TOT",
        analyte_name="Manganese Total",
        matrix="drinking_water",
        limit_type="AO",
        threshold_value=Decimal("0.020"),
        unit="mg/L",
        effective_date=date(2019, 5, 1),
    ),
    GuidelineSpec(
        analyte_code="CU_TOT",
        analyte_name="Copper Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("2.000"),
        unit="mg/L",
        effective_date=date(2019, 6, 1),
    ),
    GuidelineSpec(
        analyte_code="CU_TOT",
        analyte_name="Copper Total",
        matrix="drinking_water",
        limit_type="AO",
        threshold_value=Decimal("1.000"),
        unit="mg/L",
        effective_date=date(2019, 6, 1),
    ),
    GuidelineSpec(
        analyte_code="CR_TOT",
        analyte_name="Chromium Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("0.050"),
        unit="mg/L",
        effective_date=date(2018, 8, 1),
    ),
    GuidelineSpec(
        analyte_code="U_TOT",
        analyte_name="Uranium Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("0.020"),
        unit="mg/L",
        effective_date=date(2019, 1, 1),
    ),
    GuidelineSpec(
        analyte_code="FE_TOT",
        analyte_name="Iron Total",
        matrix="drinking_water",
        limit_type="AO",
        threshold_value=Decimal("0.100"),
        unit="mg/L",
        effective_date=date(2024, 12, 1),
    ),
    GuidelineSpec(
        analyte_code="NO3_N",
        analyte_name="Nitrate (as N)",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("10.000"),
        unit="mg/L",
        effective_date=date(2013, 6, 1),
    ),
    GuidelineSpec(
        analyte_code="F_TOT",
        analyte_name="Fluoride Total",
        matrix="drinking_water",
        limit_type="MAC",
        threshold_value=Decimal("1.500"),
        unit="mg/L",
        effective_date=date(2010, 12, 1),
    ),
    GuidelineSpec(
        analyte_code="TURB",
        analyte_name="Turbidity",
        matrix="drinking_water",
        limit_type="OG",
        threshold_value=Decimal("1.000"),
        unit="NTU",
        effective_date=date(2012, 10, 1),
    ),
)


def primary_guideline_map(
    specs: tuple[GuidelineSpec, ...] = HEALTH_CANADA_GCDWQ_2025,
) -> dict[str, GuidelineSpec]:
    """Return the primary (health-based MAC first, else AO/OG) guideline per analyte."""
    precedence = {"MAC": 0, "REGULATORY_MAX": 1, "AO": 2, "OG": 3, "REGULATORY_MIN": 4}
    chosen: dict[str, GuidelineSpec] = {}
    for spec in specs:
        existing = chosen.get(spec.analyte_code)
        if existing is None or precedence[spec.limit_type] < precedence[existing.limit_type]:
            chosen[spec.analyte_code] = spec
    return chosen


def seed_guidelines(
    conn: Any, specs: tuple[GuidelineSpec, ...] = HEALTH_CANADA_GCDWQ_2025
) -> dict[tuple[str, str], int]:
    """Idempotently load published guidelines into validated.guidelines.

    Returns a mapping of (analyte_code, limit_type) -> guideline_id.
    """
    ids: dict[tuple[str, str], int] = {}
    with conn.cursor() as cur:
        for spec in specs:
            cur.execute(
                """
                INSERT INTO validated.guidelines (
                    guideline_set, analyte_code, analyte_name, matrix,
                    limit_type, threshold_value, unit, effective_date, source_citation
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (guideline_set, analyte_code, matrix, limit_type, effective_date)
                DO UPDATE SET
                    analyte_name = EXCLUDED.analyte_name,
                    threshold_value = EXCLUDED.threshold_value,
                    unit = EXCLUDED.unit,
                    source_citation = EXCLUDED.source_citation
                RETURNING guideline_id;
                """,
                (
                    spec.guideline_set,
                    spec.analyte_code,
                    spec.analyte_name,
                    spec.matrix,
                    spec.limit_type,
                    spec.threshold_value,
                    spec.unit,
                    spec.effective_date,
                    spec.source_citation,
                ),
            )
            ids[(spec.analyte_code, spec.limit_type)] = cur.fetchone()[0]
    conn.commit()
    return ids
