"""Standalone feasibility/reporting check for a proposed plan entry.

This does not re-optimize or compare against the best possible plan; it only
checks that a supplied plan is internally consistent and legal against the
timetable it claims to apply to.
"""

from .core import duty_legality
from .models import MAX_CREWS, duty_leg_sequence


def validate_plan(entry: dict, legs: dict, proposals: dict, expected_snapshot: str = None):
    """Validate one plan entry: {snapshot, selected, uncovered, status}.

    Returns (ok: bool, errors: list[str]).
    """
    errors = []

    snapshot = entry.get("snapshot")
    if expected_snapshot is not None and snapshot != expected_snapshot:
        errors.append(f"snapshot label is {snapshot!r}, expected {expected_snapshot!r}")

    selected = entry.get("selected", [])
    uncovered = entry.get("uncovered", [])
    status = entry.get("status")

    unknown = [d for d in selected if d not in proposals]
    if unknown:
        errors.append(f"unknown duty id(s): {unknown}")

    if len(selected) > MAX_CREWS:
        errors.append(f"{len(selected)} duties selected, only {MAX_CREWS} crews available")

    if len(set(selected)) != len(selected):
        errors.append("a duty id is selected more than once")

    covered = []
    seen_legs = set()
    overlap = set()
    for duty_id in selected:
        if duty_id not in proposals:
            continue
        sequence = duty_leg_sequence(duty_id, proposals, legs)
        ok, _waiting, reason = duty_legality(sequence)
        if not ok:
            errors.append(f"{duty_id} is not legal under this timetable: {reason}")
        for leg in sequence:
            if leg.id in seen_legs:
                overlap.add(leg.id)
            seen_legs.add(leg.id)
            covered.append(leg.id)

    if overlap:
        errors.append(f"leg(s) used more than once across selected duties: {sorted(overlap)}")

    all_leg_ids = set(legs.keys())
    covered_set = set(covered)
    expected_uncovered = sorted(all_leg_ids - covered_set)

    if len(set(uncovered)) != len(uncovered):
        errors.append("uncovered list contains a duplicate")
    if sorted(uncovered) != expected_uncovered:
        errors.append(
            f"uncovered is {sorted(uncovered)}, expected {expected_uncovered}"
        )

    expected_status = "COMPLETE" if not expected_uncovered else "PARTIAL"
    if status != expected_status:
        errors.append(f"status is {status!r}, expected {expected_status!r}")

    return (len(errors) == 0, errors)


def validate_snapshot(entry: dict, data: dict):
    """Validate a plan entry against the raw input file it claims to apply
    to, resolving the right timetable from the entry's own "snapshot" label.

    This is the fully standalone form of the validator: it needs only a
    proposed plan and the original input (legs/proposals/updates) — no
    caller-tracked timetable state — which is what "checks a proposed plan
    against its current timetable" means taken literally.

    Returns (ok: bool, errors: list[str]).
    """
    from .core import timetable_for_snapshot

    snapshot_name = entry.get("snapshot")
    known_snapshots = ["base"] + [u["name"] for u in data.get("updates", [])]
    if snapshot_name not in known_snapshots:
        return False, [f"unknown snapshot {snapshot_name!r}, expected one of {known_snapshots}"]

    legs = timetable_for_snapshot(data, snapshot_name)
    return validate_plan(entry, legs, data.get("proposals", {}), expected_snapshot=snapshot_name)
