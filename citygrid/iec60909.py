# -*- coding: utf-8 -*-
"""IEC 60909-0 short-circuit current, equivalent voltage source method.

Scope: initial symmetrical short-circuit current Ik'' and peak current ip at one
busbar, fed by any number of parallel sources (grid infeed + transformers) and
one series cable path to the fault. That is the 80% case in industrial work and
it is small enough to check by hand, which is the point: every number this
module returns can be verified with a calculator.

What is deliberately not implemented (say so rather than fake it):
  • meshed networks  (needs full Zbus, out of scope here)
  • asynchronous motors and generators as fault sources
  • minimum current case (c = 0.95 / 1.0) for protection grading
  • thermal equivalent current Ith

References: IEC 60909-0:2016 §4.2 (equivalent voltage source, voltage factor c),
§4.3 (transformer impedance), §4.4 (network feeders), §4.5 (peak current, factor κ).
"""
from __future__ import annotations

import json
import math

__all__ = ["system_z", "transformer_z", "cable_z", "Fault", "solve",
           "load_network", "read_excel", "write_excel", "write_template"]


def system_z(ssc_mva: float, un_kv: float, rx: float = 0.1, c: float = 1.10) -> complex:
    """Network feeder impedance, referred to `un_kv`.

    Z_Q = c · Un² / Ssc''_Q   (IEC 60909-0 §4.4, eq. 12)
    """
    if ssc_mva <= 0:
        raise ValueError("ssc_mva must be > 0")
    z = c * un_kv ** 2 / ssc_mva
    x = z / math.sqrt(1.0 + rx ** 2)
    return complex(rx * x, x)


def transformer_z(ukr_pct: float, sr_mva: float, un_lv_kv: float,
                  pkr_kw: float = 0.0) -> complex:
    """Two-winding transformer impedance, referred to the LV side.

    Z_T = ukr/100 · Un_lv² / Sr_T
    R_T = Pkr · Un_lv² / Sr_T²      (Pkr in kW, Sr in MVA)
    """
    if sr_mva <= 0:
        raise ValueError("sr_mva must be > 0")
    z = ukr_pct / 100.0 * un_lv_kv ** 2 / sr_mva
    r = (pkr_kw / 1000.0) * un_lv_kv ** 2 / sr_mva ** 2
    if r > z:
        raise ValueError("Pkr too large for the given ukr")
    return complex(r, math.sqrt(z * z - r * r))


def k_t(ukr_pct: float, sr_mva: float, un_lv_kv: float, pkr_kw: float = 0.0,
        c_max: float = 1.10) -> float:
    """Transformer impedance correction factor, IEC 60909-0:2016 §6.3.3.

        K_T = 0.95 · c_max / (1 + 0.6 · x_T)      x_T on the transformer's own base

    Applied to the transformer impedance when the fault is fed through the
    transformer. Skipping it overstates Z_T, i.e. understates Ik'' — about 1.7 %
    here — so it is on by default and can be switched off per network for
    comparison with the plain ukr figure.
    """
    if sr_mva <= 0:
        raise ValueError("sr_mva must be > 0")
    z = transformer_z(ukr_pct, sr_mva, un_lv_kv, pkr_kw)
    x_t = z.imag / (un_lv_kv ** 2 / sr_mva)
    return 0.95 * c_max / (1.0 + 0.6 * x_t)


def cable_z(r_ohm_km: float, x_ohm_km: float, length_km: float,
            parallel: int = 1) -> complex:
    if parallel < 1:
        raise ValueError("parallel must be >= 1")
    return complex(r_ohm_km, x_ohm_km) * length_km / parallel


