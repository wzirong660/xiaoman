#!/usr/bin/env python3
"""把当前 git HEAD 打成 UTF-8 文件名的源码 zip（给审核包用；避免 git archive zip 在系统 unzip 下乱码）。"""
from __future__ import annotations
import argparse, io, subprocess, tarfile, tempfile, zipfile
from pathlib import Path
R = Path(__file__).resolve().parents[1]

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); a = ap.parse_args()
    out = Path(a.out)
    raw = subprocess.run(["git", "-C", str(R), "archive", "--format=tar", "HEAD"], capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory() as td:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tf:
            tf.extractall(td)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(Path(td).rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(td).as_posix())
    print(f"source zip: {out} ({out.stat().st_size/1024:.0f}K)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
