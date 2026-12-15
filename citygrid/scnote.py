# -*- coding: utf-8 -*-
"""英文短路校核说明（$350 档的交付正文）。

为什么单独一个模块：这一档卖的是"给你一张表，我算完告诉你能不能过"，
客户要读的只有一页。结果工作簿本身是英文的（Result / Impedance / Meta），
但它只有数、没有判断；判断放在这里，且每一句都能追到输入或标准条文。
"""
from __future__ import annotations


# 中压开关柜常见的短时耐受电流档（kA）。只用来做"读数对照"，不替代选型。
RATINGS_KA = (20.0, 25.0, 31.5, 40.0)

HEAD = """# Short-circuit check — {project}

**Client** {client}

IEC 60909-0:2016, equivalent voltage source at the fault location. One busbar,
any number of parallel infeeds, one series cable path. Every number below is a
sum of a line in the `Impedance` sheet of the attached workbook, so it can be
re-added by hand.
"""

INPUTS = """
## Inputs as received

| Item | Value |
|---|---|
| Nominal voltage at the fault | {un_kv:g} kV |
| Voltage factor c (IEC 60909-0 §4.2) | {c_max:g} |
| Grid infeeds | {n_src} |
| Transformers | {n_tx} |
| Cable paths | {n_cbl} |
| Transformer correction K_T (§6.3.3) | {kt} |
"""

RESULT = """
## Result

| Quantity | Value | Where it comes from |
|---|---|---|
| Total impedance Zk | {zk:.5f} ohm | sum of elements |
| Rk / Xk | {rk:.5f} / {xk:.5f} ohm | sum of R and X |
| R/X | {rx:.3f} | Rk / Xk |
| Initial symmetrical current Ik'' | **{ik:.2f} kA** | c·Un / (√3·Zk) |
| Peak current ip | {ip:.1f} kA | κ·√2·Ik'' |
| Factor κ | {kappa:.3f} | §4.5, from R/X |
"""

VERDICT = """
## Read against switchgear ratings

| Short-time withstand rating | Ik'' = {ik:.2f} kA |
|---|---|
{rows}

{verdict}
"""

ELEMENTS = """
## Element-wise impedance

| Element | Kind | R (ohm) | X (ohm) | Modulus (ohm) |
|---|---|---|---|---|
{rows}
"""

LIMITS = """
## What this does not cover

- Meshed networks: this is a single radial path to one busbar. A looped network
  needs a full Zbus solution, and the number here would be conservative but not
  exact.
- Motor and generator contribution. If more than roughly 5% of the fault current
  comes from rotating machines on the same busbar, the result underestimates.
- The minimum current case (c = 0.95 / 1.00) used for protection grading. This
  is the maximum case only.
- Thermal equivalent current I_th and the resulting cable damage curve.
- Earthing, touch voltage and arc flash. None of these follow from Ik'' alone.

## Reproduce

The attached workbook is the calculation; re-running it needs one file:

    python3 -m citygrid sc -i {sheet} -o result.xlsx

Tool version {version}.
"""


def _f(x, nd=2):
    return ("%%.%df" % nd) % x


def _verdict(ik):
    """给出可执行的一句话：按常见档位看，够不够。"""
    fit = [r for r in RATINGS_KA if r >= ik]
    if not fit:
        return ("Ik'' exceeds every rating listed, including 40 kA. This is not a "
                "catalog selection problem at this voltage level: the impedance "
                "between the source and the fault is too low for a standard MV "
                "switchgear assembly.")
    r = fit[0]
    nxt = [x for x in RATINGS_KA if x < ik]
    tail = (" All listed ratings hold, so the choice is set by criteria other "
            "than withstand current."
            if not nxt else
            " The next lower rating (%g kA) is exceeded." % nxt[-1])
    return ("First rating that holds: **%g kA** (margin %.1f%%)." % (r, (r / ik - 1) * 100)
            + tail)


DELIVERY = """Hi — done, and attached.

```
result.xlsx          Result / Impedance / Meta — the calculation
short-circuit.pdf    one page: the reading, and what it does not cover
README.txt           how to re-run it
```

**The reading**: Ik'' comes out at **{ik:.2f} kA** at the {un:g} kV busbar. {verdict}

Every figure in `Result` is a sum of a line in `Impedance`, so it can be re-added
by hand; the formulas are cited per row. If a reviewer asks where a number came
from, that sheet is the answer.

**What this does not cover**: meshed networks, motor contribution, the minimum
current case used for protection grading, earthing and arc flash. If any of those
is in scope for you, say so — that is a different piece of work, not a bigger
version of this one.

If the sheet is accurate and this is what you needed, a short review helps me
more than anything else at this stage. If you have a second substation to check,
a repeat case is $250 — same sheet, same turnaround.
"""


def delivery_message(res):
    """交付消息里那三处数字必须来自这一单，不能从样例上抄。"""
    return DELIVERY.format(ik=res["ik_ka"], un=res["un_kv"],
                           verdict=_verdict(res["ik_ka"]).replace("**", ""))


def note(res, net, project="case", client="", version="", sheet="input.xlsx"):
    """res 来自 iec60909.solve，net 来自 read_excel / load_network。"""
    z = res["z_ohm"]
    src = net.get("sources", [])
    tx = net.get("transformers", [])
    cbl = net.get("cables", [])
    kt = ("applied" if res.get("apply_kt") else "not applied")
    if res.get("k_t"):
        kt += " (K_T = %.4f)" % res["k_t"]

    out = [HEAD.format(project=project, client=client or "—")]
    out.append(INPUTS.format(un_kv=res["un_kv"], c_max=res["c_max"],
                             n_src=len(src) or 1, n_tx=len(tx), n_cbl=len(cbl),
                             kt=kt))
    out.append(RESULT.format(zk=abs(z), rk=z.real, xk=z.imag,
                             rx=(z.real / z.imag if z.imag else float("inf")),
                             ik=res["ik_ka"], ip=res["ip_ka"],
                             kappa=res["kappa"]))
    rows = "\n".join("| %g kA | %s |" % (r, "holds" if res["ik_ka"] <= r else "exceeded")
                     for r in RATINGS_KA)
    out.append(VERDICT.format(ik=res["ik_ka"], rows=rows, verdict=_verdict(res["ik_ka"])))
    rows = "\n".join("| %s | %s | %s | %s | %s |"
                     % (it["name"], it["kind"], _f(it["r"], 6), _f(it["x"], 6),
                        _f(abs(complex(it["r"], it["x"])), 6))
                     for it in res["items"])
    out.append(ELEMENTS.format(rows=rows))
    out.append(LIMITS.format(sheet=sheet, version=version))
    text = "\n".join(x.strip("\n") + "\n" for x in out)
    return text