class Fault:
    """One busbar, one voltage level."""

    def __init__(self, un_kv: float, c_max: float = 1.10):
        self.un_kv = un_kv
        self.c = c_max

    # ---- results from a total impedance -------------------------------------
    def ik(self, z: complex) -> float:
        """Ik'' = c·Un / (√3·|Zk|), in kA for Un in kV and Z in ohm."""
        return self.c * self.un_kv / (math.sqrt(3.0) * abs(z))

    def kappa(self, z: complex) -> float:
        """κ = 1.02 + 0.98·e^(−3R/X)   (IEC 60909-0 §4.5, eq. 51)."""
        if z.imag == 0:
            return 1.02
        return 1.02 + 0.98 * math.exp(-3.0 * z.real / z.imag)

    def ip(self, z: complex) -> float:
        """ip = κ·√2·Ik''."""
        return self.kappa(z) * math.sqrt(2.0) * self.ik(z)


def _refer(z: complex, un_from: float, un_to: float) -> complex:
    """Refer an impedance from one voltage level to another by the turns ratio."""
    return z * (un_to / un_from) ** 2


def solve(net: dict) -> dict:
    """Run one fault calculation from a network description (see examples/)."""
    f = net["fault"]
    fault = Fault(un_kv=f["un_kv"], c_max=f.get("c_max", 1.10))
    un_f = fault.un_kv

    items = []

    # sources: grid infeeds, referred to the fault voltage level
    for s in net.get("sources", []):
        z = system_z(s["ssc_mva"], s.get("un_kv", un_f), s.get("rx", 0.1), fault.c)
        if abs(s.get("un_kv", un_f) - un_f) > 1e-9:
            z = _refer(z, s["un_kv"], un_f)
        items.append(("source", s.get("name", "grid"), z))

    # transformers: parallel infeeds, impedance already on the LV (fault) side
    apply_kt = bool(net.get("apply_kt", True))
    trafos = []
    kt_used = []
    for t in net.get("transformers", []):
        z = transformer_z(t["ukr_pct"], t["sr_mva"], t.get("un_lv_kv", un_f),
                          t.get("pkr_kw", 0.0))
        if apply_kt:
            kt = k_t(t["ukr_pct"], t["sr_mva"], t.get("un_lv_kv", un_f),
                     t.get("pkr_kw", 0.0), fault.c)
            z = z * kt
            kt_used.append(kt)
        trafos.append(("transformer", t.get("name", "T"), z))
    if trafos:
        if len(trafos) == 1:
            z_par = trafos[0][2]
        else:
            y = sum(1.0 / z for _, _, z in trafos)
            z_par = 1.0 / y
        items.append(("transformers", "%d in parallel" % len(trafos), z_par))
        items.extend(trafos)

    # one series cable path to the fault point
    z_series = complex(0.0, 0.0)
    for cbl in net.get("cables", []):
        z = cable_z(cbl["r_ohm_km"], cbl["x_ohm_km"], cbl["length_km"],
                    cbl.get("parallel", 1))
        items.append(("cable", cbl.get("name", "cable"), z))
        z_series += z

    z_total = sum(z for kind, _, z in items if kind in ("source", "transformers")) + z_series

    return {
        "name": net.get("name", ""),
        "un_kv": un_f,
        "c_max": fault.c,
        "z_ohm": z_total,
        "r_over_x": (z_total.real / z_total.imag) if z_total.imag else float("inf"),
        "ik_ka": fault.ik(z_total),
        "kappa": fault.kappa(z_total),
        "ip_ka": fault.ip(z_total),
        "apply_kt": apply_kt,
        "k_t": kt_used[0] if kt_used else None,
        "items": [{"kind": k, "name": n, "r": z.real, "x": z.imag,
                   "z": abs(z)} for k, n, z in items],
    }


