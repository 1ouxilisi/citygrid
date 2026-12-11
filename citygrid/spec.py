# -*- coding: utf-8 -*-
"""项目专用阈值：把"我们这里按 X"变成一次可复算的覆盖，而不是改代码。

背景
----
客户最常提的要求不是"算错"，而是"我们这儿不按这个限值卡"。以前只有两条路：
改 rules.json（一改，所有项目都跟着变，且说不清谁改的），或者手工在报告里
打个备注（下次重跑就丢）。

这个模块给第三条路：一行 `符号 = 数值` 的覆盖表，跑校核时临时生效，
不进 rules.json、不改全局，同时自动回答两个问题：

* 这个限值改了以后，哪些结论从不通过变成通过（或反过来）——**逐条列出来**；
* 改的是哪条规则的哪一端，原文依据是什么。

覆盖只认 rules.json 里真实出现过的符号名，所以填错名字会立刻被拒，
并列出所有可用符号——不会出现"改了但没生效"这种最坏情况。
"""
import os
import re

from . import check as ck
from .reply import ITEM_EN

__all__ = ["allowed_keys", "parse", "overrides", "impact", "load", "describe", "sheet"]

_RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")


def load(rules=None):
    return rules if rules is not None else ck.load_rules(_RULES_PATH)


def allowed_keys(rules=None):
    """可覆盖的符号名 -> 它约束的规则列表。

    只收 rules.json 里以字符串形式出现的 min/max：那些是挂在 City 属性上的
    动态限值，天生可以按项目给值。写死在规则里的数字常量不在内——改它们
    等于改标准，必须走 rules.json 审阅，不能靠一份覆盖表悄悄放过去。
    """
    out = {}
    for r in load(rules):
        for side in ("min", "max"):
            v = r.get(side)
            if isinstance(v, str):
                out.setdefault(v, []).append((r["id"], side, r.get("basis", "")))
    return out


class SpecError(ValueError):
    """覆盖表写法不对：行号、原因、可用符号一起给。"""


def parse(text, rules=None):
    """解析 `符号 = 数值` 覆盖表，返回 {符号: 数值}。

    支持 # 注释、空行、全角等号；重复赋值取最后一次（和配置文件一致）。
    未知符号直接报错，并把可用符号列出来——宁可让人多看一眼，也不静默忽略。
    """
    ok = allowed_keys(rules)
    out = {}
    for lineno, raw in enumerate((text or "").splitlines(), 1):
        line = raw.split("#", 1)[0].replace("＝", "=").strip()
        if not line:
            continue
        if "=" not in line:
            raise SpecError("第 %d 行缺少等号：%r" % (lineno, raw.strip()))
        name, val = [s.strip() for s in line.split("=", 1)]
        if name not in ok:
            raise SpecError(
                "第 %d 行符号未知：%r。可用符号：%s"
                % (lineno, name, "、".join(sorted(ok))))
        try:
            num = float(val)
        except ValueError:
            raise SpecError("第 %d 行右侧不是数字：%r" % (lineno, val)) from None
        out[name] = num
    if not out:
        raise SpecError("覆盖表为空：至少写一行 `符号 = 数值`")
    return out


def overrides(text, rules=None):
    """直接给 ``check.run(city, extra=...)`` 用的字典。"""
    return parse(text, rules)


def impact(city, extra, rules=None):
    """改前 / 改后各跑一遍校核，返回结论发生翻转的条目。

    每条含 id、item、改前是否通过、改后是否通过、限值前后值——
    这是给客户看"这条放宽到底换来了什么"的唯一依据，全部来自实算，不含推断。
    """
    rules = load(rules)
    before = {i["id"]: i for i in ck.run(city, rules)}
    after = {i["id"]: i for i in ck.run(city, rules, extra=extra)}
    flipped = []
    for rid, b in before.items():
        a = after.get(rid)
        if a is None or a["ok"] == b["ok"]:
            continue
        flipped.append({
            "id": rid, "item": b["item"],
            "before_ok": b["ok"], "after_ok": a["ok"],
            "before_limit": ck._fmt_limit(b), "after_limit": ck._fmt_limit(a),
            "value": b["value"], "basis": b["basis"],
        })
    return flipped


