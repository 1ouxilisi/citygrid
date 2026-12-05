# -*- coding: utf-8 -*-
"""规则引擎：读 rules.json，对 City 计算结果逐条校验。"""
import json, os


def load_rules(path=None):
    if path is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)["rules"]


def _resolve(v, src):
    """限值可为数字，也可为 City 属性名（字符串），用于动态限值。"""
    if isinstance(v, str):
        return src.get(v)
    return v


def _match(src, when):
    if not when:
        return True
    return all(src.get(k) == v for k, v in when.items())


def run(city, rules=None, extra=None):
    rules = rules or load_rules()
    src = dict(city.__dict__)
    if extra:
        src.update(extra)
    out = []
    for r in rules:
        if not _match(src, r.get("when")):
            continue
        v = src.get(r["key"])
        lo = _resolve(r.get("min"), src)
        hi = _resolve(r.get("max"), src)
        ok, why = True, ""
        if v is None:
            ok, why = False, "指标未计算"
        else:
            if lo is not None and v < lo:
                ok = False
                why = f'低于下限 {lo}'
            if hi is not None and v > hi:
                ok = False
                why = f'超过上限 {hi}'
        out.append({
            "id": r["id"], "item": r["item"], "key": r["key"],
            "value": v, "min": lo, "max": hi,
            "level": r["level"], "ok": ok, "why": why,
            "basis": r["basis"], "advice": r["advice"],
            "limit": _fmt_limit({"min": lo, "max": hi}),
        })
    return out


def _fmt_limit(r):
    lo, hi = r.get("min"), r.get("max")
    if lo is not None and hi is not None:
        return f'{lo} ~ {hi}'
    if hi is not None:
        return f'≤ {hi}'
    if lo is not None:
        return f'≥ {lo}'
    return "—"


def summary(issues):
    n = len(issues)
    bad = [i for i in issues if not i["ok"]]
    err = [i for i in bad if i["level"] == "error"]
    warn = [i for i in bad if i["level"] == "warn"]
    info = [i for i in bad if i["level"] == "info"]
    return {"total": n, "pass": n - len(bad), "fail": len(bad),
            "error": len(err), "warn": len(warn), "info": len(info), "bad": bad}
