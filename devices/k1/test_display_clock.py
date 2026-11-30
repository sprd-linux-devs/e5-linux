#!/usr/bin/env python3
"""Run the shared native clock regression for K1's factory definition."""
import argparse
from pathlib import Path
import runpy

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    kernel = parser.parse_args().kernel
    common = Path(__file__).resolve().parents[1] / 'common'
    runpy.run_path(str(common / 'test_display_clock.py'))['check'](kernel, 'k1')
    runpy.run_path(str(common / 'test_display_clock_context.py'))['check'](kernel)
