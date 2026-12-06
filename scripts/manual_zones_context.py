"""Ручные зоны автора (экспорт MotiveWave → ATAS, data/manual_zones_ESZ6.csv) × убеждение дня по инвалидациям.

Зоны нарисованы в ценах фронт-контракта своего времени; ряд ES_X склеен под последний контракт, поэтому зона
сдвигается на сумму спредов роллов после её начала (как scripts/manual_zones.py в ветке Zones-1.8_and_TPO_stats).
Зона живёт с первой RTH-сессии после начала, LIFE сессий (или до правого края, если он не продлён).

Тест — первое за RTH-день касание зоны на минутках, если open дня был вне зоны: сверху — тест поддержки (реакция лонг),
снизу — сопротивления (реакция шорт). Исходы от минуты касания:
  реакция   — цена ушла на TARGET п. от ближнего края зоны раньше, чем на STOP п. за дальний край (в одной минуте — нет);
  принятие  — 2 close 30m подряд за дальним краем до конца дня.
Убеждение на момент касания:
  есть инвалидация раньше касания (возврат в VA, гэп, принятие за экстремумом вчера) → сторона после неё;
  иначе гипотеза открытия: open выше VAH вчера → лонг, ниже VAL → шорт, внутри VA → нет.
Тест «по убеждению» — реакция в ту же сторону, «против» — в обратную. Отдельно после D: тренд-похожий день по правилу
(сторона — знак close D − open) или нет.
Фальш — те же зоны, сдвинутые на ±U(1.5, 6) п. (5 прогонов), те же правила.

Запуск:  python -m scripts.manual_zones_context <файл минуток>
Результат: output/manual_zones_context.md, output/manual_zones_tests.csv
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from scripts.invalidation_1m import check_and_adjust, load_1m
from scripts.invalidation_stats import build, md
from scripts.invalidation_timing import event_minute
from scripts.regime_cd import RULE_DRIVE, RULE_OVERLAP, panel
from scripts.stage1_profiles import load_adjusted
from tpo.data import ROOT, load_config

INSTR = "ES_X"
LIFE = 40
TARGET, STOP = 5.0, 2.5
N_PLAC = 5
KINDS = ("va_return_1", "va_return_2", "gap_fill", "accept_vs_sup")


def load_zones(rolls: pd.DataFrame) -> pd.DataFrame:
    z = pd.read_csv(ROOT / "data" / "manual_zones_ESZ6.csv")
    z = z[(z.kind == "rectangle") & ~z.hidden].copy()
    z["color"] = z.meaning.str.split(" ").str[0]
    z["t0"] = pd.to_datetime(z.t1_utc).dt.tz_localize("UTC")
    z["tE"] = pd.to_datetime(z.t2_utc).dt.tz_localize("UTC")
    sw = rolls.switch_ts.dt.tz_convert("UTC").to_numpy()
    sp = rolls.spread.to_numpy()
    z["offset"] = [float(sp[sw > t].sum()) for t in z.t0]
    z["lo"], z["hi"] = z.price_low + z.offset, z.price_high + z.offset
    return z.reset_index(drop=True)


def zone_days(z, days: np.ndarray) -> list[np.ndarray]:
    out = []
    for r in z.itertuples():
        d0 = pd.Timestamp(r.t0.tz_convert("America/Chicago").date())
        i = np.searchsorted(days, np.datetime64(d0), side="right")     # со следующей сессии
        j = i + LIFE
        if not r.extend_right:
            d1 = pd.Timestamp(r.tE.tz_convert("America/Chicago").date())
            j = min(j, np.searchsorted(days, np.datetime64(d1), side="right"))
        out.append(days[i:j])
    return out


def test_zone(g: pd.DataFrame, lo: float, hi: float) -> dict | None:
    H, L, C = g.high.to_numpy(), g.low.to_numpy(), g.close.to_numpy()
    O = g.open.iloc[0]
    if lo <= O <= hi:
        return None
    if O > hi:
        t = np.flatnonzero(L <= hi)
        if not len(t):
            return None
        t = int(t[0])
        st = np.flatnonzero(L[t:] <= lo - STOP)
        tg = np.flatnonzero(H[t:] >= hi + TARGET)
        side, beyond = "лонг", C < lo
    else:
        t = np.flatnonzero(H >= lo)
        if not len(t):
            return None
        t = int(t[0])
        st = np.flatnonzero(H[t:] >= hi + STOP)
        tg = np.flatnonzero(L[t:] <= lo - TARGET)
        side, beyond = "шорт", C > hi
    i_st = st[0] if len(st) else np.inf
    i_tg = tg[0] if len(tg) else np.inf
    react = np.nan if (np.isinf(i_st) and np.isinf(i_tg)) else float(i_tg < i_st)
    c30 = beyond[29::30]
    k0 = t // 30
    acc = any(c30[j - 1] and c30[j] for j in range(max(k0, 0) + 1, len(c30)))
    return {"minute": t, "side": side, "react": react, "accept": acc}


def main(path: str) -> None:
    raw = load_1m(path)
    m1, _ = check_and_adjust(raw, INSTR)
    cfg = load_config(instrument=INSTR)
    _, daily, _, rolls, _ = load_adjusted(INSTR, cfg)
    daily = daily[~daily.short_day].sort_values("date").reset_index(drop=True)
    prev = daily.set_index("date").shift(1)
    days = np.array(sorted(m1), dtype="datetime64[ns]")
    z = load_zones(rolls)
    zd = zone_days(z, days)

    # инвалидации: время события на минутках
    ev, _, _ = build(INSTR, m1)
    ev = ev[ev.kind.isin(KINDS)].copy()
    mins = []
    for e in ev.itertuples():
        g = m1[e.date]
        mins.append(event_minute(e, g.low.to_numpy(float), g.high.to_numpy(float)))
    ev["ev_min"] = mins
    ev["conv"] = np.where(ev.dir == "лонг", "шорт", "лонг")
    evd = {d: g.sort_values("ev_min") for d, g in ev.groupby("date")}
    p = panel(INSTR)
    D = p[p.k == 3].set_index("date")
    rule = (D.overlap <= RULE_OVERLAP) & (D.drive_rel > RULE_DRIVE)

    def context(day, minute):
        y = prev.loc[day]
        O = m1[day].open.iloc[0]
        hyp = "лонг" if O > y.vah else ("шорт" if O < y.val else "нет")
        src = "гипотеза открытия"
        if day in evd:
            e = evd[day][evd[day].ev_min < minute]
            if len(e):
                hyp, src = e.conv.iloc[-1], "после инвалидации"
        tr = "до конца D"
        if minute >= 120 and day in rule.index:
            g = m1[day]
            dirD = "лонг" if g.close.iloc[119] > g.open.iloc[0] else "шорт"
            tr = f"тренд-похожий {dirD}" if rule.loc[day] else "не тренд"
        return hyp, src, tr

    rng = np.random.default_rng(7)
    rows = []
    for zi, r in z.iterrows():
        shifts = [0.0] + [float(np.round(rng.uniform(1.5, 6) * rng.choice([-1, 1]) * 4) / 4) for _ in range(N_PLAC)]
        for d in zd[zi]:
            day = pd.Timestamp(d)
            if day not in m1 or day not in prev.index or pd.isna(prev.loc[day].vah):
                continue
            g = m1[day]
            for run, sh in enumerate(shifts):
                res = test_zone(g, r.lo + sh, r.hi + sh)
                if res is None:
                    continue
                hyp, src, tr = context(day, res["minute"])
                align = "нет убеждения" if hyp == "нет" else ("по убеждению" if hyp == res["side"] else "против")
                if tr.startswith("тренд"):
                    tal = "тренд по ходу" if tr.endswith(res["side"]) else "тренд против"
                else:
                    tal = tr
                rows.append({"zone": r.id, "color": r.color, "date": day, "run": run, "real": run == 0, **res,
                             "убеждение": align, "источник": src, "D": tal})
    t = pd.DataFrame(rows)
    t["все"] = "все"
    t["год"] = t.date.dt.year
    t.to_csv(ROOT / "output" / "manual_zones_tests.csv", index=False)

    def tab(by):
        out = []
        for key, g in t.groupby(by, sort=False):
            key = key if isinstance(key, tuple) else (key,)
            re_, fa = g[g.real], g[~g.real]
            if len(re_) < 8:
                continue
            out.append({**dict(zip(by, key)), "тестов": len(re_),
                        "реакция %": round(100 * re_.react.dropna().mean(), 1),
                        "фальш %": round(100 * fa.react.dropna().mean(), 1),
                        "принятие %": round(100 * re_.accept.mean(), 1),
                        "фальш принятие %": round(100 * fa.accept.mean(), 1)})
        return pd.DataFrame(out)

    nz = t[t.real].zone.nunique()
    parts = [f"# Ручные зоны × убеждение дня: {nz} зон, {int(t.real.sum())} тестов "
             f"({t[t.real].date.nunique()} дней)\n",
             f"Реакция — {TARGET:g} п. от ближнего края раньше {STOP:g} п. за дальний; принятие — 2 close 30m за дальним "
             f"краем. Фальш — те же зоны, сдвинутые на 1.5–6 п. ({N_PLAC} прогонов).\n",
             "## Все\n", md(tab(["все"])),
             "\n## По убеждению на момент теста\n", md(tab(["убеждение"])),
             "\n## Убеждение × откуда оно\n", md(tab(["убеждение", "источник"])),
             "\n## После D: тренд-похожий день\n", md(tab(["D"])),
             "\n## По цвету\n", md(tab(["color"])),
             "\n## Цвет × убеждение\n", md(tab(["color", "убеждение"])),
             "\n## По году\n", md(tab(["год"])), "\n## Год × убеждение\n", md(tab(["год", "убеждение"]))]
    text = "\n".join(parts) + "\n"
    (ROOT / "output" / "manual_zones_context.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