def load_network(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- Excel
# Engineers do not fill in JSON. The sheet below is the whole input format; it is
# deliberately four flat tables so a client can paste their own data in.

_SHEETS = {
    "Fault": ["Parameter", "Value"],
    "Sources": ["Name", "Ssc_MVA", "Un_kV", "R_over_X"],
    "Transformers": ["Name", "Sr_MVA", "ukr_pct", "Pkr_kW", "Un_lv_kV"],
    "Cables": ["Name", "r_ohm_km", "x_ohm_km", "length_km", "parallel"],
}


def write_template(path: str, net: dict | None = None) -> str:
    """Write an empty (or pre-filled) input workbook the client can edit."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    net = net or {"fault": {"un_kv": 10.0, "c_max": 1.10},
                  "sources": [], "transformers": [], "cables": []}
    wb = Workbook()
    wb.remove(wb.active)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F3864")

    for name, cols in _SHEETS.items():
        ws = wb.create_sheet(name)
        ws.append(cols)
        for c in ws[1]:
            c.font = head_font
            c.fill = head_fill
        ws.freeze_panes = "A2"
        for i, col in enumerate(cols, start=1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(12, len(col) + 3)
        if name == "Fault":
            ws.append(["un_kv", net["fault"].get("un_kv", 10.0)])
            ws.append(["c_max", net["fault"].get("c_max", 1.10)])
            ws.append(["apply_kt", 1 if net.get("apply_kt", True) else 0])
        elif name == "Sources":
            for s in net.get("sources", []):
                ws.append([s.get("name", ""), s["ssc_mva"], s.get("un_kv", net["fault"]["un_kv"]),
                           s.get("rx", 0.1)])
        elif name == "Transformers":
            for t in net.get("transformers", []):
                ws.append([t.get("name", ""), t["sr_mva"], t["ukr_pct"], t.get("pkr_kw", 0.0),
                           t.get("un_lv_kv", net["fault"]["un_kv"])])
        elif name == "Cables":
            for c in net.get("cables", []):
                ws.append([c.get("name", ""), c["r_ohm_km"], c["x_ohm_km"], c["length_km"],
                           c.get("parallel", 1)])

    wb.save(path)
    return path


def _rows(ws):
    """Yield non-empty data rows, skipping header and fully blank lines."""
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row is None or all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
            continue
        yield row


def read_excel(path: str) -> dict:
    """Read the four-sheet input workbook into the network dict solve() expects."""
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    missing = [s for s in _SHEETS if s not in wb.sheetnames]
    if missing:
        raise ValueError("workbook is missing sheet(s): %s" % ", ".join(missing))

    fault = {"un_kv": 10.0, "c_max": 1.10}
    apply_kt = True
    for key, val in _rows(wb["Fault"]):
        if val is None:
            continue
        k = str(key).strip().lower()
        if k in ("un_kv", "un"):
            fault["un_kv"] = float(val)
        elif k in ("c_max", "cmax", "c"):
            fault["c_max"] = float(val)
        elif k in ("apply_kt", "kt"):
            apply_kt = bool(int(val))

    net = {"name": "from %s" % path, "fault": fault, "apply_kt": apply_kt,
           "sources": [], "transformers": [], "cables": []}

    for i, row in enumerate(_rows(wb["Sources"])):
        if row[1] is None:
            continue
        net["sources"].append({
            "name": str(row[0] or "grid %d" % (i + 1)),
            "ssc_mva": float(row[1]),
            "un_kv": float(row[2]) if row[2] is not None else fault["un_kv"],
            "rx": float(row[3]) if row[3] is not None else 0.1,
        })

    for i, row in enumerate(_rows(wb["Transformers"])):
        if row[1] is None:
            continue
        net["transformers"].append({
            "name": str(row[0] or "T%d" % (i + 1)),
            "sr_mva": float(row[1]),
            "ukr_pct": float(row[2]),
            "pkr_kw": float(row[3]) if row[3] is not None else 0.0,
            "un_lv_kv": float(row[4]) if row[4] is not None else fault["un_kv"],
        })

    for i, row in enumerate(_rows(wb["Cables"])):
        if row[1] is None:
            continue
        net["cables"].append({
            "name": str(row[0] or "cable %d" % (i + 1)),
            "r_ohm_km": float(row[1]),
            "x_ohm_km": float(row[2]) if row[2] is not None else 0.0,
            "length_km": float(row[3]) if row[3] is not None else 1.0,
            "parallel": int(row[4]) if row[4] is not None else 1,
        })

    if not net["sources"] and not net["transformers"]:
        raise ValueError("no source and no transformer: nothing can feed the fault")
    return net


def write_excel(result: dict, path: str) -> str:
    """Write the result workbook: one summary sheet plus the impedance build-up."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="1F3864")
    bold = Font(bold=True)

    ws = wb.active
    ws.title = "Result"
    ws.append(["IEC 60909-0 short-circuit calculation"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["Quantity", "Formula", "Value", "Unit"])
    for c in ws[3]:
        c.font = head_font
        c.fill = head_fill
    rows = [
        ["Nominal voltage Un", "input", result["un_kv"], "kV"],
        ["Voltage factor c", "IEC 60909-0 §4.2", result["c_max"], "-"],
        ["Total impedance Zk", "sum of elements", round(abs(result["z_ohm"]), 5), "ohm"],
        ["  Rk", "sum of R", round(result["z_ohm"].real, 5), "ohm"],
        ["  Xk", "sum of X", round(result["z_ohm"].imag, 5), "ohm"],
        ["R/X at the fault", "Rk / Xk", round(result["r_over_x"], 4), "-"],
        ["Initial symmetrical current Ik''", "c·Un/(√3·|Zk|)", round(result["ik_ka"], 3), "kA"],
        ["Peak factor κ", "1.02 + 0.98·e^(−3R/X)", round(result["kappa"], 4), "-"],
        ["Peak current ip", "κ·√2·Ik''", round(result["ip_ka"], 2), "kA"],
    ]
    for r in rows:
        ws.append(r)
    for cell in ws["A"]:
        if cell.row > 3:
            cell.font = bold
    for col, w in zip("ABCD", (34, 26, 14, 8)):
        ws.column_dimensions[col].width = w

    ws2 = wb.create_sheet("Impedance")
    ws2.append(["Element", "Kind", "R (ohm)", "X (ohm)", "|Z| (ohm)"])
    for c in ws2[1]:
        c.font = head_font
        c.fill = head_fill
    for it in result["items"]:
        ws2.append([it["name"], it["kind"], round(it["r"], 6), round(it["x"], 6), round(it["z"], 6)])
    ws2.append([])
    ws2.append(["Total at the fault", "", round(result["z_ohm"].real, 6),
                round(result["z_ohm"].imag, 6), round(abs(result["z_ohm"]), 6)])
    ws2.cell(row=ws2.max_row, column=1).font = bold
    for col, w in zip("ABCDE", (34, 16, 14, 14, 14)):
        ws2.column_dimensions[col].width = w

    ws3 = wb.create_sheet("Meta")
    ws3.append(["Field", "Value"])
    for c in ws3[1]:
        c.font = head_font
        c.fill = head_fill
    import platform
    from datetime import datetime
    from . import __version__
    kt = result.get("k_t")
    meta = [
        ["Tool", "citygrid %s" % __version__],
        ["Standard", "IEC 60909-0:2016, equivalent voltage source, maximum current"],
        ["Generated", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Python", platform.python_version()],
        ["Transformer correction K_T (6.3.3)", "yes" if kt else "no"],
        ["K_T value", round(kt, 5) if kt else "-"],
        ["Result fingerprint", "|Zk| = %.5f ohm, Ik'' = %.2f kA, ip = %.1f kA"
         % (abs(result["z_ohm"]), result["ik_ka"], result["ip_ka"])],
        ["Reproduce with", "citygrid sc -i <input>.json (same version)"],
        ["Not covered", "meshed networks, motor/generator feed-in, minimum current, Ith"],
    ]
    for r in meta:
        ws3.append(r)
    for col, w in zip("AB", (34, 66)):
        ws3.column_dimensions[col].width = w

    wb.save(path)
    return path
