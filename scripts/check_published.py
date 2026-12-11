#!/usr/bin/env python3
"""检查「对外发布面」上写的测试数，是否等于仓库实际的测试数。

为什么单独一个脚本：sync_counts.py 只能改本仓库里的文件。GitHub 的 About
栏、作品集站点的 index.html 在远端（另一个仓库，还是 API 上的字段），它改
不到，也检查不到。这一轮就栽在这上面——仓库改成 332 了，About 还挂着 237，
站点首屏还写着 233，三处各自为政，谁也不知道对方过期。

用法：
    GITHUB_TOKEN=ghp_xxx python3 scripts/check_published.py
    python3 scripts/check_published.py --token ghp_xxx
    python3 scripts/check_published.py --offline    # 只报本地数，跳过远端

退出码：0 全部一致；1 有不一致；2 拿不到远端数据。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import urllib.request

REPO = "1ouxilisi/citygrid"
SITE = "1ouxilisi/1ouxilisi.github.io"

# (显示名, 取数函数名, 正则)  —— 正则第 1 组是数字
CHECKS = [
    ("GitHub About", "repo", r"(\d+) tests"),
    ("站点首屏 stats", "index", r"<b>(\d+)</b>\s*<span>citygrid 自动化测试"),
    ("站点章节导语", "index", r"从\s*(\d+)\s*项测试"),
    ("站点项目卡 metric", "index", r'<div class="metric"><b>(\d+)</b>'),
]


def local_count() -> int:
    """跑一遍 pytest，拿真实条数。"""
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--collect-only"],
        capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    )
    m = re.search(r"(\d+) tests? collected", out.stdout)
    if not m:
        raise SystemExit("拿不到测试条数，先确认 pytest 能跑")
    return int(m.group(1))


def _get(url: str, token: str, raw: bool = False) -> str:
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "citygrid-check"}
    headers["Accept"] = "application/vnd.github.raw" if raw else "application/vnd.github+json"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    if raw:
        return body.decode("utf-8", "ignore")
    data = json.loads(body)
    if "content" in data:
        return base64.b64decode(data["content"]).decode("utf-8", "ignore")
    return json.dumps(data, ensure_ascii=False)


def fetch(kind: str, token: str) -> str:
    api = "https://api.github.com"
    if kind == "repo":
        return _get(f"{api}/repos/{REPO}", token)
    if kind == "index":
        return _get(f"{api}/repos/{SITE}/contents/index.html", token)
    raise ValueError(kind)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()

    actual = local_count()
    print(f"仓库实际：{actual} 项测试\n")
    if a.offline:
        print("（--offline：跳过远端核对）")
        return 0
    if not a.token:
        print("没有 token。设 GITHUB_TOKEN 或用 --token。", file=sys.stderr)
        return 2

    cache: dict[str, str] = {}
    bad = 0
    for name, kind, pat in CHECKS:
        try:
            if kind not in cache:
                cache[kind] = fetch(kind, a.token)
            m = re.search(pat, cache[kind])
        except Exception as e:  # 网络/权限问题不算不一致，但要报出来
            print(f"  ??  {name}: 取不到（{type(e).__name__}）")
            bad += 1
            continue
        if not m:
            print(f"  ??  {name}: 页面上找不到这个数字（正则没命中，可能改版了）")
            bad += 1
            continue
        got = int(m.group(1))
        if got == actual:
            print(f"  ok  {name}: {got}")
        else:
            print(f"  !!  {name}: 写着 {got}，实际 {actual}")
            bad += 1

    print()
    if bad:
        print(f"{bad} 处不一致或取不到。改完记得三个地方一起动：仓库文件、About、站点。")
        return 1
    print("全部一致。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
