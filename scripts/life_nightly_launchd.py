#!/usr/bin/env python3
"""launchd ASCII wrapper: run project brain.life_nightly with args (project path is UTF-8, kept inside Python)."""
import os
import sys

ROOT = "/Users/gugugaga/Desktop/小满/项目"
os.chdir(ROOT)
sys.path.insert(0, ROOT)
from brain import life_nightly  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(life_nightly.main())
