"""Инвалидации гипотезы дня: как часто они «отрабатывают» — старая сторона больше не оживает.

Строка = событие инвалидации (tpo/invalidation.py) в полном RTH-дне; вчера — предыдущий полный RTH-день.
Лонг и шорт сведены вместе (шорт — зеркальный день). Исходы — до конца RTH:
  не вернулись  — после события нет нового экстремума дня за экстремумом до события (лонги больше не нужны);
  стоп раньше   — сделка в старую сторону по цене события: −R раньше +R, R = 0.2 × средний диапазон 20 дней;
  close за      — день закрылся дальше цены события в новую сторону;
  обратная      — потом 2 close подряд обратно за линией обратной инвалидации (гипотеза ожила).
База — те же исходы в любой день и любой бар с тем же периодом и тем же расстоянием от цены до экстремума дня
(в долях среднего диапазона): то, что было бы без сигнала, просто из-за того, где цена.

Запуск:  python -m scripts.invalidation_stats [ES]
Результат: output/<INSTR>_invalidation_events.csv, output/<INSTR>_invalidation_tables.md
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from scripts.stage1_profiles import load_adjusted
from tpo.data import ROOT, load_config
from tpo.day_type import classify_days
from tpo.invalidation import (LETTERS, Day, Prev, all_events, context, minute_vwap, mirror_day,
                              new_side_mfe_1m, new_side_trade_1m, outcome, stop_first_1m)

R_SHARE = 0.2
GAP_TICKS = 8
STOP_PTS, TARGET_PTS = 2.5, 5.0          # сделка «как на минутке»: стоп 2.5 п., цель 2R (только с минутками)
SPLIT = pd.Timestamp("2025-01-01")
DIST_BINS = [-1e9, 0.05, 0.15, 0.3, 0.5, 1e9]
KBUCKET = {0: "A–B", 1: "A–B", 2: "C", 3: "D–F", 4: "D–F", 5: "D–F", 6: "G–I", 7: "G–I", 8: "G–I",
           9: "J–L", 10: "J–L", 11: "J–L"}
NAMES = {
    "va_return_2": "Возврат в VA вчера: 2 close подряд внутри",
    "va_return_1": "Возврат в VA вчера: 1 close внутри (без «задержалась»)",
    "otd": "OTD: прошив экстремума вчера и close за open в A–C",
    "otd_late": "То же, но close за open позже C",
    "ib_fail_shallow": "Пробой IB → первый возврат неглубокий (< 25% IB)",
    "ib_fail_d25": "Пробой IB → close внутри IB глубже 25%",
    "ib_fail_d50": "Пробой IB → close за серединой IB",
    "gap_fill": "Гэп ≥ 2 п. полностью закрыт (касание close вчера)",
    "reject": "Отторжение вместо принятия: 1 close за экстремумом вчера, следующий обратно",
    "accept_undo": "Принятие (2 close за экстремумом вчера) отменено: close обратно",
    "accept_vs_sup": "Принятие вместо отторжения: 2 close за экстремумом вчера против гипотезы",
    "vwap_mid": "VWAP: флип мида",
    "vwap_half": "VWAP: флип противоположной 0.5σ",
}


def new_side_1m(day: Day, start: int, price: float) -> dict:
    """Сделки в новую сторону по минуткам: стоп 2.5 п., цель 2.5 / 5 п.; ход в новую сторону до стопа 2.5 п."""
    if day.mH is None:
        return {"ns_1r": np.nan, "ns_2r": np.nan, "ns_mfe": np.nan}
    return {"ns_1r": new_side_trade_1m(day.mH, day.mL, start, price, STOP_PTS, STOP_PTS),
            "ns_2r": new_side_trade_1m(day.mH, day.mL, start, price, STOP_PTS, TARGET_PTS),
            "ns_mfe": new_side_mfe_1m(day.mH, day.mL, start, price, STOP_PTS)}


def day_arrays(g: pd.DataFrame) -> Day:
    g = g.sort_values("period")
    return Day(float(g.open.iloc[0]), g.high.to_numpy(float), g.low.to_numpy(float),
               g.close.to_numpy(float), g.volume.to_numpy(float))


def build(instrument: str = "ES", m1: dict | None = None):
    """m1 — {date: минутки дня (390 строк, цены приведены к back-adjust 30m)}: тогда события считаются только в
    днях с минутками, VWAP — по минуткам, и добавляется стоп / цель по минуткам (stop1m)."""
    cfg = load_config(instrument=instrument)
    bars, daily, prof, _, tick = load_adjusted(instrument, cfg)
    d = classify_days(daily, prof, cfg, tick)
    d = d[~d.short_day].sort_values("date").reset_index(drop=True)
    d["avg"] = (d.high - d.low).rolling(20, min_periods=10).mean().shift(1)
    per = {k: g for k, g in bars.groupby("date")}
    ev_rows, base_rows = [], []
    for i in range(1, len(d)):
        t, y = d.iloc[i], d.iloc[i - 1]
        if np.isnan(t.avg) or (m1 is not None and t.date not in m1):
            continue
        R = R_SHARE * t.avg
        day0 = day_arrays(per[t.date])
        if m1 is not None:
            g = m1[t.date]
            mH, mL, mC, mV = (g[c].to_numpy(float) for c in ("high", "low", "close", "volume"))
            day0.vw, day0.sd = minute_vwap(mH, mL, mC, mV)
            day0.mH, day0.mL = mH, mL
        prev0 = Prev(y.high, y.low, y.vah, y.val, y.poc, y.close)
        for sign, (day, prev) in ((1, (day0, prev0)), (-1, mirror_day(day0, prev0))):
            n = len(day.C)
            # база: любой бар дня
            for k in range(n - 1):
                o = outcome(day, k, day.C[k], R, np.full(n, np.inf))
                base_rows.append({"date": t.date, "sign": sign, "k": k, "dist": o["dist"] / t.avg,
                                  "dist2": o["dist2"] / t.avg, "extended": o["extended"],
                                  **new_side_1m(day, (k + 1) * 30, day.C[k]), "resumed": o["resumed"],
                                  "stop": o["stop"], "close_beyond": o["close_beyond"],
                                  "stop1m": (stop_first_1m(day.mH, day.mL, (k + 1) * 30, day.C[k], R)[0]
                                             if day.mH is not None else np.nan),
                                  "stop2r": (stop_first_1m(day.mH, day.mL, (k + 1) * 30, day.C[k], STOP_PTS,
                                                           TARGET_PTS)[0] if day.mH is not None else np.nan),
                                  "stop1r": (stop_first_1m(day.mH, day.mL, (k + 1) * 30, day.C[k], STOP_PTS)[0]
                                             if day.mH is not None else np.nan)})
            re = t.re_direction
            re_hyp = {"up": "по гипотезе", "down": "против"}.get(re, "")
            if sign == -1:
                re_hyp = {"по гипотезе": "против", "против": "по гипотезе"}.get(re_hyp, "")
            one_sided = t.day_type in ("Trend", "Normal Variation", "Double Distribution")
            post = (f"{'Trend' if t.day_type == 'Trend' else 'одна сторона RE'} {re_hyp}"
                    if one_sided and re_hyp else "баланс (Normal / Non-trend / Neutral)")
            for e in all_events(day, prev, GAP_TICKS * tick):
                if e.k >= n - 1:
                    continue
                o = outcome(day, e.k, e.price, R, e.reverse)
                s1 = tie = s2 = s3 = np.nan
                if day.mH is not None:
                    start = (e.k + 1) * 30
                    if e.kind == "gap_fill":         # касание уровня — внутри бара: с минуты после касания
                        start = e.k * 30 + int(np.flatnonzero(day.mL[e.k * 30:] <= e.price)[0]) + 1
                    s1, tie = stop_first_1m(day.mH, day.mL, start, e.price, R)
                    s2 = stop_first_1m(day.mH, day.mL, start, e.price, STOP_PTS, TARGET_PTS)[0]
                    s3 = stop_first_1m(day.mH, day.mL, start, e.price, STOP_PTS)[0]
                ns = new_side_1m(day, start if day.mH is not None else 0, e.price)
                row = {"date": t.date, "dir": "лонг" if sign == 1 else "шорт", "kind": e.kind, "sub": e.sub,
                       "k": e.k, "period": LETTERS[e.k], "kb": KBUCKET[e.k], "price": sign * e.price,
                       "dist": o["dist"] / t.avg, **{x: o[x] for x in ("resumed", "stop", "close_beyond", "reversed",
                                                            "resumed_while_off", "resumed_after_rev")},
                       "target_hit": (bool(day.L[e.k + 1:].min() <= e.target) if not np.isnan(e.target) else np.nan),
                       "stop1m": s1, "tie1m": tie, "stop2r": s2, "stop1r": s3, **ns,
                       "dist2": o["dist2"] / t.avg, "extended": o["extended"],
                       "day_type": t.day_type, "post": post, **context(day, prev, e.k)}
                ev_rows.append(row)
    ev, base = pd.DataFrame(ev_rows), pd.DataFrame(base_rows)
    for f in (ev, base):
        f["db"] = pd.cut(f.dist, DIST_BINS, labels=False)
    cols = ["resumed", "stop", "close_beyond", "stop1m", "stop2r", "stop1r"]
    bt = base.groupby(["k", "db"])[cols].mean()
    m = bt.reindex(pd.MultiIndex.from_arrays([ev.k, ev.db])).to_numpy()
    for i, c in enumerate(["b_resumed", "b_stop", "b_close", "b_stop1m", "b_stop2r", "b_stop1r"]):
        ev[c] = m[:, i]
    return ev, base, len(d)


def summary(f: pd.DataFrame) -> dict:
    pre, post = f[f.date < SPLIT], f[f.date >= SPLIT]
    pct = lambda s: round(100 * s.mean(), 1) if len(s.dropna()) else np.nan
    return {
        "n": len(f),
        "не вернулись %": pct(~f.resumed), "база %": pct(1 - f.b_resumed),
        "стоп раньше %": pct(f.stop.dropna()), "база стоп %": pct(f.b_stop),
        "close за %": pct(f.close_beyond), "база close %": pct(f.b_close),
        "обратная %": pct(f.reversed),
        "новый экстр. при выкл. %": pct(f.resumed_while_off),
        "после обратной экстр. %": pct(f.resumed_after_rev.dropna().astype(float)),
        "не вернулись до 2025 / 2025+": f"{pct(~pre.resumed)} / {pct(~post.resumed)} ({len(pre)}/{len(post)})",
    }


def table(ev: pd.DataFrame, by: list[str] | None, min_n: int = 15) -> pd.DataFrame:
    if not by:
        return pd.DataFrame([summary(ev)])
    rows = []
    for key, g in ev.groupby(by, sort=True):
        if len(g) < min_n:
            continue
        key = key if isinstance(key, tuple) else (key,)
        rows.append({**dict(zip(by, key)), **summary(g)})
    return pd.DataFrame(rows)


def md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        out.append("| " + " | ".join("" if (isinstance(x, float) and np.isnan(x)) else str(x) for x in r) + " |")
    return "\n".join(out)


def main(instrument: str = "ES") -> None:
    ev, base, ndays = build(instrument)
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    ev.to_csv(out / f"{instrument}_invalidation_events.csv", index=False, float_format="%.3f")
    ev["name"] = ev.kind.map(NAMES)
    order = list(NAMES)
    ev["kind"] = pd.Categorical(ev.kind, order, ordered=True)
    parts = [f"# Инвалидации, {instrument}: {ndays} полных RTH-дней, {len(ev)} событий (лонг + шорт)\n"]
    parts.append("## 1. Все типы (события с C и позже)\n")
    t = table(ev[ev.k >= 2], ["kind"], 1)
    t.insert(1, "что", t.kind.map(NAMES))
    parts.append(md(t))
    parts.append("\n## 2. По периоду события (правило: до C гипотеза не подтверждена)\n")
    parts.append(md(table(ev, ["kind", "kb"])))
    parts.append("\n## 3. По убеждению к моменту события (C и позже)\n")
    parts.append(md(table(ev[ev.k >= 2], ["kind", "conviction"])))
    parts.append("\n## 4. По месту открытия (C и позже)\n")
    parts.append(md(table(ev[ev.k >= 2], ["kind", "open_loc"])))
    parts.append("\n## 5. По итоговому типу дня (известен только после закрытия; C и позже)\n")
    parts.append(md(table(ev[ev.k >= 2], ["kind", "post"])))
    parts.append("\n## 6. Подтипы\n")
    parts.append(md(table(ev[ev["sub"] != ""], ["kind", "sub"])))
    va = ev[ev.kind.isin(["va_return_1", "va_return_2"])]
    parts.append("\n## 7. Возврат в VA: дошли до другого края VA\n")
    parts.append(md(va.groupby(["kind", "kb"], observed=True).target_hit.agg(["size", "mean"])
                    .assign(mean=lambda x: (100 * x["mean"]).round(1)).reset_index()
                    .rename(columns={"size": "n", "mean": "другой край VA %"})))
    parts.append("\n## 8. По направлению (C и позже)\n")
    parts.append(md(table(ev[ev.k >= 2], ["kind", "dir"])))
    text = "\n".join(parts) + "\n"
    (out / f"{instrument}_invalidation_tables.md").write_text(text, encoding="utf-8")
    print(text)
    print("База по барам:", len(base))


if __name__ == "__main__":
    main(*sys.argv[1:])
