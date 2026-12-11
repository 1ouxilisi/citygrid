# -*- coding: utf-8 -*-
"""一件活跑完：从一个文件夹到一份可发的交付目录。

为什么要有这个模块
------------------
前面几个命令各自解决一件事：体检、确认限值、写说明、查原文。真要交付时，
人还是得记住"先跑哪个、输出放哪、哪份漏了没做"。这就是「每次交付都一样」
最容易崩的地方——不是能力不够，是流程靠记性。

``citygrid job`` 把这件事变成一个动作：给一个客户文件夹，出来一个交付目录，
外加一份交付清单，写清哪几份成、哪几份没做、为什么没做、哪些还等人拍。

它同时机检 QC.md 里能自动查的几条（禁词、暗示可签字、版本号、验证入口），
不过就明写不过 —— 不装作过了。
"""
import datetime
import os
import re

from . import aiguard as guard
from . import explain as ex
from . import probe as prb
from . import spec as sp
from . import check as ck
from .gen import City

__all__ = ["QC_RULES", "plan", "run", "qc_check"]

# QC.md 中可机检的几条；其余（干净机器复跑、客户视角）必须人看，这里不冒充
BANNED = {
    "B2": ("没有“领先/最优/行业第一”这类词",
           ["领先", "最优", "最佳", "行业第一", "业内首创", "best-in-class", "world-leading"]),
    "B3": ("没有暗示“可签字”",
           ["stamped", "certified", "approved for construction", "可直接施工", "可直接报审"]),
}
QC_RULES = dict(BANNED)


def _read(p):
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            with open(p, encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, LookupError):
            continue
    return ""


def _files(folder):
    out = []
    for fn in sorted(os.listdir(folder)):
        p = os.path.join(folder, fn)
        if os.path.isfile(p):
            out.append(p)
    return out


def _find(files, names, exts=()):
    for p in files:
        base = os.path.basename(p).lower()
        if base in names:
            return p
        if exts and os.path.splitext(base)[1] in exts:
            return p
    return None


def plan(folder):
    """看文件夹里有什么，决定能跑哪几步。缺输入就明写缺什么，不猜。"""
    files = _files(folder)
    table = _find(files, {"input.xlsx", "客户来表.xlsx", "input.csv"}, (".xlsx", ".csv"))
    over = _find(files, {"override.txt", "覆盖.txt"})
    cfg = _find(files, {"city.json", "config.json", "算例.json"}, (".json",))
    note = _find(files, {"note.md", "说明.md"})

    steps = [
        {"key": "probe", "title": "体检客户来表", "need": "一个 .xlsx / .csv",
         "path": table,
         "why": "" if table else "文件夹里没有 .xlsx / .csv，跳过体检"},
        {"key": "spec", "title": "出具阈值确认单", "need": "override.txt + 算例 json",
         "path": over,
         "why": "" if (over and cfg) else
                ("没有 override.txt" if not over else "有覆盖表但没有算例 json")},
        {"key": "explain", "title": "校核并写说明", "need": "算例 json",
         "path": cfg,
         "why": "" if cfg else "没有算例 json（city.json / config.json / 算例.json）"},
    ]
    return {"folder": folder, "table": table, "override": over, "config": cfg,
            "note": note, "files": files, "steps": steps}


def qc_check(texts):
    """texts: [(文件名, 内容)]。返回可机检项的结果；不可机检的不列，免得给人虚假的齐全感。"""
    out = []
    for rid, (name, words) in sorted(QC_RULES.items()):
        hits = []
        for fn, txt in texts:
            for w in words:
                for m in re.finditer(re.escape(w), txt):
                    line = txt.count("\n", 0, m.start()) + 1
                    hits.append("%s:%d「%s」" % (fn, line, w))
        out.append({"id": rid, "name": name, "ok": not hits, "hits": hits[:5]})

    # 每份交付文档都要带版本号，否则客户分不清手里是哪一版
    from . import __version__
    missing = [fn for fn, txt in texts if __version__ not in txt]
    out.append({"id": "A5", "name": "交付文档带版本号",
                "ok": not missing, "hits": missing[:5]})
    return out


