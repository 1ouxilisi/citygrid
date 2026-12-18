#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一件活打包：算例 JSON 进去，客户能直接收的 zip 出来。

组成（城市级，Standard / Premium 档）：
  1. 六张 A2 图纸（PDF + DXF）
  2. 技术指标报告（docx）
  3. 设备材料与投资估算（xlsx）
  4. 英文发现备忘录（md + pdf）

用法：
    python3 scripts/pack_delivery.py -c citygrid/examples/shanghai_shibei.json \\
        --project "Shanghai Shibei distribution network" -o delivery/

为什么要这个脚本：第一单进来时，人最容易漏的是"备忘录没写"和"zip 里混进了 __pycache__"，
这两件都不该在客户面前发生。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from citygrid import __version__, enmemo                       # noqa: E402
from citygrid import check as ck                               # noqa: E402
from citygrid.gen import City                                  # noqa: E402

NOTE = """{project}
citygrid {version} — one case

What is in this folder
----------------------
drawings/     six A2 sheets, PDF + DXF (mm units, CAD-ready)
report/       技术指标报告.docx — engineering report (Chinese)
             设备材料与投资估算.xlsx — bill of quantities and cost (Chinese)
memo/         findings-memo.md / .pdf — English reading of the same results
case.json     the input model — every number in this folder comes from it

Language
--------
The report set and the drawing title blocks are in Chinese: they cite
GB/T 50293, GB 50059 and GB 50613 by clause number and article text that
exist only in Chinese. The memo in memo/ is the English reading — which
clauses failed, by how much, and what fixing them costs.

Reproduce
---------
Every number here comes from one input file. To re-run:
    python3 -m citygrid build -c case.json -o out

Not covered
-----------
Earthing, reliability indices and protection settings are outside the 20
clauses. The investment figure is a reference estimate, not a quotation.
"""


SC_NOTE = """{project}
citygrid {version} — short-circuit check

What is in this folder
----------------------
result.xlsx       Result / Impedance / Meta — the calculation itself, English
short-circuit.md  one to two pages: what was checked, the reading against switchgear
                  ratings, and what the number does not cover
                  (.pdf when the build machine has pandoc + chromium)

Nothing here is in Chinese, including the workbook: this tier has no Chinese
deliverable and needs none.

Reproduce
---------
    python3 -m citygrid sc -i input.xlsx -o result.xlsx

Not covered
-----------
Meshed networks, motor contribution, the minimum current case used for
protection grading, thermal equivalent current, earthing and arc flash.
"""


