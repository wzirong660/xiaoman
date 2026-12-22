"""权重快照 v0：版本化配置文件 + 从状态变体派生（observed=false）。

- 私有版优先 `brain/weights/v0.1.json`（含她的真实价值序/硬处，只进私有 git）；
- 开源/无私有文件时退回 `defaults.v0.1.json`；
- A 记录中的 weights_used 目前是“派生的预期权重”，不是大脑自报；等大脑输出 observed=true 再替换。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS_DIR = Path(__file__).resolve().parent / "weights"
PRIVATE_PROFILE = WEIGHTS_DIR / "v0.1.json"
DEFAULT_PROFILE = WEIGHTS_DIR / "defaults.v0.1.json"

REQUIRED = ("schema", "version", "omega", "value_order", "state_mod", "relation", "salience", "impulse")


def load_profile(path: str | Path | None = None) -> dict:
    p = Path(path) if path else (PRIVATE_PROFILE if PRIVATE_PROFILE.exists() else DEFAULT_PROFILE)
    d = json.loads(p.read_text(encoding="utf-8"))
    validate_profile(d)
    d = copy.deepcopy(d)
    d["_path"] = str(p)
    return d


def validate_profile(profile: dict) -> None:
    if not isinstance(profile, dict):
        raise ValueError("weights profile 必须是 dict")
    for k in REQUIRED:
        if k not in profile:
            raise ValueError(f"weights profile 缺 {k}")
    if not isinstance(profile["value_order"], list) or not profile["value_order"]:
        raise ValueError("value_order 必须是非空列表")
    if not isinstance(profile["omega"], list) or not profile["omega"]:
        raise ValueError("omega 必须是非空列表")
    for k in ("state_mod", "relation", "salience", "impulse"):
        if not isinstance(profile[k], dict):
            raise ValueError(f"{k} 必须是 dict")


def _variant(variant: str) -> str:
    return variant if variant in ("base", "high_energy", "low_energy", "close", "distant") else "base"


def relation_key(variant: str, state: dict | None = None) -> str:
    if variant == "close":
        return "close"
    if variant == "distant":
        return "distant"
    try:
        stage = int((state or {}).get("relationship_stage") or 0)
    except (TypeError, ValueError):
        stage = 0
    if stage >= 3:
        return "close"
    if stage <= 0:
        return "distant"
    return "base"


def build_weight_snapshot(state_snapshot: dict, variant: str = "base", profile: dict | None = None,
                          shadow: dict | None = None) -> dict:
    """把状态/变体映射成一份可回档、可读的权重快照（非数值总分）。"""
    prof = profile or load_profile()
    v = _variant(variant)
    st = state_snapshot or {}
    rk = relation_key(v, st)
    sh = shadow or {}
    try:
        conf = float(sh.get("confidence")) if sh.get("confidence") is not None else None
    except (TypeError, ValueError):
        conf = None
    return {
        "schema": "xiaoman.brain.weights.v0.1",
        "version": prof["version"],
        "profile_based_on": prof.get("based_on", ""),
        "observed": False,
        "derived_from": "state_variant" if variant else "unknown",
        "state_variant": v,
        "omega": list(prof["omega"]),
        "value_order": list(prof["value_order"]),
        "relation": {"stage": st.get("relationship_stage"), "key": rk, "rule": prof["relation"].get(rk, prof["relation"].get("base", ""))},
        "salience": list(prof["salience"].get(v, prof["salience"].get("base", []))),
        "state_mod": dict(prof["state_mod"].get(v, prof["state_mod"].get("base", {}))),
        "impulse": prof["impulse"].get(v, "") if v != "base" else "",
        "confidence": conf,
        "confidence_rule": prof.get("confidence_rule", ""),
        "value_conflict": str(sh.get("value_conflict") or ""),
        "note": "v0 派生快照：用于数据契约/A 种子；大脑自报的 observed=true 版本后续替换。",
    }
