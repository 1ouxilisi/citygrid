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
import io
import json
import os
import re
import subprocess
import sys
import urllib.request
import zipfile

REPO = "1ouxilisi/citygrid"
SITE = "1ouxilisi/1ouxilisi.github.io"

# (显示名, 取数函数名, 正则)  —— 正则第 1 组是数字
CHECKS = [
    ("GitHub About", "repo", r"(\d+) tests"),
    ("站点首屏 stats", "index", r"<b>(\d+)</b>\s*<span>citygrid 自动化测试"),
    ("站点章节导语", "index", r"从\s*(\d+)\s*项测试"),
    # 只认 citygrid 卡那一格：首页后来加了别的项目卡（8000 段语料在它前面），
    # 只写 <div class="metric"><b>(\d+)</b> 会抓到别人家的数。
    ("站点项目卡 metric", "index",
     r'<div class="metric"><b>(\d+)</b><span>项自动化测试</span>'),
]


# 站点上不该再出现的过期数字。判据不是"某个数对不对"，而是"某个数还在不在"——
# 234/274/306/332/333 都是历史上真实写过的值，每次改完，总有一页忘掉。
# 只列 7 个页面：任何人打开域名都可能看到的那几页。
SITE_FILES = [
    "index.html",
    "portfolio-en.html",
    "portfolio-links.html",
    "resume-zh.html",
    "resume-en.html",
    "services.html",
    "services-en.html",
]

_STALE = (
    r"(?<![\d.])(274|232|233|237|306|332|333)\s*(?:项测试|项回归|项|tests?|regression)"
    r"|(?<![\d.])2\.5[0-2]\.\d"
    r"|(?<![\d.])2\.53\.0"
)
STALE_RE = re.compile(_STALE)

_B64 = re.compile(r"data:[^;]+;base64,[A-Za-z0-9+/=\s]+")


def strip_b64(text: str) -> str:
    """站点把图片内联成 base64，那串里全是数字，不摘掉会假阳性。"""
    return _B64.sub("[IMG]", text)


def stale_hits(text: str) -> list[tuple[int, str]]:
    """返回 (行号, 命中的字符串)。空列表代表这一页干净。"""
    clean = strip_b64(text)
    out = []
    for m in STALE_RE.finditer(clean):
        out.append((clean[: m.start()].count("\n") + 1, m.group(0)))
    return out


# 站点上没人链接、但还活着的页面：这类文件最危险——搜索能搜到、翻历史能找到，
# 里面是三个月前的数字，改版时谁也不会想起来改它。
ENTRY = ["index.html", "services.html", "services-en.html"]

# 故意不链在页面上的，必须在这里写明理由。没写理由又走不到的，就是要删的。
ALLOWED_UNLINKED = {
    "resume-zh.html": "简历的 HTML 源，build-resume.sh 打印成 resume.pdf",
    "resume-en.html": "同上，英文版",
    "portfolio-links.html": "对外发送用的一页链接表，靠链接发出去，不在站内导航",
}


def site_pages(names: list[str]) -> list[str]:
    """根目录下所有 .html/.pdf，排除构建脚本与资源目录。"""
    out = []
    for n in names:
        low = n.lower()
        if "/" in n:
            continue
        if low.endswith((".html", ".pdf")):
            out.append(n)
    return sorted(out)


def _links(html: str) -> set[str]:
    clean = strip_b64(html)
    found = set()
    for m in re.finditer(r"""(?:href|src)\s*=\s*["']([^"'#?]+)""", clean):
        u = m.group(1)
        if u.startswith(("http://", "https://", "mailto:", "data:", "//")):
            continue
        u = u.lstrip("./")
        if u:
            found.add(u)
    return found


def orphans(pages: dict[str, str], files: list[str]) -> list[str]:
    """从入口页出发能不能走到。走不到的就算是死文件。"""
    seen, stack = set(ENTRY), list(ENTRY)
    while stack:
        cur = stack.pop()
        html = pages.get(cur, "")
        for t in _links(html):
            if t in pages and t not in seen:
                seen.add(t)
                stack.append(t)
    return [f for f in files if f.endswith(".html") and f not in seen and f not in ALLOWED_UNLINKED]


