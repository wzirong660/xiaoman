"""兼容入口：CLI 已移到 interfaces.cli。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interfaces.cli import main
if __name__ == "__main__": main()
