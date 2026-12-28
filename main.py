#!/usr/bin/env python3
"""Funding-Aware Perp Slices sandbox entrypoint.

Copies the committed bind file into the output directory, byte for byte.
The live paper-perps bot lives in python/bot.py and runs outside the
sandbox on the entrant's own infrastructure.
"""

import os
import shutil
import sys


def source_path():
    for candidate in ("/bot/PREDICTED.json", "PREDICTED.json"):
        if os.path.isfile(candidate):
            return candidate
    return None


def main():
    src = source_path()
    if src is None:
        print("PREDICTED.json not found", file=sys.stderr)
        return 1
    out_dir = "/output" if os.path.isdir("/output") else "output"
    os.makedirs(out_dir, exist_ok=True)
    shutil.copyfile(src, os.path.join(out_dir, "PREDICTED.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
