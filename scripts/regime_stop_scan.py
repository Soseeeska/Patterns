"""Сделка в старую сторону от точки инвалидации по минуткам при разном стопе (стоп = цель, 1:1), день к D —
«тренд по правилу» (scripts/regime_cd.py) или нет. Инвалидации: гэп, принятие за Low вчера, возврат в VA (2 close),
флип VWAP мид; события с D. База — бары дней того же класса с тем же периодом и расстоянием до экстремума.

Запуск:  python -m scripts.regime_stop_scan <файл минуток>   (~1 мин)
"""
from __future__ import annotations

import sys

import pandas as pd

import scripts.invalidation_stats as S
from scripts.invalidation_1m import check_and_adjust, load_1m
from scripts.regime_cd import RULE_DRIVE, RULE_OVERLAP, TEST_FROM, panel

KEY = ["gap_fill", "accept_vs_sup", "va_return_2", "vwap_mid"]
STOPS = (2.5, 5.0, 7.5, 10.0, 15.0)


def main(path: str, instrument: str = "ES_X") -> None:
    m1, _ = check_and_adjust(load_1m(path), instrument)
    p = panel(instrument)
    D = p[p.k == 3].set_index("date")
    rule = (D.overlap <= RULE_OVERLAP) & (D.drive_rel > RULE_DRIVE)
    out = []
    for x in STOPS:
        S.STOP_PTS, S.TARGET_PTS = x, x
        ev, base, _ = S.build(instrument, m1)
        ev, base = ev[ev.k >= 3].copy(), base[base.k >= 3].copy()
        ev["r"], base["r"] = rule.reindex(ev.date).to_numpy(), rule.reindex(base.date).to_numpy()
        bt = base.groupby(["r", "k", "db"]).stop2r.mean()
        ev["b"] = bt.reindex(pd.MultiIndex.from_arrays([ev.r, ev.k, ev.db])).to_numpy()
        for r_ in (True, False):
            g = ev[(ev.r == r_) & ev.kind.isin(KEY)]
            a, b = g[g.date < TEST_FROM], g[g.date >= TEST_FROM]
            out.append({"стоп = цель, п.": x, "день к D": "тренд по правилу" if r_ else "нет", "n": len(g),
                        "стоп раньше %": round(100 * g.stop2r.mean(), 1), "база %": round(100 * g.b.mean(), 1),
                        "до 2023 / 2023+": f"{100 * a.stop2r.mean():.1f} / {100 * b.stop2r.mean():.1f}",
                        "не решилось до закрытия %": round(100 * g.stop2r.isna().mean(), 1)})
    print(pd.DataFrame(out).to_string(index=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
