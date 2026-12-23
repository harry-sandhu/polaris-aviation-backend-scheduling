import json
import os
import random

import pytest

from planner.core import best_plan, duty_legality, run_all_snapshots, timetable_for_snapshot
from planner.models import Leg, apply_update, duty_leg_sequence, legs_from_input
from planner.validator import validate_plan, validate_snapshot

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
# The exact example written up in DECISIONS.md (b): L2's depart moves from
# 36 to 26, dropping the connection gap from 16 to 6 and breaking D1.
# ---------------------------------------------------------------------------

def test_decisions_b_example_flip():
    proposals = {
        "D1": ["L1", "L2"],
        "D2": ["L1"],
        "D3": ["L2"],
    }

    before_legs = {
        "L1": Leg("L1", "A", "B", 0, 20),
        "L2": Leg("L2", "B", "C", 36, 48),
    }
    selected, uncovered, status = best_plan(before_legs, proposals)
    assert selected == ["D1"]
    assert uncovered == []
    assert status == "COMPLETE"

    after_legs = dict(before_legs)
    after_legs["L2"] = Leg("L2", "B", "C", 26, 48)
    selected, uncovered, status = best_plan(after_legs, proposals)
    assert set(selected) == {"D2", "D3"}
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


def test_validate_snapshot_resolves_timetable_from_raw_input():
    """The standalone validator should need only a plan entry and the raw
    input file, with no caller-tracked timetable state.
    """
    data = load_example()

    base_entry = {
        "snapshot": "base",
        "selected": ["P1", "P4"],
        "uncovered": [],
        "status": "COMPLETE",
    }
    ok, errors = validate_snapshot(base_entry, data)
    assert ok, errors

    delayed_entry = {
        "snapshot": "delay-L3",
        "selected": ["P2", "P4"],
        "uncovered": ["L3"],
        "status": "PARTIAL",
    }
    ok, errors = validate_snapshot(delayed_entry, data)
    assert ok, errors

    # P1 is only legal against the base timetable, not after delay-L3.
    wrong_entry = {
        "snapshot": "delay-L3",
        "selected": ["P1", "P4"],
        "uncovered": [],
        "status": "COMPLETE",
    }
    ok, errors = validate_snapshot(wrong_entry, data)
    assert not ok
    assert any("P1" in e for e in errors)


def test_validate_snapshot_rejects_unknown_snapshot_label():
    data = load_example()
    entry = {
        "snapshot": "not-a-real-update",
        "selected": [],
        "uncovered": [l["id"] for l in data["legs"]],
        "status": "PARTIAL",
    }
    ok, errors = validate_snapshot(entry, data)
    assert not ok
    assert any("unknown snapshot" in e for e in errors)


def test_timetable_for_snapshot_matches_manual_apply_update():
    data = load_example()
    legs = legs_from_input(data)
    legs = apply_update(legs, data["updates"][0])
    assert timetable_for_snapshot(data, "delay-L3") == legs


def test_empty_timetable_is_complete():
    selected, uncovered, status = best_plan({}, {})
    assert selected == []
    assert uncovered == []
    assert status == "COMPLETE"


def test_empty_proposals_leaves_everything_uncovered():
    """Legs exist but no duties are proposed for them: nothing can be flown."""
    legs = {
        "L1": Leg("L1", "A", "B", 0, 20),
        "L2": Leg("L2", "B", "C", 35, 55),
    }
    selected, uncovered, status = best_plan(legs, {})
    assert selected == []
    assert sorted(uncovered) == ["L1", "L2"]
    assert status == "PARTIAL"


def test_no_updates_still_produces_a_single_base_snapshot():
    data = {
        "legs": [
            {"id": "L1", "origin": "A", "destination": "B", "depart": 0, "arrive": 20},
        ],
        "proposals": {"P1": ["L1"]},
        "updates": [],
    }
    result = run_all_snapshots(data)
    assert [p["snapshot"] for p in result["plans"]] == ["base"]
    assert result["plans"][0]["selected"] == ["P1"]
    assert result["plans"][0]["status"] == "COMPLETE"


def test_multiple_updates_accumulate_in_order():
    """Each update applies on top of the previous one's changes, not the
    original timetable, and a plan can be broken and later becomes usable
    again by a later update.
    """
    data = {
        "legs": [
            {"id": "L1", "origin": "A", "destination": "B", "depart": 0, "arrive": 20},
            {"id": "L2", "origin": "B", "destination": "C", "depart": 35, "arrive": 55},
        ],
        "proposals": {"D1": ["L1", "L2"]},
        "updates": [
            # Breaks the connection: gap drops from 15 to 4.
            {"name": "shrink-gap", "leg": "L2", "depart": 24, "arrive": 55},
            # Re-widens the gap: this applies on top of shrink-gap's L2,
            # not on the original L2, so arrive must be restated too.
            {"name": "widen-gap-again", "leg": "L2", "depart": 40, "arrive": 55},
        ],
    }
    result = run_all_snapshots(data)
    snapshots = {p["snapshot"]: p for p in result["plans"]}

    assert snapshots["base"]["selected"] == ["D1"]
    assert snapshots["base"]["status"] == "COMPLETE"

    assert snapshots["shrink-gap"]["selected"] == []
    assert sorted(snapshots["shrink-gap"]["uncovered"]) == ["L1", "L2"]
    assert snapshots["shrink-gap"]["status"] == "PARTIAL"

    assert snapshots["widen-gap-again"]["selected"] == ["D1"]
    assert snapshots["widen-gap-again"]["status"] == "COMPLETE"


