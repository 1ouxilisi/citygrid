# -*- coding: utf-8 -*-
"""限流电抗器选型（1.0.0）

用于主变低压侧短路电流超限、又不宜继续提高主变阻抗的场合：
在 10kV 侧串入电抗器，把母线短路电流压到规范限值以内。

选型三步：
  1. 由目标短路电流反算需要的标幺电抗增量
  2. 折算成欧姆值，按回路额定电流算出电抗率
  3. 取标准档（4/5/6/8/10/12%），回代校验
"""
import math

STD_RATES = [4, 5, 6, 8, 10, 12, 14]
X_TO_R_RATIO = 40.0      # 电抗器品质因数 Q = X/R，干式空心电抗器取 40


def sizing(ik_now, ik_target, i_rated_a, u_kv=10.5, s_base=100.0, n_parallel=1):
    """ik_now / ik_target: kA；i_rated_a: 回路额定电流 A；u_kv: 额定电压 kV
    n_parallel: 并列投入的主变支路数。母线并列时 n 条支路各串一台电抗器，
                电抗器阻抗按 1/n 折算进系统（n=1 即单支路，原口径）。
    """
    i_b = s_base / (math.sqrt(3) * u_kv)          # 基准电流 kA
    x_now = i_b / ik_now
    x_tgt = i_b / ik_target
    x_need = x_tgt - x_now

    if x_need <= 0:
        return {"need": False, "reason": "短路电流已低于限值，无需电抗器",
                "x_need_pu": 0.0}

    x_need_branch = x_need * n_parallel        # 每条支路要承担的增量
    x_ohm = x_need_branch * u_kv ** 2 / s_base
    rate_calc = math.sqrt(3) * i_rated_a * x_ohm / (u_kv * 1000) * 100

    pick = next((s for s in STD_RATES if s >= rate_calc * 0.95), STD_RATES[-1])
    x_pick_ohm = pick / 100 * u_kv * 1000 / (math.sqrt(3) * i_rated_a)
    x_pick_pu = x_pick_ohm * s_base / (u_kv ** 2)
    ik_after = i_b / (x_now + x_pick_pu / n_parallel)

    dv = math.sqrt(3) * i_rated_a * x_pick_ohm / 1000 / u_kv * 100
    r_ohm = x_pick_ohm / X_TO_R_RATIO
    loss_kw = 3 * (i_rated_a / 1000) ** 2 * r_ohm * 1000
    mvar = math.sqrt(3) * i_rated_a * x_pick_ohm / 1000 * (i_rated_a / 1000)

    return {
        "need": True,
        "i_b": i_b, "x_now": x_now, "x_target": x_tgt,
        "x_need_pu": x_need, "x_need_ohm": x_ohm, "n_parallel": n_parallel,
        "rate_calc": rate_calc, "rate_pick": pick,
        "x_pick_ohm": x_pick_ohm, "x_pick_pu": x_pick_pu,
        "ik_after": ik_after, "ik_target": ik_target,
        "reduction": ik_now - ik_after,
        "dv_pct": dv, "loss_kw": loss_kw, "mvar": mvar,
        "i_rated": i_rated_a,
        "ok": ik_after <= ik_target,
    }


def auto(city):
    """对当前城市算例自动判断 10kV 侧是否需要电抗器并选型"""
    if city.ik10s <= city.k10_allow:
        return {"need": False,
                "reason": f'10kV 分列短路 {city.ik10s:.1f}kA 已 ≤ {city.k10_allow:.0f}kA，无需限流'}

    # 主变 10kV 绕组容量按总容量的 1/3 估（三绕组 100/100/33 型）
    s_lv = city.t220["mva"] / 3.0
    i_rated = s_lv * 1000 / (math.sqrt(3) * 10.5)
    r = sizing(city.ik10s, city.k10_allow, i_rated)
    r.update({"s_lv_mva": s_lv, "i_rated": i_rated,
              "ik_now": city.ik10s, "allow": city.k10_allow})
    return r


def parallel_check(city, ik_target=20.0):
    """并列工况验算：n 台主变并列，各支路串一台电抗器，阻抗按 1/n 折算。

    母线并列是倒闸操作的短时状态，但短路电流按全并为最大。本函数回答一个问题：
    标准档电抗器（最高 14%）到底能不能把并列短路压到 20kA 以内。
    """
    n = max(1, city.n_per_station)
    s_lv = city.t220["mva"] / 3.0
    i_rated = s_lv * 1000 / (math.sqrt(3) * 10.5)
    r = sizing(city.ik10p, ik_target, i_rated, n_parallel=n)
    r.update({"n_parallel": n, "ik_now": city.ik10p, "ik_target": ik_target,
              "s_lv_mva": s_lv, "i_rated": i_rated})
    return r
