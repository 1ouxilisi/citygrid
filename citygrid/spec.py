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

from . import check as ck

__all__ = ["allowed_keys", "parse", "overrides", "impact", "load"]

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
