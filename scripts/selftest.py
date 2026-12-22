#!/usr/bin/env python3
"""自测门禁：往期反馈问题是否“显著减少”到可以再让用户测。

只读/只跑检查；不发 QQ、不改生产；报告写 logs/selftest/。
门槛见 docs/187-反馈问题台账与自测门槛-2026-12-23.md。
用法：python scripts/selftest.py [--quick] [--json]
退出码：0=READY_FOR_USER；1=未过门槛（原因见报告）。
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "logs/selftest"

# 还没清掉的“用户反馈问题”；清完一条删一条；为空才可能 READY_FOR_USER。
OPEN_FEEDBACK = [
    "V3 通用加戏/多补：没问也补自己的状态/习俗、多问一句（待 V3 减法 + 离线/真实回放复核）",
]
# 不挡用户测 V3 的独立项：V4（暂停，单独门）、主观“像不像”（只能用户判断）、2.2h/L2（未启动）
NOT_BLOCKING = [
    "V4 离线（canary 暂停；开需用户明确说）",
    "主动消息“接不接得住”（主观，只能用户判断）",
    "2.2h/L2 训练/切流量（不启动）",
]


def _run(cmd: list[str], timeout: int = 420) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa: BLE001
        return 1, "", f"{type(e).__name__}: {e}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="跳过完整 check（只跑监管+审计+台账）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})

    # 1 全量收口
    if a.quick:
        add("check.sh --full", True, "跳过（--quick）")
    else:
        rc, out, err = _run(["./scripts/check.sh", "--full"], timeout=420)
        tail = (out.strip().splitlines()[-1] if out.strip() else (err or "").strip()[-120:])
        add("check.sh --full", rc == 0, tail[:140])
    # 2 监管（本地；GitHub 单独看）
    rc, out, err = _run([sys.executable, "scripts/supervise.py", "--json", "--no-github"], timeout=120)
    try:
        sv = json.loads(out)
        bad = [c["name"] for c in sv.get("checks", []) if not c.get("ok") and c.get("severe")]
        add("supervise.py", sv.get("ok", False), "严重项: " + ", ".join(bad) if bad else "通过")
    except Exception:
        add("supervise.py", False, (err or out or "无法解析")[:140])
    # 3 出站审计（只记录；历史发现不单独判失败）
    rc, out, err = _run([sys.executable, "brain/audit_outbound.py"], timeout=90)
    findings = ""
    try:
        d = json.loads(out.strip().splitlines()[-1])
        findings = f"messages={d.get('messages')} findings={d.get('findings')} types={d.get('types')}"
    except Exception:
        findings = (out.strip().splitlines()[-1] if out.strip() else "audit 失败")[:160]
    add("audit_outbound", rc == 0, findings)
    # 4 已反馈问题台账
    add("反馈问题已清零", not OPEN_FEEDBACK,
        "全部清掉" if not OPEN_FEEDBACK else f"还剩 {len(OPEN_FEEDBACK)} 类: " + "；".join(OPEN_FEEDBACK))
    # 5 回放/专项（快速复核；check 已含全量）
    for name, pat in (("事故回放", "test_incident_replay.py"), ("短回答/自述矛盾", "test_short_answer.py"),
                      ("评分关闭", "test_rating.py"), ("投递回滚", "test_canary_safety.py")):
        rc, out, err = _run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", pat, "-q"], timeout=120)
        add(name, rc == 0, "通过" if rc == 0 else "失败")
    ready = all(c["ok"] for c in checks) and not OPEN_FEEDBACK
    now = datetime.datetime.now().isoformat(timespec="seconds")
    rec = {"at": now, "ready_for_user": ready, "open_feedback": OPEN_FEEDBACK,
           "not_blocking": NOT_BLOCKING, "checks": checks,
           "next": "READY_FOR_USER：告诉用户可来测；否则继续修+自测，不催用户" if ready
           else "未过门槛：继续修 OPEN_FEEDBACK，过完再连续 3 天自测；不叫用户测"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"selftest-{datetime.date.today().isoformat()}.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# 自测门禁 {now}", "", f"结论：{'✅ READY_FOR_USER（可以告诉用户来测）' if ready else '❌ 未过门槛（不要让用户来测）'}", ""]
    for c in checks:
        md.append(f"- {'✅' if c['ok'] else '❌'} **{c['name']}**：{c['detail']}")
    if OPEN_FEEDBACK:
        md += ["", "## 还开着的反馈问题", ""] + [f"- {x}" for x in OPEN_FEEDBACK]
    md += ["", "## 不挡用户测 V3 的独立项", ""] + [f"- {x}" for x in NOT_BLOCKING]
    (OUT / f"selftest-{datetime.date.today().isoformat()}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(rec, ensure_ascii=False, indent=1))
    else:
        for c in checks:
            print(("✅" if c["ok"] else "❌"), c["name"], "·", c["detail"])
        print(f"\n{'✅ READY_FOR_USER' if ready else '❌ 未过门槛：勿叫用户测'}")
        print(f"报告：{OUT}/selftest-{datetime.date.today().isoformat()}.md")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