def pack_sc(xlsx, project, client, out_root, no_zip=False):
    """$350 档：客户表进去，结果工作簿 + 一页英文说明出来。"""
    from citygrid import scnote
    from citygrid.iec60909 import read_excel, solve, write_excel


    slug = "".join(ch if ch.isalnum() else "-" for ch in project)[:40].strip("-") or "case"
    out = os.path.join(out_root, slug)

    print("1/3 读客户表并算")
    try:
        net = read_excel(xlsx)
    except ValueError as e:                 # 表格不合格就当场退回，不出半个交付包
        lines = [ln for ln in str(e).splitlines() if ln.startswith("  - ")]
        print("客户表未通过体检，%d 处要改（未生成交付包）：" % len(lines))
        for ln in lines:
            print(ln)
        return 2
    res = solve(net)
    if os.path.isdir(out):                  # 体检过了才建目录，退回时不留半个包
        shutil.rmtree(out)
    os.makedirs(out)
    wb = os.path.join(out, "result.xlsx")
    write_excel(res, wb)
    print("  · Ik'' = %.2f kA  ip = %.1f kA  R/X = %.3f"
          % (res["ik_ka"], res["ip_ka"], res["r_over_x"]))

    print("2/3 英文说明")
    txt = scnote.note(res, net, project=project, client=client,
                      version=__version__, sheet=os.path.basename(xlsx))
    md = os.path.join(out, "short-circuit.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(txt)
    pdf = md.replace(".md", ".pdf")
    ok = render_pdf(md, pdf)
    if ok:
        os.remove(pdf.replace(".pdf", ".html"))
    print("  · %s%s" % (os.path.basename(md), " + pdf" if ok else ""))

    print("3/3 交付说明")
    msg = os.path.join(out_root, slug + "-message.txt")
    with open(msg, "w", encoding="utf-8") as f:
        f.write(scnote.delivery_message(res))
    print("  · %s（发客户的那条，数已按本单填好）" % os.path.basename(msg))
    with open(os.path.join(out, "README.txt"), "w", encoding="utf-8") as f:
        f.write(SC_NOTE.format(project=project, version=__version__))

    if no_zip:
        print("完成 → %s" % out)
        return 0
    zpath = out.rstrip("/") + ".zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(out)):
            p = os.path.join(out, name)
            if os.path.isfile(p) and not name.endswith((".pyc", ".html")):
                z.write(p, name)
    print("完成 → %s（%d 个文件，%.2f MB）"
          % (zpath, len(zipfile.ZipFile(zpath).namelist()),
             os.path.getsize(zpath) / 1048576))
    return 0


def run(cmd):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if p.returncode not in (0, 1):        # build 用 1 表示"有严重不通过"
        print(p.stdout[-2000:] + p.stderr[-2000:])
        raise SystemExit("命令失败：" + " ".join(cmd))
    return p.stdout


def render_pdf(md_path, pdf_path):
    """md → pdf，走 pandoc + chromium；没有这两个工具就只留 md。"""
    if not (shutil.which("pandoc") and shutil.which("chromium")):
        print("  · 没有 pandoc/chromium，跳过 pdf（md 已生成）")
        return False
    css = os.path.join(tempfile.mkdtemp(), "memo.css")
    with open(css, "w", encoding="utf-8") as f:
        f.write("@page{size:A4;margin:16mm 15mm}"
                "body{font:9.6pt/1.5 Arial,sans-serif;color:#1a1a1a}"
                "h1{font-size:17pt;margin:0 0 4pt}"
                "h2{font-size:11.5pt;margin:14pt 0 4pt;border-bottom:.6pt solid #999;padding-bottom:2pt}"
                "table{width:100%;border-collapse:collapse;font-size:8.4pt;margin:4pt 0}"
                "th,td{border-bottom:.4pt solid #ccc;padding:2.4pt 3pt;text-align:left}"
                "th{background:#f2f2f2}ul{margin:4pt 0 4pt 14pt}p{margin:4pt 0}")
    html = pdf_path.replace(".pdf", ".html")
    subprocess.run(["pandoc", md_path, "-f", "markdown", "-t", "html5", "-s",
                    "--metadata", "title= ", "-c", css, "-o", html],
                   capture_output=True)
    subprocess.run(["chromium", "--headless", "--disable-gpu", "--no-sandbox",
                    "--no-pdf-header-footer", "--virtual-time-budget=6000",
                    "--print-to-pdf=" + pdf_path, html], capture_output=True)
    return os.path.exists(pdf_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--config", help="城市级算例 JSON（Standard/Premium 档）")
    ap.add_argument("--sc", metavar="XLSX", help="客户填的短路输入表（$350 档）")
    ap.add_argument("-o", "--output", default="delivery")
    ap.add_argument("--project", default="")
    ap.add_argument("--client", default="")
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--split-mb", type=float, default=0,
                    help="整包超过这个体积时，另出 -small（不含 DXF/PNG）与 -cad（只有 DXF）两个包")
    a = ap.parse_args()
    if bool(a.config) == bool(a.sc):
        ap.error("要么 -c <算例 JSON>，要么 --sc <客户 xlsx>，二选一")

    if a.sc:
        project = a.project or os.path.splitext(os.path.basename(a.sc))[0]
        return pack_sc(a.sc, project, a.client, a.output, a.no_zip)

    cfg = json.load(open(a.config, encoding="utf-8"))
    project = a.project or cfg.get("name", "case")
    slug = "".join(ch if ch.isalnum() else "-" for ch in project)[:40].strip("-") or "case"
    out = os.path.join(a.output, slug)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "memo"), exist_ok=True)

    print("1/3 出图纸、报告、清册")
    run([sys.executable, "-m", "citygrid", "build", "-c", a.config,
         "-o", out, "-q"])

    # 归位：README 里写的是 drawings/ report/ memo/，包里就得真是这三个目录
    os.makedirs(os.path.join(out, "drawings"), exist_ok=True)
    os.makedirs(os.path.join(out, "report"), exist_ok=True)
    for name in sorted(os.listdir(out)):
        src = os.path.join(out, name)
        if not os.path.isfile(src):
            continue
        if name.startswith("G-") and name.endswith((".pdf", ".dxf", ".png")):
            shutil.move(src, os.path.join(out, "drawings", name))
        elif name.endswith((".docx", ".xlsx")):
            shutil.move(src, os.path.join(out, "report", name))

    print("2/3 英文备忘录")
    c = City(cfg).compute()
    issues = ck.run(c)
    sm = ck.summary(issues)
    txt = enmemo.memo(c, issues, sm, project=project, version=__version__,
                      client=a.client)
    md = os.path.join(out, "memo", "findings-memo.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write(txt)
    pdf = os.path.join(out, "memo", "findings-memo.pdf")
    ok = render_pdf(md, pdf)
    if ok:
        os.remove(pdf.replace(".pdf", ".html"))
    print("  · %s%s" % (os.path.basename(md), " + pdf" if ok else ""))

    # README 写着「To re-run: build -c case.json」，包里就得真有 case.json，
    # 否则客户照着敲只会得到 file not found。
    shutil.copyfile(a.config, os.path.join(out, "case.json"))

    print("3/3 交付说明（城市级打包不带 message.txt）")
    with open(os.path.join(out, "README.txt"), "w", encoding="utf-8") as f:
        f.write(NOTE.format(project=project, version=__version__))

    files = sum(len(fs) for _r, _d, fs in os.walk(out))
    if a.no_zip:
        print("完成 → %s（%d 个文件）" % (out, files))
        return 0
    zpath = out.rstrip("/") + ".zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, fs in os.walk(out):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in fs:
                if name.endswith((".pyc", ".html")):
                    continue
                p = os.path.join(root, name)
                z.write(p, os.path.relpath(p, out))
    size = os.path.getsize(zpath) / 1048576
    print("完成 → %s（%d 个文件，%.1f MB）"
          % (zpath, len(zipfile.ZipFile(zpath).namelist()), size))

    if a.split_mb and size > a.split_mb:
        small = out.rstrip("/") + "-small.zip"
        cad = out.rstrip("/") + "-cad.zip"
        for target, keep in ((small, lambda n: not n.endswith((".dxf", ".png"))),
                             (cad, lambda n: n.endswith(".dxf"))):
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
                for root, dirs, fs in os.walk(out):
                    dirs[:] = [d for d in dirs if d != "__pycache__"]
                    for name in fs:
                        if name.endswith((".pyc", ".html")) or not keep(name):
                            continue
                        p = os.path.join(root, name)
                        z.write(p, os.path.relpath(p, out))
            print("  · %s（%.2f MB）" % (os.path.basename(target),
                                        os.path.getsize(target) / 1048576))
    return 0


if __name__ == "__main__":
    sys.exit(main())