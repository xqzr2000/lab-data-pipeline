"""Deterministic analytical-lab QC, LOR adequacy, unit, and compliance rules.

Encodes standard analytical-chemistry quality rules:
- Method blank evaluation against the limit of reporting (LOR).
- Spike/standard recovery window evaluation (ICV, CCV, LCS, MS, CRM).
- Duplicate precision rule: Relative Percent Difference (RPD) when both results
  are well above LOR (>= 5x LOR), switching to absolute difference vs. a multiple
  of LOR near the detection limit where RPD blows up mathematically.
- Three-valued compliance logic when a non-detect (<LOR) has an elevated LOR above
  the regulatory guideline (TRUE = exceedance, FALSE = compliant, None = inconclusive).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

RULE_VERSION = "v1.1.0"

# Canonical concentration/physical unit conversions -> (target_unit, multiplier)
_UNIT_CONVERSIONS: dict[tuple[str, str], Decimal] = {
    ("mg/L", "mg/L"): Decimal(1),
    ("ug/L", "mg/L"): Decimal("0.001"),
    ("µg/L", "mg/L"): Decimal("0.001"),
    ("ppb", "mg/L"): Decimal("0.001"),
    ("ppm", "mg/L"): Decimal(1),
    ("NTU", "NTU"): Decimal(1),
}


def unit_factor(unit: str, target: str) -> Decimal | None:
    """Multiplier that converts unit to target, or None if they are incompatible."""
    return _UNIT_CONVERSIONS.get((unit, target))


@dataclass(frozen=True)
class QcEvaluation:
    passed: bool
    evaluation_basis: str
    recovery_pct: Decimal | None = None
    rpd_pct: Decimal | None = None
    detail: str = ""


@dataclass(frozen=True)
class ParsedMeasurement:
    ok: bool
    result_numeric: Decimal | None = None
    is_non_detect: bool = False
    reported_lor: Decimal | None = None
    unit: str | None = None
    error_code: str | None = None
    error_detail: str = ""


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"))


def _q6(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.000001"))


def evaluate_blank(
    measured: Decimal,
    lor: Decimal,
    max_lor_multiple: Decimal = Decimal("1.0"),
) -> QcEvaluation:
    """Method blank passes when measured concentration is below max_lor_multiple * LOR."""
    if lor <= 0:
        raise ValueError("lor must be positive")
    limit = lor * max_lor_multiple
    passed = measured < limit
    detail = f"blank {measured} vs limit {limit} ({max_lor_multiple}x LOR)"
    return QcEvaluation(passed=passed, evaluation_basis="blank_vs_lor", detail=detail)


def evaluate_recovery(
    expected: Decimal,
    measured: Decimal,
    low_pct: Decimal = Decimal("80.0"),
    high_pct: Decimal = Decimal("120.0"),
) -> QcEvaluation:
    """Evaluate % recovery for ICV, CCV, LCS, MS, surrogate, or CRM controls."""
    if expected <= 0:
        raise ValueError("expected value must be positive for recovery calculation")
    recovery = _q2((measured / expected) * Decimal(100))
    passed = low_pct <= recovery <= high_pct
    detail = f"recovery {recovery}% vs window [{low_pct}%, {high_pct}%]"
    return QcEvaluation(
        passed=passed,
        evaluation_basis="recovery_window",
        recovery_pct=recovery,
        detail=detail,
    )


def evaluate_duplicate(
    value_a: Decimal,
    value_b: Decimal,
    lor: Decimal,
    max_rpd_pct: Decimal = Decimal("20.0"),
    near_lor_multiple: Decimal = Decimal("5.0"),
    max_abs_lor_multiple: Decimal = Decimal("2.0"),
) -> QcEvaluation:
    """Evaluate lab/matrix-spike duplicates using the LOR-aware duplicate rule.

    - If both values >= near_lor_multiple * LOR: use RPD (%) <= max_rpd_pct.
    - Otherwise (near LOR, where RPD is unstable): use |a - b| <= max_abs_lor_multiple * LOR.
    """
    if lor <= 0:
        raise ValueError("lor must be positive")
    if value_a < 0 or value_b < 0:
        raise ValueError("duplicate measurements cannot be negative")

    abs_diff = abs(value_a - value_b)
    mean_val = (value_a + value_b) / Decimal(2)
    rpd = _q2((abs_diff / mean_val) * Decimal(100)) if mean_val > 0 else Decimal("0.00")

    threshold = lor * near_lor_multiple
    if value_a >= threshold and value_b >= threshold:
        passed = rpd <= max_rpd_pct
        return QcEvaluation(
            passed=passed,
            evaluation_basis="rpd_above_lor",
            rpd_pct=rpd,
            detail=f"RPD {rpd}% <= {max_rpd_pct}% (both >= {near_lor_multiple}x LOR)",
        )

    max_abs_diff = lor * max_abs_lor_multiple
    passed = abs_diff <= max_abs_diff
    return QcEvaluation(
        passed=passed,
        evaluation_basis="abs_diff_near_lor",
        rpd_pct=rpd,
        detail=f"|a-b|={abs_diff} <= {max_abs_diff} ({max_abs_lor_multiple}x LOR; near LOR)",
    )


def evaluate_lor_and_compliance(
    result_numeric: Decimal | None,
    is_non_detect: bool,
    reported_lor: Decimal,
    required_lor: Decimal | None,
    guideline_threshold: Decimal | None,
) -> tuple[bool, bool | None]:
    """Check LOR adequacy and evaluate three-valued guideline compliance.

    Returns (lor_adequate, exceeds_guideline):
    - lor_adequate is True only when reported_lor meets required_lor (if given) and
      guideline_threshold (if given).
    - exceeds_guideline is:
        * True  if a detected value exceeds guideline_threshold;
        * False if detected <= guideline_threshold, OR non-detect with reported_lor <= threshold;
        * None  if no guideline exists, OR non-detect with reported_lor > threshold (inconclusive).
    """
    if reported_lor <= 0:
        raise ValueError("reported_lor must be positive")

    lor_ok_required = True if required_lor is None else (reported_lor <= required_lor)
    lor_ok_guideline = (
        True if guideline_threshold is None else (reported_lor <= guideline_threshold)
    )
    lor_adequate = lor_ok_required and lor_ok_guideline

    if guideline_threshold is None:
        return lor_adequate, None

    if not is_non_detect:
        if result_numeric is None:
            raise ValueError("detected result must carry a numeric value")
        return lor_adequate, (result_numeric > guideline_threshold)

    if reported_lor <= guideline_threshold:
        return lor_adequate, False
    return lor_adequate, None


def parse_raw_measurement(
    result_raw: str | None,
    qualifier_raw: str | None,
    lor_raw: str | None,
    unit_raw: str | None,
    expected_unit: str,
) -> ParsedMeasurement:
    """Parse raw result/LOR strings and normalize compatible units.

    Supports non-detect notations such as '<0.001' or qualifier '<' / '<LOR'.
    Incompatible units and malformed numeric strings return structured error codes
    suitable for routing into validated.quarantine_queue.
    """
    if result_raw is None or not result_raw.strip():
        return ParsedMeasurement(
            ok=False,
            error_code="MISSING_REQUIRED_FIELD",
            error_detail="result_raw is blank",
        )
    if unit_raw is None or not unit_raw.strip():
        return ParsedMeasurement(
            ok=False,
            error_code="MISSING_REQUIRED_FIELD",
            error_detail="unit_raw is blank",
        )

    unit_clean = unit_raw.strip()
    factor = _UNIT_CONVERSIONS.get((unit_clean, expected_unit))
    if factor is None:
        return ParsedMeasurement(
            ok=False,
            error_code="UNIT_MISMATCH",
            error_detail=f"Cannot convert unit '{unit_clean}' to expected '{expected_unit}'",
        )

    text = result_raw.strip()
    qual = (qualifier_raw or "").strip().upper()
    is_non_detect = text.startswith("<") or qual in {"<", "<LOR", "ND", "U"}
    num_text = text[1:].strip() if text.startswith("<") else text

    try:
        parsed_val = Decimal(num_text)
    except InvalidOperation:
        return ParsedMeasurement(
            ok=False,
            error_code="INVALID_NUMERIC_VALUE",
            error_detail=f"Could not parse numeric value from result_raw='{result_raw}'",
        )

    if parsed_val < 0:
        return ParsedMeasurement(
            ok=False,
            error_code="INVALID_NUMERIC_VALUE",
            error_detail=f"Negative measurement not permitted: {result_raw}",
        )

    lor_val: Decimal
    if lor_raw is not None and lor_raw.strip():
        try:
            lor_val = Decimal(lor_raw.strip())
        except InvalidOperation:
            return ParsedMeasurement(
                ok=False,
                error_code="INVALID_NUMERIC_VALUE",
                error_detail=f"Could not parse numeric LOR from lor_raw='{lor_raw}'",
            )
    elif is_non_detect:
        lor_val = parsed_val
    else:
        return ParsedMeasurement(
            ok=False,
            error_code="MISSING_REQUIRED_FIELD",
            error_detail="lor_raw missing for detected result",
        )

    if lor_val <= 0:
        return ParsedMeasurement(
            ok=False,
            error_code="INVALID_NUMERIC_VALUE",
            error_detail=f"LOR must be strictly positive, got '{lor_raw}'",
        )

    normalized_lor = _q6(lor_val * factor)
    if is_non_detect:
        return ParsedMeasurement(
            ok=True,
            result_numeric=None,
            is_non_detect=True,
            reported_lor=normalized_lor,
            unit=expected_unit,
        )

    return ParsedMeasurement(
        ok=True,
        result_numeric=_q6(parsed_val * factor),
        is_non_detect=False,
        reported_lor=normalized_lor,
        unit=expected_unit,
    )
