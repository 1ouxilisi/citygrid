#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把真实测试条数同步进所有对外文件。

为什么要有这个脚本
------------------
测试条数会被写进 README、VERIFY、QC、交付包入口、Upwork 文案、视频逐字稿。
每加一项测试，这些地方全部过期——而这轮已经漏过三次（299→301→304→310），
每次都是"文案说 304，实跑 310"，客户一跑就发现对不上。

数字写死在文档里是必然的（客户要知道该看到多少），所以把同步做成一条命令：
    python3 scripts/sync_counts.py

它只做一件事：跑一遍 pytest，拿到真实条数，替换下面 FILES 里的旧数字。
不改任何别的字，替换前打印将要改的位置，改完再打印一次。
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UP = os.path.dirname(ROOT)

FILES = [
    os.path.join(ROOT, "README.md"),
    os.path.join(ROOT, "VERIFY.md"),
    os.path.join(ROOT, "QC.md"),
    os.path.join(UP, "城市电网设计包", "_src", "pack.py"),
    os.path.join(UP, "英文作品集", "Upwork-Profile-与-Portfolio-文案.md"),
    os.path.join(UP, "英文作品集", "Upwork-Project-Catalog-文案.md"),
    os.path.join(UP, "英文作品集", "Upwork-上线清单.md"),
    os.path.join(UP, "英文作品集", "Catalog-视频-3分钟逐字稿.md"),
    os.path.join(ROOT, "docs", "github-about.md"),
    os.path.join(ROOT, "docs", "one-pager-zh.md"),
    os.path.join(ROOT, "docs", "one-pager-en.md"),
]

# 数字后面跟这些词的地方，就是要同步的位置
PATTERNS = [
    r"(\d+)(\s+passed\b)",
    r"(\d+)(\s+tests\b)",
    r"(\d+)(\s+项测试)",
    r"(\d+)(\s*项测试)",
]

def real_count():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT,
                       capture_output=True, text=True)
    m = re.search(r"(\d+) passed", r.stdout + r.stderr)
    if not m:
        sys.exit("跑不出测试条数，先看 pytest 输出：\n" + (r.stdout or r.stderr)[-800:])
    return int(m.group(1))


def main():
    n = real_count()
    print("实测：%d passed" % n)
    touched = 0
    for path in FILES:
        if not os.path.exists(path):
            print("  缺文件，跳过：%s" % path)
            continue
        with open(path, encoding="utf-8") as f:
            old = f.read()
        new = old
        for pat in PATTERNS:
            new = re.sub(pat, lambda m: str(n) + m.group(2), new)
        if new != old:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
            touched += len(re.findall(r"\b%d\b" % n, new)) - len(re.findall(r"\b%d\b" % n, old))
            print("  已更新 %s" % os.path.relpath(path, UP))
    print("改动处数：%d" % max(touched, 0))
    print("提醒：视频逐字稿里的英文数字（three hundred and ten）脚本不转，手改。")
    print("下一步：python3 -m pytest -q 复核，再打包。")


if __name__ == "__main__":
    main()
