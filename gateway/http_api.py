"""兼容入口：HTTP API 已移到 interfaces.http_api。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from interfaces.http_api import main
if __name__ == "__main__": main()
