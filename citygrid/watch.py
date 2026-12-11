# -*- coding: utf-8 -*-
"""订阅的机械部分：规则一变，谁的结论失效（2.53.0）

年费卖的是「你的成果不会在某天悄悄作废」。这句话要能兑现，只靠人记是不行的，
必须有两个东西：

  算例指纹 —— 参数 + 规则库 + 代码版本三者合一。只要指纹没变，重算就是浪费；
              指纹变了，才值得跑。
  结论差异 —— 不是「重算了一遍」，是「哪一条从通过变成不通过」。

所以这个模块只做一件事：拿上次的结果和这次的结果逐条对，只报发生变化的项。
一条都没变就明说没变——客户花钱买的是确定性，不是一堆看起来很忙的输出。

指纹里为什么要掺代码版本：修一个判定 bug 会改变结论，而参数和规则都没动。
只盯参数和规则的话，这种变化会被漏掉，而它恰恰是最需要主动告知客户的一类。
"""
from __future__ import annotations

import hashlib
import json
import os

STATE_NAME = ".citygrid-watch.json"
_RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")


def _rules_digest(path=None):
    p = path or _RULES_PATH
    if not os.path.exists(p):
        return ""
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def fingerprint(params, rules_path=None, version=None):
    """三段拼一个指纹。缺任何一段，都会有一类变化被漏掉：
    只有参数 → 规则更新看不出来；只有规则 → 客户改参数看不出来；
    两者都有但没版本 → 修 bug 导致结论翻转看不出来。"""
    h = hashlib.sha256()
    h.update(json.dumps(params, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    h.update(_rules_digest(rules_path).encode("utf-8"))
    h.update((version or "").encode("utf-8"))
    return h.hexdigest()[:16]


def snapshot(results):
    """把一次校核压成可比对的最小结构。只留判定和数值，
    不留 item 名称——名称改字不该算结论变化。"""
    return {r["id"]: {"ok": r["ok"], "value": r["value"],
                      "min": r.get("min"), "max": r.get("max")}
            for r in results}


def diff(old, new):
    """逐条对。返回四类：翻正、翻负、数值变动、增减项。

    翻负（通过→不通过）排在最前，因为它是客户真正需要立刻知道的那一类。
    """
    out = {"worse": [], "better": [], "moved": [], "added": [], "removed": []}
    for rid, cur in new.items():
        if rid not in old:
            out["added"].append({"id": rid, "new": cur})
            continue
        prev = old[rid]
        if prev["ok"] and not cur["ok"]:
            out["worse"].append({"id": rid, "old": prev, "new": cur})
        elif not prev["ok"] and cur["ok"]:
            out["better"].append({"id": rid, "old": prev, "new": cur})
        elif prev["value"] != cur["value"]:
            out["moved"].append({"id": rid, "old": prev, "new": cur})
    for rid in old:
        if rid not in new:
            out["removed"].append({"id": rid, "old": old[rid]})
    return out


def changed(d):
    return any(d[k] for k in ("worse", "better", "moved", "added", "removed"))


def load_state(path):
    if path and os.path.exists(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except (ValueError, OSError):
            return None
    return None


def save_state(path, fp, snap, meta=None):
    d = {"fingerprint": fp, "snapshot": snap}
    if meta:
        d["meta"] = meta
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def _v(x, nd=3):
    if x is None:
        return "—"
    if isinstance(x, int):
        return str(x)
    return ("%%.%df" % nd) % x


def report(fp, old_fp, d, lang="zh", project="", items=None, n_items=None):
    """一句话结论写在最前面：变了还是没变。客户先要知道要不要紧张。"""
    items = items or {}
    # 英文页不显示中文项目名：客户看到中文会怀疑整份文件是翻译的
    if lang == "en" and project and any("\u4e00" <= ch <= "\u9fff" for ch in project):
        project = ""
    L = []
    A = L.append

    if old_fp is None:
        if lang == "en":
            A("## %s" % (("First check for %s — baseline recorded" % project) if project else "Baseline recorded"))
            A("")
            A("Fingerprint `%s`. Nothing to compare against yet; this run is the "
              "reference for the next one." % fp)
        else:
            A("## %s 首次登记 —— 已存基线" % (project or "本算例"))
            A("")
            A("指纹 `%s`。没有可比的上一版，这一次就是基准；下次再跑才比得出来。" % fp)
        return "\n".join(L) + "\n"

    if not changed(d):
        same_input = (old_fp == fp)
        if lang == "en":
            A("## %s" % ((project + " — nothing changed") if project else "Nothing changed"))
            A("")
            if same_input:
                A("Fingerprint unchanged (`%s`). No rule was re-run because nothing that "
                  "affects a verdict had moved. That is the answer, not a missing report."
                  % fp)
            else:
                A("Inputs changed (`%s` → `%s`) and the case was re-run. All verdicts "
                  "came back the same. This is the reassurance the fee buys: the rule "
                  "moved, your answer did not." % (old_fp, fp))
        else:
            A("## %s —— 没有变化" % (project or "本算例"))
            A("")
            if same_input:
                A("指纹没变（`%s`）。参数、规则库、代码版本三者都没动，所以一条结论都不该"
                  "变。**这就是结论，不是报告没生成。**" % fp)
            else:
                A("输入变了（`%s` → `%s`），%s 项全部重算，结论一条都没变。"
                  % (old_fp, fp, ("%d" % n_items) if n_items else "全部"))
                A("")
                A("这是年费真正买到的东西：规则动了，你的答案没动。")
        return "\n".join(L) + "\n"

    why = []
    if fp != old_fp:
        why.append(("Fingerprint `%s` → `%s`" if lang == "en"
                    else "指纹 `%s` → `%s`") % (old_fp, fp))
    if lang == "en":
        A("## %s" % ((project + " — verdicts changed") if project else "Verdicts changed"))
    else:
        A("## %s —— 结论发生变化" % (project or "本算例"))
    A("")
    A("　".join(why))
    A("")

    def block(key, title_zh, title_en):
        rows = d[key]
        if not rows:
            return
        A("### %s" % (title_en if lang == "en" else title_zh))
        A("")
        if lang == "en":
            A("| ID | Rule | Was | Now |")
        else:
            A("| ID | 规则 | 原判定 | 现判定 |")
        A("|---|---|---|---|")
        for r in rows:
            nm = items.get(r["id"], r["id"])
            o, n = r.get("old", {}), r.get("new", {})
            was = "PASS " + _v(o.get("value")) if o.get("ok") else "FAIL " + _v(o.get("value"))
            now = "PASS " + _v(n.get("value")) if n.get("ok") else "FAIL " + _v(n.get("value"))
            if not o:
                was = "—"
            if not n:
                now = "—"
            A("| %s | %s | %s | %s |" % (r["id"], nm, was, now))
        A("")

    block("worse", "由通过变为不通过（须立刻处理）", "Pass → Fail (act now)")
    block("better", "由不通过变为通过", "Fail → Pass")
    block("moved", "判定未变，数值变动", "Same verdict, value moved")
    block("added", "新增判定项", "Newly judged")
    block("removed", "不再适用的判定项", "No longer applicable")

    if lang == "en":
        A("Fail→Pass is listed too, and on purpose: if a rule got looser and nobody "
          "told you, you would keep spending money on a fix that is no longer required.")
    else:
        A("「由不通过变为通过」也要列出来，而且是有意的：如果规则放宽了没人告诉你，"
          "你会继续为一个已经不需要的整改花钱。")
    return "\n".join(L) + "\n"