def describe(extra, rules=None):
    """覆盖项 -> 人读的说明行：哪个符号、原来是哪条规则的哪一端、依据是什么。"""
    ok = allowed_keys(rules)
    lines = []
    for name, val in sorted(extra.items()):
        for rid, side, basis in ok.get(name, []):
            lines.append("%s = %g → 规则 %s 的%s端（依据 %s）"
                         % (name, val, rid, "下" if side == "min" else "上", basis))
    return lines


def _basis_en(text):
    """把中文依据压成英文可读的"标准号 + 条款号"，去掉中文括注。

    客户要看的是 GB/T 50293—2014 Table 6.2.5 这一串，括号里的中文说明
    （"7%~12%档"）信息量已经落在限值列里了，留着反而让英文客户以为是乱码。
    纯中文依据（如"同类工程造价统计"）原样保留，并在表头注明为原文。
    """
    t = str(text or "").replace("表", "Table ")
    t = re.sub(r"[（(][^）)]*[\u4e00-\u9fff][^）)]*[）)]", "", t)
    t = re.sub(r"[\u4e00-\u9fff]+[^;；,，]*", "", t)
    t = re.sub(r"\s*[；;]\s*", "; ", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ；;，,·")
    return t or str(text or "")


_TEXT = {
    "zh": {
        "title": "# 项目阈值确认单",
        "project": "项目：%s",
        "version": "计算版本：citygrid %s",
        "lead": "本表列出**仅本算例**采用的限值偏离，未列入的限值一律按规则库默认值执行。"
                "所有数值由同一套引擎实算得出，改前改后各跑一遍。",
        "none": "本算例未采用任何偏离默认值的限值。",
        "head": "| 指标 | 覆盖符号 | 默认限值 | 采用限值 | 本算例实测 | 结论变化 | 依据 |",
        "flip_h": "## 结论翻转",
        "flip_need": "翻转项必须在设计说明中逐条披露；未翻转的偏离不影响本版结论，但仍需留档。",
        "flip_none": "无。上述偏离不改变本算例任何一条结论的通过状态。",
        "same_h": "## 未构成偏离",
        "same_body": "客户要求值与默认一致，已核对，无需偏离：%s。",
        "note_h": "## 说明",
        "sign_h": "## 确认",
        "sign_head": "| 角色 | 姓名 / 单位 | 日期 |",
        "sign_designer": "| 设计方 |  |  |",
        "sign_client": "| 委托方 |  |  |",
        "sign_note": "本确认单一式两份，随交付物归档；后续若调整限值，须重新出具。",
        "pass": "通过",
        "fail": "不通过",
        "same": "不变",
    },
    "en": {
        "title": "# Project Threshold Confirmation Sheet",
        "project": "Project: %s",
        "version": "Computed with: citygrid %s",
        "lead": "This sheet lists the limit deviations applied **to this case only**; every limit "
                "not listed here follows the default in the rule set. All figures come from the "
                "same engine, run once before and once after the change.",
        "none": "No deviation from the default limits was applied to this case.",
        "head": "| Check | Override key | Default limit | Adopted limit | This case | Verdict | Basis |",
        "flip_h": "## Verdicts that changed",
        "flip_need": "Each flipped verdict must be disclosed item by item in the design statement. "
                     "Deviations that did not flip a verdict still need to be on file.",
        "flip_none": "None. The deviations above do not change any verdict in this case.",
        "same_h": "## Not a deviation",
        "same_body": "The requested values equal the defaults; recorded for completeness: %s.",
        "note_h": "## Notes",
        "sign_h": "## Sign-off",
        "sign_head": "| Role | Name / organisation | Date |",
        "sign_designer": "| Designer |  |  |",
        "sign_client": "| Client |  |  |",
        "sign_note": "Two copies, one per party, filed with the deliverables. Any later change to "
                     "a limit requires a new sheet.",
        "pass": "pass",
        "fail": "fail",
        "same": "unchanged",
    },
}


def sheet(city, extra, project="", note="", version="", lang="zh"):
    """生成一份《项目阈值确认单》（markdown）。lang 取 zh 或 en。

    为什么要有这张单子
    ------------------
    客户口头说"我们这儿放到 2.1"，如果不落成书面，责任会回到设计方身上：
    出了事谁也说不出当初是谁拍的。这张单子把每一处放宽都钉在三件事上——
    依据哪条条文、本算例的实测值、放宽后哪些结论发生翻转——最后留签名栏。

    只用实算结果填表，不含任何"建议"或"通常做法"。
    """
    T = _TEXT.get(lang, _TEXT["zh"])
    ov = dict(extra or {})
    rules = load()
    before = {i["id"]: i for i in ck.run(city, rules)}
    after = {i["id"]: i for i in ck.run(city, rules, extra=ov)}
    keys = allowed_keys(rules)
    en = lang == "en"

    rows, same_rows, flipped = [], [], {}
    for name in sorted(ov):
        for rid, side, basis in keys.get(name, []):
            b, a = before[rid], after[rid]
            same = (b["min"] == a["min"] and b["max"] == a["max"])
            changed = b["ok"] != a["ok"]
            if changed:
                flipped[rid] = (b["ok"], a["ok"])
            row = {
                "item": ITEM_EN.get(rid, b["item"]) if en else b["item"],
                "id": rid, "name": name, "side": side,
                "base": ck._fmt_limit(b), "now": ck._fmt_limit(a),
                "value": b["value"], "basis": _basis_en(basis) if en else basis,
                "changed": changed, "same": same,
                "result": ("%s → %s" % (T["pass"] if b["ok"] else T["fail"],
                                        T["pass"] if a["ok"] else T["fail"]))
                if changed else T["same"],
            }
            (same_rows if same else rows).append(row)

    L = [T["title"], ""]
    meta = []
    if project:
        meta.append(T["project"] % project)
    if version:
        meta.append(T["version"] % version)
    if meta:
        L.append("　·　".join(meta))
        L.append("")
    L.append(T["lead"])
    L.append("")
    if not rows:
        L.append(T["none"])
        L.append("")
    L.append(T["head"])
    L.append("|---|---|---|---|---|---|---|")
    for r in rows:
        val = "—" if r["value"] is None else "%.2f" % r["value"]
        label = "%s (%s)" if en else "%s（%s）"
        L.append(("| " + label + " | `%s` | %s | %s | %s | %s | %s |") % (
            r["item"], r["id"], r["name"], r["base"], r["now"], val,
            r["result"], r["basis"]))
    L.append("")

    if flipped:
        L.append(T["flip_h"])
        L.append("")
        for rid, (b, a) in flipped.items():
            label = ITEM_EN.get(rid, "") if en else ""
            head = "%s %s" % (rid, label) if label else rid
            L.append("- **%s**：%s → %s" % (
                head, T["pass"] if b else T["fail"], T["pass"] if a else T["fail"])
                if not en else
                "- **%s**: %s → %s" % (head, T["pass"] if b else T["fail"],
                                       T["pass"] if a else T["fail"]))
        L.append("")
        L.append(T["flip_need"])
        L.append("")
    else:
        L.append(T["flip_h"])
        L.append("")
        L.append(T["flip_none"])
        L.append("")

    if same_rows:
        L.append(T["same_h"])
        L.append("")
        sep = ", " if en else "、"
        L.append(T["same_body"] % sep.join("`%s`" % r["name"] for r in same_rows))
        L.append("")

    if note:
        L.append(T["note_h"])
        L.append("")
        L.append(note)
        L.append("")

    L.append(T["sign_h"])
    L.append("")
    L.append(T["sign_head"])
    L.append("|---|---|---|")
    L.append(T["sign_designer"])
    L.append(T["sign_client"])
    L.append("")
    L.append(T["sign_note"])
    return "\n".join(L)
