"""Decide which results to release, flag or hold, from a batch's own QC checks.

Each check answers a different question, so each failure affects different results:

- ICV / CCV (is the calibration still good?): results between the last passing check and
  the next passing one.
- Method blank (is there contamination?): detected results close to the blank's level.
- LCS / CRM (does the method recover a known amount?): every result for that analyte.
- Matrix spike, spike duplicate, lab duplicate, surrogate (how does this sample behave?):
  flag only, because the sample itself may be the cause.

A failure for one analyte never affects another analyte.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from labpipe.analysis.qc_rules import (
    QcEvaluation,
    evaluate_blank,
    evaluate_duplicate,
    evaluate_recovery,
)

RELEASED = "released"
FLAGGED = "released_with_flag"
HELD = "held"
_SEVERITY = {RELEASED: 0, FLAGGED: 1, HELD: 2}

CALIBRATION_CHECKS = frozenset({"icv", "ccv"})
METHOD_CHECKS = frozenset({"lcs", "crm"})

# A detected result must be at least this many times the blank's level to be released.
BLANK_MULTIPLE = Decimal(5)


@dataclass(frozen=True)
class QcControl:
    """One QC measurement in a batch, with its place in the run order."""

    control_type: str
    analyte_code: str
    measured_value: Decimal
    lor_value: Decimal
    expected_value: Decimal | None = None
    duplicate_value: Decimal | None = None
    run_position: int | None = None
    parent_sample_code: str | None = None


@dataclass(frozen=True)
class EvaluatedControl:
    control: QcControl
    evaluation: QcEvaluation

    @property
    def failed(self) -> bool:
        return not self.evaluation.passed

    @property
    def reads_high(self) -> bool:
        """True when a known amount was over-reported."""
        expected = self.control.expected_value
        return expected is not None and self.control.measured_value > expected


@dataclass(frozen=True)
class QcDecision:
    outcome: str
    reason: str = ""


def evaluate_control(control: QcControl) -> EvaluatedControl:
    """Work out pass or fail from the measured values."""
    if control.control_type == "blank":
        evaluation = evaluate_blank(control.measured_value, control.lor_value)
    elif control.control_type == "lab_duplicate":
        if control.duplicate_value is None:
            raise ValueError("lab_duplicate needs duplicate_value")
        evaluation = evaluate_duplicate(
            control.measured_value, control.duplicate_value, control.lor_value
        )
    else:
        if control.expected_value is None:
            raise ValueError(f"{control.control_type} needs expected_value")
        evaluation = evaluate_recovery(control.expected_value, control.measured_value)
    return EvaluatedControl(control, evaluation)


def _calibration_findings(
    checks: list[EvaluatedControl], run_position: int, is_non_detect: bool
) -> list[QcDecision]:
    before = [c for c in checks if (c.control.run_position or 0) < run_position]
    after = [c for c in checks if (c.control.run_position or 0) > run_position]
    if not before or not after:
        side = "before" if not before else "after"
        return [QcDecision(HELD, f"no calibration check {side} this result")]

    # The nearest check on each side is enough: if both passed, the result sits
    # between two good checks.
    nearest = (
        max(before, key=lambda c: c.control.run_position or 0),
        min(after, key=lambda c: c.control.run_position or 0),
    )
    findings = []
    for check in (c for c in nearest if c.failed):
        label = (
            f"{check.control.control_type.upper()} at position {check.control.run_position}: "
            f"{check.evaluation.detail}"
        )
        if check.reads_high and is_non_detect:
            findings.append(QcDecision(FLAGGED, f"{label}; high bias can't hide a non-detect"))
        else:
            findings.append(QcDecision(HELD, label))
    return findings


def _blank_findings(
    blanks: list[EvaluatedControl], result_numeric: Decimal | None, is_non_detect: bool
) -> list[QcDecision]:
    failed = [b.control.measured_value for b in blanks if b.failed]
    if not failed or is_non_detect or result_numeric is None:
        return []
    level = max(failed)
    if result_numeric < level * BLANK_MULTIPLE:
        return [QcDecision(HELD, f"result is under {BLANK_MULTIPLE}x the blank ({level})")]
    return [QcDecision(FLAGGED, f"blank contaminated ({level}); result is {BLANK_MULTIPLE}x or more")]


def decide_result(
    controls: Iterable[EvaluatedControl],
    *,
    analyte_code: str,
    sample_code: str,
    run_position: int | None,
    result_numeric: Decimal | None,
    is_non_detect: bool,
) -> QcDecision:
    """Return the most severe outcome for one result, with every reason that applies."""
    mine = [c for c in controls if c.control.analyte_code == analyte_code]

    if run_position is None:
        return QcDecision(HELD, "run position missing, so its calibration checks are unknown")

    findings = _calibration_findings(
        [
            c
            for c in mine
            if c.control.control_type in CALIBRATION_CHECKS and c.control.run_position is not None
        ],
        run_position,
        is_non_detect,
    )
    for required in ("blank", "lcs"):
        if not any(c.control.control_type == required for c in mine):
            findings.append(QcDecision(HELD, f"no {required} for this analyte in the batch"))

    findings += _blank_findings(
        [c for c in mine if c.control.control_type == "blank"], result_numeric, is_non_detect
    )
    for check in (c for c in mine if c.failed):
        kind = check.control.control_type
        label = f"{kind.upper()}: {check.evaluation.detail}"
        if kind in METHOD_CHECKS:
            findings.append(QcDecision(HELD, label))
        elif (
            kind not in CALIBRATION_CHECKS
            and kind != "blank"
            and check.control.parent_sample_code in (None, sample_code)
        ):
            findings.append(QcDecision(FLAGGED, label))

    if not findings:
        return QcDecision(RELEASED)
    worst = max((f.outcome for f in findings), key=_SEVERITY.__getitem__)
    return QcDecision(worst, "; ".join(f.reason for f in findings))


def batch_status(controls: Iterable[EvaluatedControl], outcomes: Iterable[str]) -> str:
    """Summarize a batch: pass, conditional (some results usable) or fail (none usable)."""
    outcomes = list(outcomes)
    if outcomes and all(o == HELD for o in outcomes):
        return "fail"
    if HELD in outcomes or any(c.failed for c in controls):
        return "conditional"
    return "pass"