def zip_hits(html: str) -> list[tuple[str, str]]:
    """页面里内嵌的 zip 也要扫。

    strip_b64 把 base64 整段摘掉了，所以「下载包里那份 README 还写着 333」
    对过期数字守卫是完全隐形的——而这个包正是客户点「Download」拿到的东西。
    """
    out: list[tuple[str, str]] = []
    for m in re.finditer(r"data:application/zip;base64,([A-Za-z0-9+/=\s]+)", html):
        raw = base64.b64decode(re.sub(r"\s", "", m.group(1)))
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            out.append(("<内嵌 zip 解析失败>", "文件损坏"))
            continue
        for n in z.namelist():
            if not n.endswith((".md", ".txt", ".html")):
                continue
            for _line, tok in stale_hits(z.read(n).decode("utf-8", "ignore")):
                out.append((n, tok))
    return out


# ---------------------------------------------------------------------------
# 上游漂移：站点上引用的是别人仓库的数字，那些数字会自己往前跑。
# 2026-12-15 一天之内 lcg 从 307/18-73/0.19.4 变成 316/19-73/0.19.11，站点
# 一个字都没跟着动——因为没有任何东西去读上游。这一段就是去读。
# ---------------------------------------------------------------------------

LCG = "1ouxilisi/livestream-compliance-guard"

# (页面, 正则, 期望字段, 显示名)
CLAIMS = [
    ("index.html", r"(\d+) 项 pytest（v([\d.]+)）", ("tests", "version"), "首页证据格"),
    ("resume-zh.html", r"v([\d.]+) · (\d+) 项测试", ("version", "tests"), "中文简历抬头"),
    ("resume-en.html", r"v([\d.]+) · (\d+) tests", ("version", "tests"), "英文简历抬头"),
    ("portfolio-en.html", r"(\d+) pytest \(v([\d.]+)\)", ("tests", "version"), "英文页仓库列表"),
    ("portfolio-links.html", r"(\d+) tests · 95 gold", ("tests",), "链接页"),
    ("services.html", r"评测集 \+ (\d+) 项回归", ("tests",), "中文报价页"),
    ("services-en.html", r"eval \+ (\d+) regression", ("tests",), "英文报价页"),
    ("resume-zh.html", r"(\d+) 条核心规则", ("core_rules",), "中文简历规则数"),
    ("resume-en.html", r"(\d+) core rules", ("core_rules",), "英文简历规则数"),
    ("resume-zh.html", r"共 (\d+) 条生效", ("global_rules",), "中文简历全局规则"),
    ("resume-en.html", r"\((\d+) active with", ("global_rules",), "英文简历全局规则"),
]


def _raw(path: str, token: str, repo: str = LCG) -> str:
    return _get(f"https://api.github.com/repos/{repo}/contents/{path}", token, raw=True)


def upstream_facts(token: str) -> dict:
    """从 lcg 自己的仓库里读：版本、测试数、核心/全局规则与替换数。"""
    py = _raw("pyproject.toml", token)
    rd = _raw("README.md", token)
    rules = json.loads(_raw("rules/rules.v1.json", token))

    f = {"version": re.search(r'^version\s*=\s*"([^"]+)"', py, re.M).group(1)}
    m = re.search(r"pytest`?\s*\*\*(\d+)\*\*\s*项全绿", rd)
    f["tests"] = m.group(1)
    f["core_rules"] = str(len(rules["rules"]))
    f["core_repl"] = str(len(rules["replacements"]))
    g_r, g_p = len(rules["rules"]), len(rules["replacements"])
    for d in json.loads(_get(f"https://api.github.com/repos/{LCG}/contents/rules/plugins", token)):
        if d["name"].startswith("_"):
            continue
        j = json.loads(_raw(f"rules/plugins/{d['name']}", token))
        g_r += len(j.get("rules", []))
        g_p += len(j.get("replacements", []))
    f["global_rules"], f["global_repl"] = str(g_r), str(g_p)
    return f


