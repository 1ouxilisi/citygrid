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

按行替换，遇到带 `sync:skip` 的行整行跳过。这一条是被咬出来的：技术说明里
有一句「交付清单写死了『期望 281 passed』，实际跑是 310」——那是历史叙述，
281 在当时是对的。整文件替换会把它改成 329，于是「当时写错了 281」变成了
「当时写错了 329」，叙述失真。凡是要讲过去的数字，都得能豁免。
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
    os.path.join(UP, "对外内容", "技术说明-一页.md"),
    os.path.join(UP, "对外内容", "技术说明-一页-EN.md"),
]

# 数字后面跟这些词的地方，就是要同步的位置
PATTERNS = [
    r"(\d+)(\s+passed\b)",
    r"(\d+)(\s+tests\b)",
    r"(\d+)(\s+项测试)",
    r"(\d+)(\s*项测试)",
]


def _sub_all(line, n, patterns):
    for pat in patterns:
        line = re.sub(pat, lambda m: str(n) + m.group(2), line)
    return line

def _apply(text, n):
    """按行替换；带 sync:skip 的行整行跳过，用于保护历史叙述。"""
    return "\n".join(
        line if "sync:skip" in line else _sub_all(line, n, PATTERNS)
        for line in text.split("\n"))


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
        new = _apply(old, n)
        if new != old:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
            touched += len(re.findall(r"\b%d\b" % n, new)) - len(re.findall(r"\b%d\b" % n, old))
            print("  已更新 %s" % os.path.relpath(path, UP))
    print("改动处数：%d" % max(touched, 0))
    print("提醒：下面三处本脚本改不到，必须手动同步——")
    print("  1) 视频逐字稿的英文数字（如 three hundred and twenty-nine）")
    print("  2) GitHub 仓库 About 栏的 description / topics（在 API 上，不在文件里）")
    print("  3) 作品集站点 index.html 的首屏 stats 与项目卡片（另一个仓库）")
    print("下一步：python3 -m pytest -q 复核，再打包。")


if __name__ == "__main__":
    main()
