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

__all__ = ["system_z", "transformer_z", "cable_z", "Fault", "solve", "load_network"]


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
    trafos = []
    for t in net.get("transformers", []):
        z = transformer_z(t["ukr_pct"], t["sr_mva"], t.get("un_lv_kv", un_f),
                          t.get("pkr_kw", 0.0))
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
        "items": [{"kind": k, "name": n, "r": z.real, "x": z.imag,
                   "z": abs(z)} for k, n, z in items],
    }


def load_network(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
