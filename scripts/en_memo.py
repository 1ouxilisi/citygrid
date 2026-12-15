#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""英文发现备忘录：给英文客户的一到两页，只写哪些条款没过、差多少、代价在哪。

为什么是脚本而不是第 21 个子命令：README 对外写着"命令行共 20 个子命令"，
多加一个就要连锁改 README、About、站点首屏、作品集 PDF、两份简历——为了一份
给客户的备忘录去动六处对外数字，不值。交付时它是脚本，不是产品的一部分。

用法：
    python3 scripts/en_memo.py -c citygrid/examples/shanghai_shibei.json \\
        --project "Shanghai Shibei distribution network" -o memo.md
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from citygrid import __version__, enmemo                      # noqa: E402
from citygrid import check as ck                              # noqa: E402
from citygrid.gen import City                                 # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-c", "--config", required=True)
    ap.add_argument("--scope", default=None, choices=["urban", "county", "metro"])
    ap.add_argument("-o", "--output", default=None, help="输出 .md；不给就打印")
    ap.add_argument("--project", default="", help="项目名，写在标题上")
    ap.add_argument("--client", default="", help="客户名，可留空")
    a = ap.parse_args()

    cfg = json.load(open(a.config, encoding="utf-8"))
    if a.scope:
        cfg["scope"] = a.scope
    c = City(cfg).compute()
    issues = ck.run(c)
    sm = ck.summary(issues)
    txt = enmemo.memo(c, issues, sm, project=a.project or c.name,
                      version=__version__, client=a.client)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt)
        print("written to %s" % a.output)
    else:
        print(txt)
    return 1 if sm["error"] else 0


if __name__ == "__main__":
    sys.exit(main())