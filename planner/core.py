"""Duty legality and best-plan selection."""

import itertools

from .models import (
    MAX_CREWS,
    MAX_DUTY_SPAN_MINUTES,
    MIN_CONNECTION_GAP_MINUTES,
    apply_update,
    duty_leg_sequence,
)


def duty_legality(leg_sequence):
    """Check one duty's leg sequence against the connection and span rules.

    Returns (is_legal: bool, waiting_minutes: int, reason: str|None).
    waiting_minutes is the sum of gaps between consecutive legs (0 for a
    single-leg duty); it is only meaningful when is_legal is True.
    """
    waiting = 0
    for prev_leg, next_leg in zip(leg_sequence, leg_sequence[1:]):
        if prev_leg.destination != next_leg.origin:
            return False, 0, (
                f"{prev_leg.id} ends at {prev_leg.destination} but "
                f"{next_leg.id} starts at {next_leg.origin}"
            )
        gap = next_leg.depart - prev_leg.arrive
        if gap < MIN_CONNECTION_GAP_MINUTES:
            return False, 0, (
                f"connection {prev_leg.id}->{next_leg.id} has only "
                f"{gap} minute(s), needs {MIN_CONNECTION_GAP_MINUTES}"
            )
        waiting += gap

    span = leg_sequence[-1].arrive - leg_sequence[0].depart
    if span > MAX_DUTY_SPAN_MINUTES:
        return False, 0, f"duty spans {span} minutes, limit is {MAX_DUTY_SPAN_MINUTES}"

    return True, waiting, None


def legal_duties(proposals: dict, legs: dict) -> dict:
    """{duty_id: (leg_id_set, waiting_minutes)} for duties legal under `legs`."""
    result = {}
    for duty_id in proposals:
        sequence = duty_leg_sequence(duty_id, proposals, legs)
        ok, waiting, _reason = duty_legality(sequence)
        if ok:
            result[duty_id] = (frozenset(leg.id for leg in sequence), waiting)
    return result


def best_plan(legs: dict, proposals: dict):
    """Pick the best duty combination for the current timetable.

    Returns (selected_duty_ids: list[str], uncovered_leg_ids: list[str], status: str).
    """
    legal = legal_duties(proposals, legs)
    all_leg_ids = set(legs.keys())

    candidates = [frozenset()]
    for crew_count in range(1, MAX_CREWS + 1):
        for combo in itertools.combinations(legal, crew_count):
            leg_sets = [legal[d][0] for d in combo]
            if all(a.isdisjoint(b) for a, b in itertools.combinations(leg_sets, 2)):
                candidates.append(frozenset(combo))

    def score(selection: frozenset):
        covered = frozenset().union(*[legal[d][0] for d in selection]) if selection else frozenset()
        coverage = len(covered)
        crews = len(selection)
        waiting = sum(legal[d][1] for d in selection)
        # Best = max coverage, then fewer crews, then least waiting time.
        return (-coverage, crews, waiting)

    best = min(candidates, key=score)
    covered = frozenset().union(*[legal[d][0] for d in best]) if best else frozenset()
    uncovered = sorted(all_leg_ids - covered)
    status = "COMPLETE" if not uncovered else "PARTIAL"
    return sorted(best), uncovered, status


def timetable_for_snapshot(data: dict, snapshot_name: str) -> dict:
    """Reconstruct the {leg_id: Leg} timetable for a named snapshot.

    "base" is the timetable before any updates. Any other name must match
    one of data["updates"], and the result applies every update up to and
    including it, in input order (updates accumulate).

    Raises KeyError if snapshot_name is not "base" or a known update name.
    """
    from .models import legs_from_input

    legs = legs_from_input(data)
    if snapshot_name == "base":
        return legs

    for update in data.get("updates", []):
        legs = apply_update(legs, update)
        if update["name"] == snapshot_name:
            return legs

    raise KeyError(f"unknown snapshot {snapshot_name!r}")


def run_all_snapshots(data: dict) -> dict:
    """Run the base plan plus one plan per update, in order.

    Each produced entry is validated against its own timetable before being
    returned, per the brief's "check the result" step.
    """
    from .models import legs_from_input
    from .validator import validate_plan

    proposals = data.get("proposals", {})

    def make_snapshot(snapshot_name, legs):
        selected, uncovered, status = best_plan(legs, proposals)
        entry = {
            "snapshot": snapshot_name,
            "selected": selected,
            "uncovered": uncovered,
            "status": status,
        }
        ok, errors = validate_plan(entry, legs, proposals, expected_snapshot=snapshot_name)
        if not ok:
            raise AssertionError(f"planner produced an invalid plan for {snapshot_name!r}: {errors}")
        return entry

    legs = legs_from_input(data)
    plans = [make_snapshot("base", legs)]

    for update in data.get("updates", []):
        legs = apply_update(legs, update)
        plans.append(make_snapshot(update["name"], legs))

    return {"plans": plans}