def test_three_leg_duty_with_broken_middle_connection():
    """A 3-leg duty where the first and last legs are each fine on their own,
    but the middle connection breaks the chain.
    """
    legs = {
        "L1": Leg("L1", "A", "B", 0, 20),
        "L2": Leg("L2", "B", "C", 30, 50),  # gap from L1 is only 10: illegal
        "L3": Leg("L3", "C", "D", 65, 85),
    }
    ok, _waiting, reason = duty_legality([legs["L1"], legs["L2"], legs["L3"]])
    assert not ok
    assert "10" in reason


def test_single_leg_duty_over_90_minutes_is_illegal():
    """The 90-minute cap applies even to a duty with just one leg."""
    legs = [Leg("L1", "A", "B", 0, 95)]
    ok, _waiting, reason = duty_legality(legs)
    assert not ok
    assert "95" in reason


# ---------------------------------------------------------------------------
# Fuzz test: generate many random instances and cross-check best_plan's
# output against an independently written reference calculation (not a
# re-run of the same code), plus validate every result.
# ---------------------------------------------------------------------------

def _reference_legal_duties(legs, proposals):
    """Independent reimplementation of duty legality + waiting time, used
    only to cross-check best_plan's result in the fuzz test below.
    """
    legal = {}
    for duty_id, leg_ids in proposals.items():
        sequence = [legs[lid] for lid in leg_ids]
        waiting = 0
        ok = True
        for a, b in zip(sequence, sequence[1:]):
            if a.destination != b.origin:
                ok = False
                break
            gap = b.depart - a.arrive
            if gap < 15:
                ok = False
                break
            waiting += gap
        if ok and sequence[-1].arrive - sequence[0].depart <= 90:
            legal[duty_id] = (frozenset(leg_ids), waiting)
    return legal


def _reference_best_score(legs, proposals):
    legal = _reference_legal_duties(legs, proposals)
    duty_ids = list(legal.keys())

    candidates = [frozenset()]
    candidates += [frozenset([d]) for d in duty_ids]
    for i in range(len(duty_ids)):
        for j in range(i + 1, len(duty_ids)):
            d1, d2 = duty_ids[i], duty_ids[j]
            if legal[d1][0].isdisjoint(legal[d2][0]):
                candidates.append(frozenset([d1, d2]))

    best_score = None
    for combo in candidates:
        covered = frozenset().union(*[legal[d][0] for d in combo]) if combo else frozenset()
        waiting = sum(legal[d][1] for d in combo)
        score = (-len(covered), len(combo), waiting)
        if best_score is None or score < best_score:
            best_score = score
    return best_score


def _score_selection(selected, legs, proposals):
    """Independently scores a chosen selection (does not reuse core.py)."""
    covered = set()
    waiting = 0
    for duty_id in selected:
        sequence = [legs[lid] for lid in proposals[duty_id]]
        covered.update(leg.id for leg in sequence)
        for a, b in zip(sequence, sequence[1:]):
            waiting += b.depart - a.arrive
    return (-len(covered), len(selected), waiting)


def _random_instance(rng, max_legs=10, max_duties=12):
    """Generates instances up to the brief's own stated limits: at most 10
    legs and 12 proposed duties.
    """
    stations = list("ABCDEFGH")
    num_legs = rng.randint(1, max_legs)
    legs = {}
    for i in range(num_legs):
        leg_id = f"L{i + 1}"
        origin, destination = rng.sample(stations, 2)
        depart = rng.randint(0, 300)
        arrive = depart + rng.randint(1, 60)
        legs[leg_id] = Leg(leg_id, origin, destination, depart, arrive)

    leg_ids = list(legs.keys())
    num_duties = rng.randint(0, max_duties)
    proposals = {}
    for i in range(num_duties):
        duty_id = f"P{i + 1}"
        k = rng.randint(1, min(3, len(leg_ids)))
        proposals[duty_id] = rng.sample(leg_ids, k)
    return legs, proposals


@pytest.mark.parametrize("seed", range(1000))
def test_fuzz_best_plan_is_valid_and_optimal(seed):
    rng = random.Random(seed)
    legs, proposals = _random_instance(rng)

    selected, uncovered, status = best_plan(legs, proposals)

    entry = {
        "snapshot": "fuzz",
        "selected": selected,
        "uncovered": uncovered,
        "status": status,
    }
    ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="fuzz")
    assert ok, (seed, legs, proposals, entry, errors)

    our_score = _score_selection(selected, legs, proposals)
    reference_score = _reference_best_score(legs, proposals)
    assert our_score == reference_score, (seed, legs, proposals, selected)


def test_max_input_size_runs_fast_and_correctly():
    """At the brief's stated limits (10 legs, 12 duties), best_plan should
    still be effectively instant: with only 2 crews, the search space is at
    most C(12,2)=66 pairs, regardless of how many legs or duties exist.
    """
    import time

    rng = random.Random(2026)
    start = time.time()
    for _ in range(200):
        legs, proposals = _random_instance(rng, max_legs=10, max_duties=12)
        selected, uncovered, status = best_plan(legs, proposals)

        entry = {
            "snapshot": "max-size",
            "selected": selected,
            "uncovered": uncovered,
            "status": status,
        }
        ok, errors = validate_plan(entry, legs, proposals, expected_snapshot="max-size")
        assert ok, errors

        reference_score = _reference_best_score(legs, proposals)
        assert _score_selection(selected, legs, proposals) == reference_score
    elapsed = time.time() - start

    assert elapsed < 2.0, f"200 max-size instances took {elapsed:.2f}s, expected well under 2s"
