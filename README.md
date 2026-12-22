# Polaris Aviation — Plan a day with two crews

A planner that picks which duties two crews should fly from a fixed list of
proposed duties, replans after timetable updates, and validates any proposed
plan against a timetable.

## Requirements

Python 3.9+, standard library only. Tests use `pytest`.

```bash
pip install pytest
```

## Run the planner

```bash
python cli.py "brief/Example input.json"
```

Prints `{"plans": [...]}` — one entry for `base`, then one per update, in
input order, to stdout.

## Run the tests

```bash
python -m pytest tests/ -v
```

## Layout

- `planner/models.py` — `Leg`, loading legs from input, applying an update.
- `planner/core.py` — `duty_legality` (the connection/span rules), `best_plan`
  (duty selection), `run_all_snapshots` (base + each update, in order).
- `planner/validator.py` — `validate_plan`, a separately callable
  feasibility/reporting check for a given plan against a given timetable.
- `cli.py` — reads a JSON input file, prints the plans.
- `tests/test_planner.py` — legality boundaries, a case where picking the
  longest duty first loses coverage, the brief's delayed-leg worked example,
  and validator acceptance/rejection cases.

## Design notes

See `DECISIONS.md` for the required written answers (duty selection, a
worked example of a flipped plan, and a design tradeoff).
