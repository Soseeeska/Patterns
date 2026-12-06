"""Признаки «баланс или односторонний день» к концу периода k (C = 2, D = 3) — только по барам 0..k и вчерашнему дню.

Цель (по итогу дня, tpo/day_type.py): баланс — Normal / Non-trend / Neutral Center / Neutral Extreme (RE нет или
в обе стороны); односторонний — Normal Variation / Double Distribution / Trend (RE в одну сторону).
"""
from __future__ import annotations

import numpy as np

from .profile import build_profile, poc_index, value_area

BALANCE = ("Normal", "Non-trend", "Neutral Center", "Neutral Extreme")


def features(O, H, L, C, V, k: int, prev, avg_rng: float, avg_ib: float, avg_vol_k: float, tick: float,
             min_ext: float = 0.15) -> dict:
    """prev — вчерашний день (high, low, vah, val, close); avg_* — средние за 20 прошлых дней."""
    h, l, c, v = H[:k + 1], L[:k + 1], C[:k + 1], V[:k + 1]
    hi, lo = h.max(), l.min()
    rng = max(hi - lo, tick)
    ibh, ibl = H[:2].max(), L[:2].min()
    ib = max(ibh - ibl, tick)
    ext_up, ext_dn = max(hi - ibh, 0.0), max(ibl - lo, 0.0)
    re_up, re_dn = ext_up > min_ext * ib, ext_dn > min_ext * ib
    rot = sum(np.sign(h[j] - h[j - 1]) + np.sign(l[j] - l[j - 1]) for j in range(1, k + 1))
    nh = sum(h[j] > h[:j].max() for j in range(1, k + 1))
    nl = sum(l[j] < l[:j].min() for j in range(1, k + 1))
    ov = []
    for j in range(1, k + 1):
        r_j = max(h[j] - l[j], tick)
        ov.append(max(min(h[j], h[:j].max()) - max(l[j], l[:j].min()), 0.0) / r_j)
    lt, ht = np.rint(l / tick).astype(np.int64), np.rint(h / tick).astype(np.int64)
    pf = build_profile(lt, ht, 1)
    ip = poc_index(pf)
    poc_t, val_t, vah_t = value_area(pf, 0.70)
    a_rng = max(H[0] - L[0], tick)
    od = ((O - L[0]) <= 0.1 * a_rng and L[1] > O) or ((H[0] - O) <= 0.1 * a_rng and H[1] < O)
    if prev.val <= O <= prev.vah:
        loc = 0
    elif prev.low <= O <= prev.high:
        loc = 1
    else:
        loc = 2
    return {
        "ib_rel": ib / avg_ib,
        "rng_rel": rng / avg_rng,
        "range_vs_ib": rng / ib,
        "re_sides": int(re_up) + int(re_dn),
        "ext_rel": max(ext_up, ext_dn) / ib,
        "rot_abs": abs(rot),
        "one_dir": abs(nh - nl),
        "overlap": float(np.mean(ov)),
        "pos_extreme": abs((c[-1] - lo) / rng - 0.5) * 2,       # 0 — close в середине диапазона, 1 — у края
        "poc_center": 1 - abs(ip / max(len(pf.counts) - 1, 1) - 0.5) * 2,   # 1 — POC в центре диапазона
        "single_share": float((pf.counts == 1).mean()),
        "va_share": (vah_t - val_t + 1) * tick / rng,
        "max_tpo_rel": float(pf.counts.max()) / (k + 1),
        "open_in_va": int(loc == 0), "open_out_range": int(loc == 2),
        "a_in_va": int(prev.val <= C[0] <= prev.vah),
        "open_drive": int(od),
        "gap_rel": abs(O - prev.close) / avg_rng,
        "drive_rel": abs(c[-1] - O) / avg_rng,
        "in_prev_range": int(prev.low <= c[-1] <= prev.high),
        "vol_rel": v.sum() / avg_vol_k if avg_vol_k > 0 else np.nan,
    }


NAMES = {
    "ib_rel": "IB к среднему IB", "rng_rel": "диапазон к моменту / средний диапазон дня",
    "range_vs_ib": "диапазон к моменту / IB", "re_sides": "RE к моменту: 0 / 1 / 2 стороны",
    "ext_rel": "выход за IB (в IB)", "rot_abs": "|rotation factor|", "one_dir": "|новые High − новые Low|",
    "overlap": "перекрытие периода с прошлым диапазоном", "pos_extreme": "close у края диапазона (0–1)",
    "poc_center": "POC в центре диапазона (0–1)", "single_share": "доля single prints",
    "va_share": "VA к диапазону", "max_tpo_rel": "max TPO в строке / число периодов",
    "open_in_va": "open внутри VA вчера", "open_out_range": "open вне диапазона вчера",
    "a_in_va": "close A внутри VA вчера", "open_drive": "Open Drive", "gap_rel": "|гэп| / средний диапазон",
    "drive_rel": "|close − open| / средний диапазон", "in_prev_range": "close внутри диапазона вчера",
    "vol_rel": "объём к моменту / средний за те же периоды",
}
