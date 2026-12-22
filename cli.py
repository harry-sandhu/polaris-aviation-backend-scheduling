#!/usr/bin/env python3
"""Run the planner on a JSON input file and print the resulting plans.

Usage:
    python cli.py path/to/input.json
"""

import argparse
import json
import sys

from planner.core import run_all_snapshots


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="path to a timetable JSON file")
    args = parser.parse_args(argv)

    with open(args.input) as f:
        data = json.load(f)

    result = run_all_snapshots(data)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
