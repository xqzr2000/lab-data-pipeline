"""Which results a failed QC check holds, flags or leaves alone."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from labpipe.analysis.batch_qc import QcControl, batch_status, decide_result, evaluate_control

LOR = D("0.001")


def control(kind, position=None, measured="0.020", analyte="AS", **kw):
    expected = None if kind in ("blank", "lab_duplicate") else D("0.020")
    kw.setdefault("expected_value", expected)
    return evaluate_control(QcControl(kind, analyte, D(measured), LOR, run_position=position, **kw))


def good_batch(**replace):
    """ICV(1) blank(2) LCS(3) ... CCV(10) ... CCV(20) ... CCV(30), all passing for AS."""
    checks = {
        "icv": control("icv", 1),
        "blank": control("blank", 2, "0.0002"),
        "lcs": control("lcs", 3),
        "ccv10": control("ccv", 10),
        "ccv20": control("ccv", 20),
        "ccv30": control("ccv", 30),
    }
    checks.update(replace)
    return [c for c in checks.values() if c is not None]


def decide(controls, position=15, value="0.008", analyte="AS", sample="S1"):
    return decide_result(
        controls,
        analyte_code=analyte,
        sample_code=sample,
        run_position=position,
        result_numeric=None if value is None else D(value),
        is_non_detect=value is None,
    )


def test_clean_batch_releases_without_a_reason():
    decision = decide(good_batch())
    assert (decision.outcome, decision.reason) == ("released", "")


@pytest.mark.parametrize(
    ("position", "outcome"), [(5, "released"), (15, "held"), (25, "held"), (35, "held")]
)
def test_failed_ccv_holds_only_results_between_good_checks(position, outcome):
    """CCV 20 fails: 10-20 and 20-30 are held. 35 has no closing check, so it is held too."""
    assert decide(good_batch(ccv20=control("ccv", 20, "0.0264")), position).outcome == outcome


def test_consecutive_failed_ccvs_hold_everything_between_the_good_ones():
    batch = good_batch(ccv10=control("ccv", 10, "0.010"), ccv20=control("ccv", 20, "0.010"))
    assert [decide(batch, p).outcome for p in (5, 15, 25)] == ["held"] * 3


@pytest.mark.parametrize(("ccv", "outcome"), [("0.0264", "released_with_flag"), ("0.0100", "held")])
def test_non_detect_survives_a_high_ccv_but_not_a_low_one(ccv, outcome):
    assert decide(good_batch(ccv20=control("ccv", 20, ccv)), value=None).outcome == outcome


def test_non_detect_is_held_when_one_side_fails_high_and_the_other_low():
    batch = good_batch(ccv10=control("ccv", 10, "0.0264"), ccv20=control("ccv", 20, "0.0100"))
    assert decide(batch, value=None).outcome == "held"


@pytest.mark.parametrize(
    ("value", "outcome"),
    [("0.0124", "held"), ("0.0125", "released_with_flag"), (None, "released")],
)
def test_contaminated_blank_uses_five_times_its_level(value, outcome):
    assert decide(good_batch(blank=control("blank", 2, "0.0025")), value=value).outcome == outcome


def test_failed_lcs_holds_the_analyte_for_the_whole_batch():
    batch = good_batch(lcs=control("lcs", 3, "0.010"))
    assert [decide(batch, p).outcome for p in (5, 15, 25)] == ["held"] * 3


def test_failed_spike_or_duplicate_only_flags_its_own_sample():
    spike = control("ms", 12, "0.010", parent_sample_code="S1")
    duplicate = control(
        "lab_duplicate", 13, "0.010", duplicate_value=D("0.020"), parent_sample_code="S1"
    )
    for check in (spike, duplicate):
        batch = [*good_batch(), check]
        assert decide(batch, sample="S1").outcome == "released_with_flag"
        assert decide(batch, sample="S2").outcome == "released"


def test_failure_for_one_analyte_leaves_the_others_alone():
    lead = [
        control(kind, pos, measured, analyte="PB")
        for kind, pos, measured in (
            ("icv", 1, "0.020"),
            ("blank", 2, "0.0002"),
            ("lcs", 3, "0.020"),
            ("ccv", 10, "0.020"),
            ("ccv", 20, "0.020"),
        )
    ]
    batch = [*good_batch(lcs=control("lcs", 3, "0.010")), *lead]
    assert decide(batch, analyte="AS").outcome == "held"
    assert decide(batch, analyte="PB").outcome == "released"


@pytest.mark.parametrize("missing", ["blank", "lcs"])
def test_missing_check_is_never_treated_as_a_pass(missing):
    assert decide(good_batch(**{missing: None})).outcome == "held"


def test_missing_run_position_is_held():
    assert decide(good_batch(), position=None).outcome == "held"


def test_every_reason_is_kept():
    batch = good_batch(lcs=control("lcs", 3, "0.010"), blank=control("blank", 2, "0.0025"))
    reason = decide(batch).reason
    assert "LCS" in reason and "blank" in reason


def test_batch_status_reflects_checks_and_outcomes():
    good, bad = good_batch(), good_batch(lcs=control("lcs", 3, "0.010"))
    assert batch_status(good, ["released"]) == "pass"
    assert batch_status(bad, ["held", "released"]) == "conditional"
    assert batch_status(bad, ["held", "held"]) == "fail"
