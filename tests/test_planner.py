import json
import os

import pytest

from planner.core import best_plan, duty_legality, run_all_snapshots
from planner.models import Leg, apply_update, duty_leg_sequence, legs_from_input
from planner.validator import validate_plan

EXAMPLE_INPUT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "brief", "Example input.json"
)


def load_example():
    with open(EXAMPLE_INPUT_PATH) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Duty legality: boundary cases (exactly 15 min gap, exactly 90 min span)
# ---------------------------------------------------------------------------

def test_exact_15_minute_gap_is_legal():
    legs = [
        Leg("L1", "A", "B", 0, 20),
        Leg("L2", "B", "C", 35, 55),  # gap is exactly 20 - 20... see below
    ]
    # gap = next.depart - prev.arrive = 35 - 20 = 15 (exact boundary)
    ok, waiting, reason = duty_legality(legs)
    assert ok, reason
    assert waiting == 15


def test_14_minute_gap_is_illegal():
    legs = [
        Leg("L1", "A", "B", 0, 20),
        Leg("L2", "B", "C", 34, 55),  # gap = 14, one short of the limit
    ]
    ok, _waiting, reason = duty_legality(legs)
    assert not ok
    assert "14" in reason


def test_exact_90_minute_span_is_legal():
    legs = [
        Leg("L1", "A", "B", 0, 20),
        Leg("L2", "B", "C", 35, 55),
        Leg("L3", "C", "D", 70, 90),  # span = 90 - 0 = 90 (exact boundary)
    ]
    ok, _waiting, reason = duty_legality(legs)
    assert ok, reason


def test_91_minute_span_is_illegal():
    legs = [
        Leg("L1", "A", "B", 0, 20),
        Leg("L2", "B", "C", 35, 55),
        Leg("L3", "C", "D", 70, 91),  # span = 91, one over the limit
    ]
    ok, _waiting, reason = duty_legality(legs)
    assert not ok
    assert "91" in reason


def test_mismatched_station_is_illegal():
    legs = [
        Leg("L1", "A", "B", 0, 20),
        Leg("L2", "X", "C", 35, 55),  # L1 ends at B, L2 starts at X
    ]
    ok, _waiting, reason = duty_legality(legs)
    assert not ok


# ---------------------------------------------------------------------------
# Selection: picking the longest duty first can lose total coverage
# ---------------------------------------------------------------------------

def test_longest_duty_first_would_lose_coverage():
    """Big (2 legs) looks best by leg count, but it blocks A and B, whose
    disjoint combination covers one more leg overall.
    """
    legs = {
        "L1": Leg("L1", "A", "B", 0, 20),
        "L2": Leg("L2", "B", "C", 35, 55),
        "L3": Leg("L3", "C", "D", 70, 90),
    }
    proposals = {
        "Big": ["L1", "L2"],
        "A": ["L1"],
        "B": ["L2", "L3"],
    }

    selected, uncovered, status = best_plan(legs, proposals)

    assert set(selected) == {"A", "B"}
    assert uncovered == []
    assert status == "COMPLETE"


def test_fewer_crews_breaks_ties_before_waiting_time():
    """A single duty covering everything beats two duties covering the same
    legs, even if the two-duty split has less total waiting time.
    """
    legs = {
        "L1": Leg("L1", "A", "B", 0, 20),
        "L2": Leg("L2", "B", "C", 35, 55),
    }
    proposals = {
        "OneCrew": ["L1", "L2"],
        "A": ["L1"],
        "B": ["L2"],
    }

    selected, uncovered, status = best_plan(legs, proposals)

    assert selected == ["OneCrew"]
    assert uncovered == []
    assert status == "COMPLETE"


# ---------------------------------------------------------------------------
# The brief's own worked example: delaying L3 makes P1 illegal and the plan
# changes (this also covers "a plan that becomes invalid after an update").
# ---------------------------------------------------------------------------

def test_worked_example_from_brief():
    data = load_example()
    result = run_all_snapshots(data)

    assert [p["snapshot"] for p in result["plans"]] == ["base", "delay-L3"]

    base = result["plans"][0]
    assert set(base["selected"]) == {"P1", "P4"}
    assert base["uncovered"] == []
    assert base["status"] == "COMPLETE"

    delayed = result["plans"][1]
    assert set(delayed["selected"]) in ({"P2", "P4"}, {"P3", "P4"})
    assert delayed["status"] == "PARTIAL"
    assert len(delayed["uncovered"]) == 1


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------

def test_validator_accepts_the_base_example_plan():
    data = load_example()
    legs = legs_from_input(data)
    proposals = data["proposals"]

    entry = {
        "snapshot": "base",
        "selected": ["P1", "P4"],
        "uncovered": [],
        "status": "COMPLETE",
    }
    ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="base")
    assert ok, errors


def test_validator_rejects_duty_made_illegal_by_update():
    data = load_example()
    legs = legs_from_input(data)
    proposals = data["proposals"]

    legs = apply_update(legs, data["updates"][0])  # delay-L3

    entry = {
        "snapshot": "delay-L3",
        "selected": ["P1", "P4"],  # P1 is no longer legal after the delay
        "uncovered": [],
        "status": "COMPLETE",
    }
    ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="delay-L3")
    assert not ok
    assert any("P1" in e for e in errors)


def test_validator_rejects_reused_leg():
    data = load_example()
    legs = legs_from_input(data)
    proposals = data["proposals"]

    entry = {
        "snapshot": "base",
        "selected": ["P1", "P2"],  # both use L1 and L2
        "uncovered": [],
        "status": "COMPLETE",
    }
    ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="base")
    assert not ok
    assert any("more than once" in e for e in errors)


def test_validator_rejects_wrong_uncovered_and_status():
    data = load_example()
    legs = legs_from_input(data)
    proposals = data["proposals"]

    entry = {
        "snapshot": "base",
        "selected": ["P1", "P4"],
        "uncovered": ["L3"],  # wrong: L3 is covered by P1
        "status": "PARTIAL",  # wrong: should be COMPLETE
    }
    ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="base")
    assert not ok
    assert any("uncovered is" in e for e in errors)
    assert any("status is" in e for e in errors)


def test_validator_rejects_too_many_crews():
    data = load_example()
    legs = legs_from_input(data)
    proposals = data["proposals"]

    entry = {
        "snapshot": "base",
        "selected": ["P2", "P3", "P4"],  # 3 duties, only 2 crews
        "uncovered": [],
        "status": "COMPLETE",
    }
    ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="base")
    assert not ok
    assert any("crews available" in e for e in errors)


def test_empty_timetable_is_complete():
    selected, uncovered, status = best_plan({}, {})
    assert selected == []
    assert uncovered == []
    assert status == "COMPLETE"
