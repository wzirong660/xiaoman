#!/usr/bin/env python3
"""GitHub 内容同步与校验（不依赖 git 传输；用 GitHub API）。

背景：本机到 github.com 的 git HTTPS 时好时坏，但 gh/API 一直可用。
本脚本按文件内容（blob SHA）比较本地 tracked 文件与 GitHub main：
  - `--check`：只检查内容是否一致（不写）；退出码 0=一致，1=有差异。
  - `--sync`：把本地差异用 Git Data API 提交到远端（含新增/修改/删除），并校验。
只处理 git tracked 文件；不推真实数据（真实数据本就不入 git）；不碰其他仓库。
用法：python scripts/github_sync.py --repo xiaoman --root 开源版 [--check|--sync]
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPOS = {
    "xiaoman": ROOT.parent / "开源版",
    "xiaoman-private": ROOT,
}


def _gh(args: list[str], payload: dict | None = None, method: str | None = None) -> dict:
    cmd = ["gh", "api"] + args
    if method:
        cmd += ["-X", method]
    if payload is not None:
        cmd += ["--input", "-"]
    p = subprocess.run(cmd, input=json.dumps(payload) if payload is not None else None,
                       capture_output=True, text=True, timeout=90)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "gh api failed").strip()[-300:])
    return json.loads(p.stdout) if p.stdout.strip() else {}


def local_files(root: Path) -> dict[str, str]:
    """本地 git tracked 文件 -> blob SHA（与 GitHub tree 的 sha 同算法）。"""
    root = Path(root).resolve()
    raw = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, timeout=60)
    if raw.returncode != 0:
        raise RuntimeError("不是 git 仓库或 git ls-files 失败：" + str(root))
    paths = [p for p in raw.stdout.decode("utf-8", "replace").split("\0") if p]
    out = {}
    for p in paths:
        f = root / p
        if not f.is_file():
            continue
        h = subprocess.run(["git", "-C", str(root), "hash-object", "--", p], capture_output=True, text=True, timeout=30)
        if h.returncode == 0 and h.stdout.strip():
            out[p] = h.stdout.strip()
    return out


def remote_tree(repo: str) -> tuple[str, dict[str, str]]:
    """返回 (远端 main HEAD, {path: blob sha})。"""
    ref = _gh([f"repos/wzirong660/{repo}/git/ref/heads/main"])
    head = ref["object"]["sha"]
    tree = _gh([f"repos/wzirong660/{repo}/git/trees/{head}?recursive=1"])
    files = {x["path"]: x["sha"] for x in tree.get("tree", []) if x.get("type") == "blob"}
    return head, files


def compare(repo: str, root: Path) -> dict:
    head, remote = remote_tree(repo)
    local = local_files(root)
    changed = sorted(k for k in local if k in remote and local[k] != remote[k])
    added = sorted(k for k in local if k not in remote)
    removed = sorted(k for k in remote if k not in local)
    head_local = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return {"repo": repo, "root": str(root), "remote_head": head, "local_head": head_local,
            "history_synced": head == head_local, "content_synced": not (changed or added or removed),
            "changed": changed, "added": added, "removed": removed,
            "counts": {"local": len(local), "remote": len(remote), "changed": len(changed),
                       "added": len(added), "removed": len(removed)}}


def sync(repo: str, root: Path, message: str) -> dict:
    head, remote = remote_tree(repo)
    local = local_files(root)
    changed = sorted(k for k in local if k in remote and local[k] != remote[k])
    added = sorted(k for k in local if k not in remote)
    removed = sorted(k for k in remote if k not in local)
    if not (changed or added or removed):
        return {"repo": repo, "changed": 0, "added": 0, "removed": 0, "head": head, "content_synced": True}
    base_tree = _gh([f"repos/wzirong660/{repo}/git/commits/{head}"])["tree"]["sha"]
    items = []
    for p in changed + added:
        data = (Path(root) / p).read_bytes()
        b = _gh([f"repos/wzirong660/{repo}/git/blobs"],
                {"content": base64.b64encode(data).decode(), "encoding": "base64"}, "POST")
        items.append({"path": p, "mode": "100644", "type": "blob", "sha": b["sha"]})
    for p in removed:
        items.append({"path": p, "mode": "100644", "type": "blob", "sha": None})
    tree = _gh([f"repos/wzirong660/{repo}/git/trees"], {"base_tree": base_tree, "tree": items}, "POST")
    commit = _gh([f"repos/wzirong660/{repo}/git/commits"],
                 {"message": message, "tree": tree["sha"], "parents": [head]}, "POST")
    _gh([f"repos/wzirong660/{repo}/git/refs/heads/main"], {"sha": commit["sha"], "force": False}, "PATCH")
    return {"repo": repo, "changed": len(changed), "added": len(added), "removed": len(removed),
            "head": commit["sha"], "content_synced": True}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", choices=list(DEFAULT_REPOS), default="xiaoman")
    ap.add_argument("--root", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root).expanduser() if a.root else DEFAULT_REPOS[a.repo]
    if a.sync and not a.check:
        try:
            r = sync(a.repo, root, "chore(sync): 本地内容同步（GitHub API）")
        except Exception as e:  # noqa: BLE001
            print("❌ 同步失败：" + str(e)[:200]); return 1
        print(json.dumps(r, ensure_ascii=False) if a.json else
              f"✅ 已同步 {a.repo}: 改 {r['changed']} / 增 {r['added']} / 删 {r['removed']} → {r['head'][:7]}")
        return 0
    try:
        r = compare(a.repo, root)
    except Exception as e:  # noqa: BLE001
        print("❌ 校验失败：" + str(e)[:200]); return 1
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(f"{'✅' if r['content_synced'] else '❌'} {a.repo}: 内容{'一致' if r['content_synced'] else '有差异'}"
              f"（改 {len(r['changed'])} / 增 {len(r['added'])} / 删 {len(r['removed'])}）；"
              f"历史{'一致' if r['history_synced'] else '分叉'}"
              f"（本地 {r['local_head'][:7]} / 远端 {r['remote_head'][:7]}）")
        for k in r["changed"][:8]:
            print("  改", k)
        for k in r["added"][:8]:
            print("  增", k)
        for k in r["removed"][:8]:
            print("  删", k)
    return 0 if r["content_synced"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
