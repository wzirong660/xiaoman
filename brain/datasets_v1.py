"""大脑原生 v1：A/B 两视图 + 全参 compact messages + 分组切分。

输入：data/brain/v1_raw/{cf,dialogue}.jsonl（generate_v1.py 产出，turn 为观察到的自报权重）。
"""
from __future__ import annotations

import json
import random

from brain.weights import load_profile

SCHEMA_A = "xiaoman.brain.a.v0.2"
SCHEMA_B = "xiaoman.brain.b.v0.2"
SYS_COMPACT = ("你是小满的大脑。按输入给出：weights_used（observed=true，含显著/价值命中/状态调制/冲突/冲动/置信）、"
               "judgment（choice/why/expected/identity_check）、chosen_stance、reply/withhold。"
               "只输出 JSON；不编未给的事实；真实状态给定，姿态可选；可以 withhold。")
STATE_KEYS = ("energy", "emotion", "relationship_stage", "day_plan", "agency")
PROFILE_KEYS = ("version", "omega", "value_order", "relation")


def compact_state(st: dict | None) -> dict:
    """全参 compact：只留关键状态，去掉长日计划/完整 agency，控制序列长度。"""
    s = st or {}
    en = s.get("energy") or {}; em = s.get("emotion") or {}; dp = s.get("day_plan") or {}; ag = s.get("agency") or {}
    if isinstance(en, str): en = {"energy": en}
    if isinstance(em, str): em = {"label": em}
    if isinstance(dp, str): dp = {"mood": dp}
    if isinstance(ag, str): ag = {"chosen": {"label": ag}}
    out = {
        "energy": {k: en.get(k) for k in ("energy", "energy_level") if k in en},
        "emotion": {k: em.get(k) for k in ("label", "cause", "valence", "control") if k in em},
        "relationship_stage": s.get("relationship_stage"),
        "day_plan": {k: dp.get(k) for k in ("morning", "afternoon", "evening", "mood") if dp.get(k)},
        "agency": (ag.get("chosen") or {}).get("label", ""),
    }
    out = {k: v for k, v in out.items() if v not in (None, "", {})}
    if isinstance(s.get("recent"), list):
        out["recent"] = [{"role": x.get("role"), "content": str(x.get("content") or "")[:80]} for x in s["recent"][-2:]]
    return out


def compact_profile(profile: dict | None) -> dict:
    p = profile or load_profile()
    return {k: p.get(k) for k in PROFILE_KEYS if k in p}


def _a_record(row: dict) -> dict:
    t = row["turn"]
    return {
        "id": f"A-{row['trajectory_id']}",
        "schema": SCHEMA_A,
        "trajectory_id": row["trajectory_id"],
        "source": row["source"],
        "counterfactual_group": row.get("counterfactual_group", ""),
        "state_variant": row.get("state_variant", "dialogue"),
        "O": row["O"],
        "state_snapshot": row["state_snapshot"],
        "weights_used": t["weights_used"],
        "judgment": t["judgment"],
        "chosen_stance": t["chosen_stance"],
        "reply": t["reply"],
        "withhold": t["withhold"],
        "labels": {"auto": None, "human": None},
    }


def _b_record(row: dict) -> dict:
    t = row["turn"]
    return {
        "id": f"B-{row['trajectory_id']}",
        "schema": SCHEMA_B,
        "trajectory_id": row["trajectory_id"],
        "source": row["source"],
        "persona": row.get("persona", ""),
        "day": row.get("day", ""),
        "turn_no": row.get("turn_no"),
        "context": (row.get("O") or {}).get("context", []),
        "his": (row.get("O") or {}).get("his", ""),
        "real_state": {"energy": row["state_snapshot"].get("energy", {}), "emotion": row["state_snapshot"].get("emotion", {}),
                       "relationship_stage": row["state_snapshot"].get("relationship_stage"),
                       "agency": row["state_snapshot"].get("agency", {}), "day_plan": row["state_snapshot"].get("day_plan", {})},
        "chosen_stance": t["chosen_stance"],
        "reply": t["reply"],
        "withhold": t["withhold"],
        "weights_used": t["weights_used"],
        "state_snapshot": row["state_snapshot"],
        "labels": {"auto": None, "human": None},
    }


