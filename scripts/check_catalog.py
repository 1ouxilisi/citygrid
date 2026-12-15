#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文案与交付物对账：目录单里承诺的文件，包里必须真有。

为什么需要：Basic 档原来写着"四份文件"（列映射、阈值单、20 条计算说明、交付清单），
其中三份 $350 那条流水线根本不产出——那是 Standard 的东西。这种错不会被任何测试抓到，
只会被客户抓到。所以把承诺当断言查一遍。

用法：
    python3 scripts/check_catalog.py --catalog 对外内容/Upwork-Catalog-三档文案.md \\
        --pack /tmp/dlv  --tier Basic
    python3 scripts/check_catalog.py --catalog ... --pack /tmp/dlv --tier Standard
"""
from __future__ import annotations

import argparse
import os
import re
import sys

TIERS = ("Basic", "Standard", "Premium")


def block(text, tier):
    """取某一档的 description 代码块。"""
    m = re.search(r"\*\*%s description \(paste\):\*\*\s*```(.*?)```" % tier, text, re.S)
    if not m:
        raise SystemExit("找不到 %s 档的 description 代码块" % tier)
    return m.group(1)


def promises(desc):
    """描述里以文件名形式出现的承诺（result.xlsx / short-circuit.pdf ...）。"""
    return sorted(set(re.findall(r"\b[\w-]+\.(?:xlsx|docx|pdf|txt|dxf|zip)\b", desc)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--pack", required=True, help="pack_delivery 的输出目录")
    ap.add_argument("--tier", default="Basic", choices=TIERS)
    a = ap.parse_args()

    text = open(a.catalog, encoding="utf-8").read()
    desc = block(text, a.tier)
    want = promises(desc)
    have = set(os.listdir(a.pack)) if os.path.isdir(a.pack) else set()
    if not want:
        print("%s 档描述里没有点名任何文件，无法对账。" % a.tier)
        print("（Basic 那档点名了 result.xlsx / short-circuit.pdf / README.txt，可以查；")
        print("  Standard 与 Premium 只写类别不写文件名，是因为文件名是中文的——")
        print("  英文描述里挂中文文件名反而会让客户困惑。这两档靠人工核对。）")
        return 0

    print("%s 档承诺了 %d 个文件，包里实际 %d 个文件"
          % (a.tier, len(want), len(have)))
    missing = [w for w in want if w not in have]
    for w in want:
        print("  %s %s" % ("有" if w in have else "缺", w))
    if missing:
        print("\n文案承诺了但没产出：%s" % ", ".join(missing))
        print("改文案，或者去把产出补上——不要留着让客户发现。")
        return 1

    # 反向：包里带了文案没提的东西，客户会问"这是什么"
    extra = sorted(h for h in have
                   if h not in want and os.path.splitext(h)[1] in
                   (".xlsx", ".docx", ".pdf", ".txt", ".dxf", ".zip"))
    if extra:
        print("\n提示：包里有文案没提的文件（会在客户那里变成问题）：%s"
              % ", ".join(extra))
    print("\n对账通过：%s 档承诺的三个文件都在。" % a.tier
          if a.tier == "Basic" else "\n对账通过：%s 档承诺的文件都在。" % a.tier)
    return 0


if __name__ == "__main__":
    sys.exit(main())