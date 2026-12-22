"""Data model for legs and duties."""

from dataclasses import dataclass

MAX_DUTY_SPAN_MINUTES = 90
MIN_CONNECTION_GAP_MINUTES = 15
MAX_CREWS = 2


@dataclass(frozen=True)
class Leg:
    id: str
    origin: str
    destination: str
    depart: int
    arrive: int


def legs_from_input(data: dict) -> dict:
    """Build {leg_id: Leg} from the raw input's "legs" list."""
    return {
        leg["id"]: Leg(
            id=leg["id"],
            origin=leg["origin"],
            destination=leg["destination"],
            depart=leg["depart"],
            arrive=leg["arrive"],
        )
        for leg in data.get("legs", [])
    }


def apply_update(legs: dict, update: dict) -> dict:
    """Return a new {leg_id: Leg} map with one leg's times replaced."""
    new_legs = dict(legs)
    old = new_legs[update["leg"]]
    new_legs[update["leg"]] = Leg(
        id=old.id,
        origin=old.origin,
        destination=old.destination,
        depart=update["depart"],
        arrive=update["arrive"],
    )
    return new_legs


def duty_leg_sequence(duty_id: str, proposals: dict, legs: dict) -> list:
    """Resolve a duty's proposed leg-id sequence into Leg objects."""
    return [legs[leg_id] for leg_id in proposals[duty_id]]