def build_v1(cf_rows: list[dict], dialogue_rows: list[dict], profile: dict | None = None) -> tuple[list[dict], list[dict]]:
    a_rows: list[dict] = []
    b_rows: list[dict] = []
    for r in list(cf_rows) + list(dialogue_rows):
        if not r.get("turn"):
            continue
        t = r["turn"]
        if not (t.get("weights_used") or {}).get("observed"):
            raise ValueError(f"{r.get('trajectory_id')} 的 weights_used 不是 observed=true")
        a_rows.append(_a_record(r))
        if r.get("kind") == "dialogue":
            b_rows.append(_b_record(r))
    return a_rows, b_rows


def validate_v1(a_rows: list[dict], b_rows: list[dict]) -> dict:
    ids = set()
    for r in a_rows:
        if r["schema"] != SCHEMA_A or not r["id"]:
            raise ValueError("A schema/id")
        w = r["weights_used"]
        if w.get("observed") is not True or not w.get("salience") or not isinstance(w.get("state_mod"), dict):
            raise ValueError(f"A weights invalid: {r['id']}")
        if not isinstance(w.get("values_hit", []), list):
            raise ValueError(f"A values_hit: {r['id']}")
        if not r["judgment"].get("choice"):
            raise ValueError(f"A judgment: {r['id']}")
        if r["withhold"] and r["reply"]:
            raise ValueError(f"A withhold/reply: {r['id']}")
        if r["id"] in ids:
            raise ValueError(f"dup A id: {r['id']}")
        ids.add(r["id"])
    for r in b_rows:
        if r["schema"] != SCHEMA_B or not r["trajectory_id"]:
            raise ValueError("B schema/id")
        if not isinstance(r["chosen_stance"], dict) or not r["chosen_stance"].get("mode"):
            raise ValueError(f"B stance: {r['id']}")
        if r["withhold"] and r["reply"]:
            raise ValueError(f"B withhold/reply: {r['id']}")
    return {"A": len(a_rows), "B": len(b_rows)}


def compact_messages(a_row: dict, profile: dict | None = None) -> dict:
    """全参训练用 compact turn：system + user(O/state/profile) + assistant(完整 turn)。"""
    p = compact_profile(profile)
    o = dict(a_row.get("O") or {})
    if isinstance(o.get("context"), list):
        o["context"] = [{"role": x.get("role"), "content": str(x.get("content") or "")[:80]} for x in o["context"][-2:]]
    user = {"O": o, "state": compact_state(a_row.get("state_snapshot")), "weights_profile": p}
    target = {"weights_used": a_row["weights_used"], "judgment": a_row["judgment"],
              "chosen_stance": a_row["chosen_stance"], "reply": a_row["reply"], "withhold": a_row["withhold"]}
    return {"messages": [
        {"role": "system", "content": SYS_COMPACT},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        {"role": "assistant", "content": json.dumps(target, ensure_ascii=False)},
    ]}


def _group(row: dict) -> str:
    if row.get("counterfactual_group"):
        return row["counterfactual_group"]
    return f"sim-{row.get('persona', '')}-{row.get('day', '')}"


def split_rows(a_rows: list[dict], profile: dict | None = None, seed: int = 42,
               train_ratio: float = 0.8, valid_ratio: float = 0.1) -> dict[str, list[dict]]:
    """按组切分（同组/同人同日不跨集），防止泄漏。返回 {'train','valid','test'} 的 compact messages。"""
    by_group: dict[str, list[dict]] = {}
    for r in a_rows:
        by_group.setdefault(_group(r), []).append(r)
    groups = sorted(by_group)
    rnd = random.Random(seed)
    rnd.shuffle(groups)
    n = len(groups)
    n_train = int(n * train_ratio)
    n_valid = max(1, int(n * valid_ratio)) if n >= 3 else 0
    train_g = set(groups[:n_train])
    valid_g = set(groups[n_train:n_train + n_valid])
    out = {"train": [], "valid": [], "test": []}
    for g in groups:
        split = "train" if g in train_g else ("valid" if g in valid_g else "test")
        for r in by_group[g]:
            out[split].append(compact_messages(r, profile))
    return out
