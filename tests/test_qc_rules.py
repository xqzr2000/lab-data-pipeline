"""Offline unit tests for deterministic QC, LOR, compliance, and raw parsing rules."""

from __future__ import annotations

from decimal import Decimal

from labpipe.analysis.qc_rules import (
    evaluate_blank,
    evaluate_duplicate,
    evaluate_lor_and_compliance,
    evaluate_recovery,
    parse_raw_measurement,
)
from labpipe.pipeline.guidelines import HEALTH_CANADA_GCDWQ_2025, primary_guideline_map
from labpipe.synth.generator import generate_synthetic_lab_dataset


def test_blank_and_recovery_windows():
    assert evaluate_blank(Decimal("0.0004"), Decimal("0.0010")).passed is True
    assert evaluate_blank(Decimal("0.0010"), Decimal("0.0010")).passed is False

    rec_ok = evaluate_recovery(Decimal("0.020"), Decimal("0.021"))
    assert rec_ok.passed is True
    assert rec_ok.recovery_pct == Decimal("105.00")

    rec_bad = evaluate_recovery(Decimal("0.020"), Decimal("0.026"))
    assert rec_bad.passed is False
    assert rec_bad.recovery_pct == Decimal("130.00")


def test_duplicate_rule_switches_near_lor_where_rpd_blows_up():
    lor = Decimal("0.0010")

    # Near LOR (< 5x LOR): RPD is 46.15%, but |a - b| = 0.0009 <= 2x LOR -> PASS
    near_pass = evaluate_duplicate(Decimal("0.0015"), Decimal("0.0024"), lor)
    assert near_pass.evaluation_basis == "abs_diff_near_lor"
    assert near_pass.rpd_pct == Decimal("46.15")
    assert near_pass.passed is True

    # Near LOR failing absolute diff: |a - b| = 0.0025 > 2x LOR -> FAIL
    near_fail = evaluate_duplicate(Decimal("0.0010"), Decimal("0.0035"), lor)
    assert near_fail.evaluation_basis == "abs_diff_near_lor"
    assert near_fail.passed is False

    # Well above LOR (>= 5x LOR): RPD is 28.57% > 20% -> FAIL
    high_fail = evaluate_duplicate(Decimal("0.0150"), Decimal("0.0200"), lor)
    assert high_fail.evaluation_basis == "rpd_above_lor"
    assert high_fail.rpd_pct == Decimal("28.57")
    assert high_fail.passed is False

    # Well above LOR passing: RPD is 6.45% <= 20% -> PASS
    high_pass = evaluate_duplicate(Decimal("0.0150"), Decimal("0.0160"), lor)
    assert high_pass.evaluation_basis == "rpd_above_lor"
    assert high_pass.passed is True


def test_three_valued_lor_adequacy_and_compliance():
    mac = Decimal("0.0050")
    req_lor = Decimal("0.0010")

    # Clean non-detect with adequate LOR -> compliant (False)
    assert evaluate_lor_and_compliance(None, True, Decimal("0.0005"), req_lor, mac) == (
        True,
        False,
    )

    # Dilution pushed <LOR above MAC -> inadequate LOR and inconclusive (None)
    assert evaluate_lor_and_compliance(None, True, Decimal("0.0100"), req_lor, mac) == (
        False,
        None,
    )

    # Detected value above MAC is an exceedance even if LOR was elevated
    assert evaluate_lor_and_compliance(Decimal("0.0120"), False, Decimal("0.0100"), req_lor, mac) == (
        False,
        True,
    )


def test_parse_raw_measurement_units_and_errors():
    # ug/L converts cleanly to mg/L
    conv = parse_raw_measurement("4.5", "", "0.5", "ug/L", expected_unit="mg/L")
    assert conv.ok is True
    assert conv.is_non_detect is False
    assert conv.result_numeric == Decimal("0.004500")
    assert conv.reported_lor == Decimal("0.000500")
    assert conv.unit == "mg/L"

    # Non-detect shorthand '<0.001'
    nd = parse_raw_measurement("<0.001", "", None, "mg/L", expected_unit="mg/L")
    assert nd.ok is True
    assert nd.is_non_detect is True
    assert nd.result_numeric is None
    assert nd.reported_lor == Decimal("0.001000")

    # Incompatible unit -> UNIT_MISMATCH
    bad_unit = parse_raw_measurement("2.5", "", "0.5", "mg/kg", expected_unit="mg/L")
    assert bad_unit.ok is False
    assert bad_unit.error_code == "UNIT_MISMATCH"

    # Corrupted string -> INVALID_NUMERIC_VALUE
    bad_num = parse_raw_measurement("ERR_OVERFLOW", "", "0.001", "mg/L", expected_unit="mg/L")
    assert bad_num.ok is False
    assert bad_num.error_code == "INVALID_NUMERIC_VALUE"


def test_health_canada_guidelines_and_seeded_generator_determinism():
    primary = primary_guideline_map(HEALTH_CANADA_GCDWQ_2025)
    # Health-based MAC takes precedence over AO for Manganese and Copper
    assert primary["MN_TOT"].limit_type == "MAC"
    assert primary["MN_TOT"].threshold_value == Decimal("0.120")
    assert primary["FE_TOT"].limit_type == "AO"
    assert primary["FE_TOT"].threshold_value == Decimal("0.100")

    ds1 = generate_synthetic_lab_dataset(seed=42, n_samples=12)
    ds2 = generate_synthetic_lab_dataset(seed=42, n_samples=12)
    assert ds1 == ds2