def upstream_pass(a) -> int:
    facts = upstream_facts(a.token)
    print("上游实值（" + LCG.split("/")[1] + "）：" + " ".join(f"{k}={v}" for k, v in facts.items()))
    pages: dict[str, str] = {}
    bad = 0
    for page, pat, keys, label in CLAIMS:
        if page not in pages:
            try:
                pages[page] = _get(f"https://api.github.com/repos/{SITE}/contents/{page}", a.token, raw=True)
            except Exception as e:
                print(f"  ??  {page}: 取不到（{type(e).__name__}）")
                bad += 1
                continue
        m = re.search(pat, strip_b64(pages[page]))
        if not m:
            print(f"  ??  {page} · {label}: 正则没命中，页面可能改版了")
            bad += 1
            continue
        got = {k: m.group(i + 1) for i, k in enumerate(keys)}
        wrong = {k: (v, facts[k]) for k, v in got.items() if v != facts[k]}
        if wrong:
            for k, (v, w) in wrong.items():
                print(f"  !!  {page} · {label}: {k} 写 {v}，上游 {w}")
            bad += 1
        else:
            print(f"  ok  {page} · {label}: " + " ".join(f"{k}={v}" for k, v in got.items()))
    return bad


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
    if kind.startswith("site:"):
        path = kind.split(":", 1)[1]
        return _get(f"{api}/repos/{SITE}/contents/{path}", token, raw=True)
    raise ValueError(kind)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--site-dir", default="", help="本地站点仓库副本；给了就先扫本地，再扫远端")
    ap.add_argument("--orphans", action="store_true", help="只查死文件：没人链接但还活着的页面")
    ap.add_argument("--upstream", action="store_true", help="只查上游漂移：站点引用的仓库数字有没有变")
    a = ap.parse_args()

    actual = local_count()
    print(f"仓库实际：{actual} 项测试\n")
    if a.offline and not a.orphans:
        print("（--offline：跳过远端核对）")
        return 0
    if a.orphans:
        return _orphan_pass(a, token_note=not a.site_dir)
    if a.upstream:
        n = upstream_pass(a)
        print("\n上游一致。" if not n else f"\n{n} 处与上游不一致。")
        return 0 if not n else 1
    if not a.token and not a.site_dir:
        print("没有 token。设 GITHUB_TOKEN 或用 --token / --site-dir。", file=sys.stderr)
        return 2

    cache: dict[str, str] = {}
    bad = 0
    if not a.token:
        print("（没有 token：跳过 About 与站点四处比对，只扫本地页面）\n")
    for name, kind, pat in CHECKS if a.token else []:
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

    # 第二道：过期数字守卫。不判断"这个数对不对"，只判断"旧数还在不在页面上"。
    print("\n过期数字扫描")
    for path in SITE_FILES:
        text, where = None, "远端"
        if a.site_dir:
            fp = os.path.join(a.site_dir, path)
            if os.path.exists(fp):
                text, where = open(fp, encoding="utf-8", errors="ignore").read(), "本地"
        if text is None:
            try:
                text = _get(f"https://api.github.com/repos/{SITE}/contents/{path}", a.token, raw=True)
            except Exception as e:
                print(f"  ??  {path}: 取不到（{type(e).__name__}）")
                bad += 1
                continue
        hits = stale_hits(text)
        _report_stale(path, hits, where)
        bad += 1 if hits else 0

        # 页面里可能内嵌一个 zip（下载包），里面那份文档同样会被客户看到。
        z_hits = zip_hits(text)
        if z_hits:
            for name, tok in z_hits:
                print(f"  !!  {path} 内嵌包 {name}：{tok}")
            bad += 1

    print("\n上游漂移（lcg）")
    bad += upstream_pass(a)

    print()
    if bad:
        print(f"{bad} 处不一致或取不到。改完记得三个地方一起动：仓库文件、About、站点。")
        return 1
    print("全部一致。")
    return 0


def _orphan_pass(a, token_note: bool) -> int:
    """列出根目录里没人链接的页面。"""
    pages: dict[str, str] = {}
    if a.site_dir:
        for f in sorted(os.listdir(a.site_dir)):
            if f.endswith(".html"):
                pages[f] = open(os.path.join(a.site_dir, f), encoding="utf-8", errors="ignore").read()
        files = [f for f in os.listdir(a.site_dir)]
    else:
        api = f"https://api.github.com/repos/{SITE}/contents"
        listing = json.loads(_get(api, a.token))
        files = [d["name"] for d in listing]
        for f in site_pages(files):
            if f.endswith(".html"):
                pages[f] = _get(f"{api}/{f}", a.token, raw=True)
    dead = orphans(pages, files)
    if not dead:
        print("没有死文件：入口页能走到每一个 html。")
        return 0
    for f in dead:
        print(f"  !!  {f}：没有任何页面链接到它，但 URL 还能打开（里面是旧数字）")
    print(f"\n{len(dead)} 个死文件。要么删掉，要么从入口页链上并改数——别让它挂着。")
    return 1


def _report_stale(path: str, hits: list[tuple[int, str]], where: str) -> None:
    if not hits:
        print(f"  ok  {path}（{where}）")
        return
    for line, tok in hits:
        print(f"  !!  {path}（{where}）第 {line} 行：{tok}")


if __name__ == "__main__":
    sys.exit(main())
