#!/usr/bin/env python3
"""Traffic steering entry point and compatibility names for the 4x3 template."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from qxapp_assignment_core import (
    BASIS, COPIES, LAMBDA, METHOD, POOL, SAMPLES, SHOTS, TS, build_A, build_iteration,
    decode, feasible, main as _main, phi, probabilities, solve, template, template_stats,
)

N, M = TS.rows, TS.columns
COUNT_BITS, BAD_BITS = TS.count_bits, TS.bad_bits
MEASURED = 15


def main():
    _main(default_profile="ts")


if __name__ == "__main__":
    main()
