#!/usr/bin/env python3
"""launchd ASCII wrapper: run project scripts/nightly.py with args."""
import os
import runpy
import sys

ROOT = "/Users/gugugaga/Desktop/小满/项目"
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.argv = [os.path.join(ROOT, "scripts/nightly.py")] + sys.argv[1:]
runpy.run_path(os.path.join(ROOT, "scripts/nightly.py"), run_name="__main__")