def run(folder, out="./delivery", project="", note=""):
    """跑完整流程，返回 {files, pending, qc, steps}。任何一步失败不中断其余步骤。"""
    from . import __version__
    p = plan(folder)
    os.makedirs(out, exist_ok=True)
    written, pending, errors = [], [], []

    table = p["table"]
    if table:
        try:
            txt = prb.report(table)
            fp = os.path.join(out, "01-体检报告.md")
            with open(fp, "w", encoding="utf-8") as f:
                f.write(txt + "\n")
            written.append(fp)
            m = re.search(r"待确认（(\d+) 列）", txt)
            if m and int(m.group(1)):
                pending.append("体检报告有 %s 列待确认" % m.group(1))
        except (OSError, ValueError) as e:
            errors.append("体检失败：%s" % e)

    city = None
    if p["config"]:
        try:
            import json
            with open(p["config"], encoding="utf-8") as f:
                city = City(json.load(f)).compute()
        except (OSError, ValueError, KeyError) as e:
            errors.append("算例读不了：%s" % e)

    if city is not None and p["override"]:
        try:
            ov = sp.parse(_read(p["override"]))
            txt = sp.sheet(city, ov, project=project, note=note, version=__version__)
            fp = os.path.join(out, "02-阈值确认单.md")
            with open(fp, "w", encoding="utf-8") as f:
                f.write(txt + "\n")
            written.append(fp)
            if "设计方 |  |  |" in txt:
                pending.append("确认单未签字")
        except sp.SpecError as e:
            errors.append("覆盖表有误：%s" % e)

    if city is not None:
        try:
            issues = ck.run(city)
            sm = ck.summary(issues)
            txt = ex.explain_all(issues, sm)
            guard.assert_clean(txt, guard.whitelist(city, issues, sm), where="校核说明")
            fp = os.path.join(out, "03-校核说明.md")
            with open(fp, "w", encoding="utf-8") as f:
                f.write("# 校核说明（citygrid %s）\n\n%s\n" % (__version__, txt))
            written.append(fp)
            if sm["error"]:
                pending.append("校核有 %d 条严重项未处理" % sm["error"])
        except (guard.ForeignNumber, ValueError) as e:
            errors.append("校核说明未通过数字审计：%s" % e)

    if city is not None:
        try:
            from . import shortfall as osf
            txt = osf.report(city, project=project, version=__version__)
            fp = os.path.join(out, "04-未达标说明.md")
            with open(fp, "w", encoding="utf-8") as f:
                f.write(txt)
            written.append(fp)
            _t, _b, _h, _s, _i = osf.counts(city)
            if _h:
                pending.append("未达标 %d 项，其中硬性 %d 项需决策" % (_b, _h))
        except ValueError as e:
            errors.append("未达标说明生成失败：%s" % e)

    texts = [(os.path.basename(fp), _read(fp)) for fp in written]
    qc = qc_check(texts)
    manifest = _manifest(p, written, pending, errors, qc, project, __version__)
    mp = os.path.join(out, "00-交付清单.md")
    with open(mp, "w", encoding="utf-8") as f:
        f.write(manifest)
    return {"files": written + [mp], "pending": pending, "qc": qc,
            "errors": errors, "steps": p["steps"]}


def _manifest(p, written, pending, errors, qc, project, version):
    L = ["# 交付清单", ""]
    L.append("项目：%s　·　生成：%s　·　citygrid %s" % (
        project or "（未填）",
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), version))
    L.append("")
    L.append("## 本次做了什么")
    L.append("")
    L.append("| 步骤 | 输入 | 结果 |")
    L.append("|---|---|---|")
    for s in p["steps"]:
        got = "已完成" if s["path"] and not s["why"] else "未执行"
        src = os.path.basename(s["path"]) if s["path"] else "—"
        L.append("| %s | %s | %s%s |" % (
            s["title"], src, got, ("（%s）" % s["why"]) if s["why"] else ""))
    L.append("")
    L.append("## 产出文件")
    L.append("")
    for fp in written:
        L.append("- `%s`" % os.path.basename(fp))
    L.append("")
    if pending:
        L.append("## 待办（不处理完不算交付完成）")
        L.append("")
        for x in pending:
            L.append("- %s" % x)
        L.append("")
    if errors:
        L.append("## 未通过")
        L.append("")
        for x in errors:
            L.append("- %s" % x)
        L.append("")
    L.append("## QC 自检（只列可机检的几条，其余须人看）")
    L.append("")
    L.append("| # | 检查 | 结果 |")
    L.append("|---|---|---|")
    for q in qc:
        L.append("| %s | %s | %s |" % (
            q["id"], q["name"],
            "通过" if q["ok"] else "不过：" + "；".join(q["hits"])))
    L.append("")
    L.append("不可机检的项：A1 测试全绿、A2 数字可重算、A3 手算复核、C1 干净机器复跑、"
             "C2 解压后独立跑、D1~D3 客户视角、E1~E2 商务条款。这些得人看。")
    L.append("")
    L.append("## 你可以怎么验我")
    L.append("")
    L.append("```bash")
    # 不写死测试条数：数字每次迭代都会变，交付物里过期一次就够毁掉信任
    L.append("python3 -m pytest citygrid/tests -q          # 期望全部通过，0 failed")
    L.append("python3 -m citygrid check -c <算例>.json     # 数字与说明逐条对得上")
    L.append("python3 -m citygrid ask \"<某个指标>\"          # 依据条文，直接给原文和行号")
    L.append("```")
    L.append("")
    L.append("三分钟内对不上的地方，指出来，我改。")
    return "\n".join(L) + "\n"
