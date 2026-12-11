# -*- coding: utf-8 -*-
"""本地检索：在 20 条规则、算例与本仓库文档里找原文，不联网、不生成结论。

为什么需要它
------------
"上海那个 2.01 的容载比为什么算超"这类问题，答案散在 rules.json 的 basis 字段、
算例 JSON 的参数、和几份 markdown 里。翻文件比算一遍更费时间。

这一层只做一件事：**把原文和出处端到你面前**。它不总结、不推断、不调模型——
结论请走 ``explain``，那里有校核结果做底。

检索用的是字符二元组 + IDF，纯标准库。中文没分词也能命中：
"容载比"被切成"容载/载比"，和文中同样切法对得上。
"""
import json
import math
import os
import re

__all__ = ["collect", "search"]

_TOKEN = re.compile(r"[a-zA-Z_][a-zA-Z0-9_.\-]*|\d+(?:\.\d+)?|[\u4e00-\u9fff]+")

# 疑问词与虚词：出现频率极高但不指向任何内容，留着只会让"为什么"三个字
# 命中一堆无关标题。
_STOP = {"为什么", "怎么", "如何", "什么", "哪些", "哪个", "是否", "请问",
         "为什", "么样", "多少", "可以", "需要", "我们", "这个", "一下"}


def _tokens(text):
    out = []
    for m in _TOKEN.finditer(text or ""):
        s = m.group(0)
        if s and "\u4e00" <= s[0] <= "\u9fff":
            if len(s) == 1:
                out.append(s)
            else:
                out.extend(s[i:i + 2] for i in range(len(s) - 1))
        else:
            out.append(s.lower())
    return out


def _docs(root):
    """收集可检索的文本单元：每条规则一段，每个文件按段落切。"""
    docs = []

    rules_path = os.path.join(root, "citygrid", "rules.json")
    if os.path.exists(rules_path):
        with open(rules_path, encoding="utf-8") as f:
            for r in json.load(f)["rules"]:
                body = " ".join(str(r.get(k, "")) for k in
                                ("id", "item", "basis", "advice", "key"))
                docs.append({"src": "citygrid/rules.json", "line": 0,
                             "title": r["id"], "text": body})

    root_js = os.path.join(root, "citygrid", "rules.json")
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in {".git", "__pycache__", ".pytest_cache", "out", "_preview"}]
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root)
            if rel == "citygrid/rules.json":
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".md", ".json"):
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            if ext == ".json":
                # 算例只索引文件名与顶层键，避免把几百行数字灌进索引
                try:
                    top = sorted(json.loads(text).keys())
                except (ValueError, AttributeError):
                    top = []
                docs.append({"src": rel, "line": 1, "title": fn,
                             "text": " ".join(top)})
                continue
            for lineno, para in _paragraphs(text):
                docs.append({"src": rel, "line": lineno, "title": fn, "text": para})

    return docs, os.path.exists(root_js)


def _is_heading(text):
    return text.lstrip().startswith("#") and len(text) < 80


def _paragraphs(text):
    """按空行切段，返回 (起始行号, 段落文本)。"""
    buf, start = [], 1
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.strip():
            if not buf:
                start = lineno
            buf.append(line.strip())
        elif buf:
            yield start, " ".join(buf)
            buf = []
    if buf:
        yield start, " ".join(buf)


def collect(root):
    docs, _ = _docs(root)
    for d in docs:
        d["tf"] = {}
        for t in _tokens(d["text"]):
            d["tf"][t] = d["tf"].get(t, 0) + 1
        d["len"] = max(1, sum(d["tf"].values()))
    return docs


def search(query, root=".", top=6, min_score=0.15):
    """返回 [(得分, 文档)]，按相关度降序。得分低于 min_score 的不返回。"""
    docs = collect(root)
    if not docs:
        return []
    n = len(docs)
    q = [t for t in _tokens(query) if t not in _STOP]
    if not q:
        return []
    qset = set(q)

    df = {}
    for d in docs:
        for t in set(d["tf"]):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1.0 + n / (1.0 + df.get(t, 0))) for t in qset}

    hits = []
    for d in docs:
        s, matched = 0.0, 0
        for t in qset:
            if t in d["tf"]:
                matched += 1
                s += idf[t] * (1.0 + math.log(d["tf"][t]))
        # 覆盖率：只命中一个词就上榜的段落，基本都是巧合
        if s <= 0 or matched < max(1, len(qset) * 0.34):
            continue
        s /= math.sqrt(d["len"])              # 长段落不该靠长度取巧
        if _is_heading(d["text"]):
            s *= 0.5                          # 标题能定位，但信息量低于正文
        hits.append((s, d))
    hits.sort(key=lambda x: -x[0])
    if not hits:
        return []
    best = hits[0][0]
    return [(s, d) for s, d in hits if s >= best * min_score][:top]


def render(query, hits):
    """把命中结果排成可读文本；出处写到文件与行号，便于回原文核对。"""
    if not hits:
        return "没有命中。换一个更具体的词，比如规则编号、指标名或算例文件名。"
    lines = ["查询：%s" % query, ""]
    for s, d in hits:
        where = "%s:%d" % (d["src"], d["line"]) if d["line"] else d["src"]
        text = d["text"]
        if len(text) > 220:
            text = text[:220] + "…"
        lines.append("- **%s**（%s，相关度 %.2f）" % (d["title"], where, s))
        lines.append("  %s" % text)
    return "\n".join(lines)
