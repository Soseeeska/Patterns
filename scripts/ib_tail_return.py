"""Тейл IB и возврат в него: продолжаем ли лонг (шорт) и где держать инвалидацию.

Сетап (лонг, шорт — зеркально):
  * B обновил High периода A (B.high > A.high);
  * у IB есть покупательский тейл: single prints внизу IB — от Low IB до второго
    по высоте Low из A и B (тейл A — B.low > A.low; тейл B — B ушёл ниже A и
    развернулся вверх); длина ≥ tpo.tail_min_rows строк;
  * однонаправленное убеждение: в лонг-сценарии считаются только обновления High;
    обновление Low IB (прокол тейла) — инвалидация сценария.

Событие «возврат в тейл»: первый период X ≥ C, чей Low зашёл в single prints
(Low ≤ верх тейла − 1 тик). Вход — лимит на первой строке тейла, стоп — 1 тик под
Low IB. Разрез по тому, что было до захода:
  * «без обновления» — после IB ни один период не обновил High дня;
  * «обновили раньше» — High обновлял период из C..X−1, X пришёл в тейл без обновления;
  * «тот же» — X сам обновил High и дошёл до тейла; порядок внутри 30m-бара не виден,
    поэтому по close бара: в нижней половине — «экстр.→тейл» (скорее сначала High),
    в верхней — «тейл→экстр.» (скорее отбились от тейла и обновили High в том же периоде).
Исходы до конца дня:
  * тейл цел — Low IB не пробит до закрытия;
  * новый High — после X цена выше максимума дня на момент X;
  * High раньше стопа — новый High случился раньше, чем пробит Low IB
    (если оба в одном периоде — считается стопом);
  * R — результат в единицах риска (вход − стоп) при цели «максимум дня на момент X»,
    без цели и стопа — выход по close дня.

Инвалидация (все дни с сетапом, позиция с открытия C):
  * под тейлом — Low IB;
  * под последним обновившим — Low последнего периода, обновившего High (сначала B);
  * под прошлым периодом (OTF) — Low предыдущего завершённого периода.
Для каждого варианта: как часто стоп выбивает, и сколько из выбитых потом всё равно
дали новый High (ложная инвалидация); средний результат до close дня в пунктах.

Запуск:  python -m scripts.ib_tail_return [ES]
Результат: output/<INSTR>_ib_tail_return.csv (события), таблицы — в stdout.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from scripts.stage1_profiles import load_adjusted
from tpo.data import ROOT, load_config
from tpo.day_context import LETTERS, open_location

BUFFERS = (0, 1, 2, 4)                       # запас стопа под Low IB, пункты
OPEN_LONG = {"ниже Low": "вне диапазона против", "Low–VAL": "ниже value в диапазоне", "внутри VA": "внутри value",
             "VAH–High": "выше value в диапазоне", "выше High": "вне диапазона по ходу"}


def mirror(o, h, l, c, y):
    """Шорт как лонг на перевёрнутой цене."""
    yy = pd.Series({"high": -y.low, "low": -y.high, "vah": -y.val, "val": -y.vah, "poc": -y.poc})
    return -o, -l, -h, -c, yy


def events_for_day(O, H, L, C, y, tick, min_tail):
    """Возвращает (событие возврата или None, строки инвалидации) для одного направления."""
    if not H[1] > H[0]:
        return None, None
    ibl, top = min(L[0], L[1]), max(L[0], L[1])
    tail = top - ibl
    if tail < min_tail - 1e-9:
        return None, None
    src = "A" if L[1] > L[0] else "B"
    n = len(H)
    base = {"tail_src": src, "tail_pts": tail, "open_cat": OPEN_LONG[open_location(O[0], y)]}

    # --- инвалидация с открытия C ---
    inv = {}
    entry = O[2]
    for name in ("tail", "tail_then_up", "last_up", "otf"):
        # tail_then_up: стоп под тейлом, после обновления High периодом C+ — под Low этого периода;
        # last_up / otf: с самого начала под B (B первым обновил High, он же прошлый период)
        stop = ibl if name in ("tail", "tail_then_up") else L[1]
        hi = H[:2].max()
        out = None
        for j in range(2, n):
            if L[j] < stop:                       # стоп выбит в период j
                later_hi = H[j + 1:].max() if j + 1 < n else -np.inf
                out = {"hit": True, "hit_k": j, "pnl": stop - tick - entry, "moved": bool(stop > ibl),
                       "false": bool(later_hi > max(hi, H[j])),
                       "tail_ok_after": bool(L[j:].min() >= ibl)}
                break
            if H[j] > hi:
                hi = H[j]
                if name in ("last_up", "tail_then_up"):
                    stop = max(stop, L[j])
            if name == "otf":
                stop = max(stop, L[j])
        if out is None:
            out = {"hit": False, "hit_k": -1, "pnl": C[-1] - entry, "false": False, "tail_ok_after": True,
                   "moved": False}
        inv[name] = out

    # --- возврат в тейл ---
    X = next((j for j in range(2, n) if L[j] <= top - tick), None)
    if X is None:
        return None, (base, inv)
    hmax_before = H[:X].max()
    new_before = any(H[j] > H[:j].max() for j in range(2, X))
    n_up = sum(H[j] > H[:j].max() for j in range(2, X))
    same = H[X] > hmax_before
    # в том же периоде порядок не виден; close в верхней половине бара — скорее тейл → High,
    # в нижней — скорее High → тейл
    upper = C[X] - L[X] >= 0.5 * (H[X] - L[X])
    pre = (("тот же: тейл→экстр." if upper else "тот же: экстр.→тейл") if same
           else ("обновили раньше" if new_before else "без обновления"))
    otf = all(L[j] >= L[j - 1] for j in range(2, X))   # однонаправленно до захода
    E, S = top - tick, ibl - tick
    T = max(hmax_before, H[X])
    R = E - S
    res, pnl = "открыта", C[-1] - E
    for j in range(X, n):
        if L[j] < ibl:
            res, pnl = "стоп", S - E
            break
        if j > X and H[j] > T:
            res, pnl = "цель", T - E
            break
    after = H[X + 1:].max() if X + 1 < n else -np.inf
    buf = {}
    for b in BUFFERS:                         # стоп ниже Low IB на b пунктов
        sb, rb = ibl - b - tick, "открыта"
        pb = C[-1] - E
        for j in range(X, n):
            if L[j] < ibl - b:
                rb, pb = "стоп", sb - E
                break
            if j > X and H[j] > T:
                rb, pb = "цель", T - E
                break
        buf[f"stop_{b:g}"], buf[f"first_{b:g}"], buf[f"R_{b:g}"] = rb == "стоп", rb == "цель", pb / (E - sb)
    ev = dict(base, **buf, X=LETTERS[X], k=X, pre=pre, n_up=n_up, otf=otf,
              depth=(E - L[X:].min()) / tail if tail > 0 else np.nan,
              tail_ok=bool(L[X:].min() >= ibl), new_high=bool(after > T),
              target_first=res == "цель", res=res, R=pnl / R, pnl=pnl,
              close_above=bool(C[-1] > E))
    return ev, (base, inv)


def cfg_min_tail_pts(instrument):
    """Тейл для таблиц — как серая зона single prints (day_context.grey_min_ticks)."""
    cfg = load_config(instrument=instrument)
    return cfg["day_context"]["grey_min_ticks"] * cfg["data"]["instruments"][instrument]["tick_size"]


def run(instrument="ES"):
    cfg = load_config(instrument=instrument)
    bars, daily, _, _, tick = load_adjusted(instrument, cfg)
    min_tail = cfg["tpo"]["tail_min_rows"] * cfg["tpo"]["price_row_ticks"] * tick
    exp = cfg["data"]["expected_periods_per_day"]
    d = daily.sort_values("date").reset_index(drop=True)
    by_day = {k: g.sort_values("period") for k, g in bars.groupby("date")}
    split = pd.Timestamp(cfg["day_context"]["split_date"])
    evs, invs, n_days = [], [], 0
    for i in range(1, len(d)):
        y, t = d.iloc[i - 1], d.iloc[i]
        if t.short_day or y.short_day or len(by_day[t.date]) != exp:
            continue
        n_days += 1
        g = by_day[t.date]
        o, h, l, c = (g[x].to_numpy(float) for x in ("open", "high", "low", "close"))
        for side in ("лонг", "шорт"):
            args = (o, h, l, c, y) if side == "лонг" else mirror(o, h, l, c, y)
            ev, inv = events_for_day(*args[:4], args[4], tick, min_tail)
            per = "до 2025" if t.date < split else "2025–2026"
            if ev:
                evs.append(dict(ev, date=t.date, side=side, per=per))
            if inv:
                base, rows = inv
                for name, r in rows.items():
                    invs.append(dict(base, **r, how=name, date=t.date, side=side, per=per))
    return pd.DataFrame(evs), pd.DataFrame(invs), n_days


def pct(s):
    return f"{100 * s.mean():.1f}" if len(s) else "—"


def summary(g):
    return pd.Series({"n": len(g), "тейл цел %": pct(g.tail_ok), "новый экстр. %": pct(g.new_high),
                      "экстр. раньше стопа %": pct(g.target_first), "стоп %": pct(g.res == "стоп"),
                      "close лучше входа %": pct(g.close_above), "ср. R": f"{g.R.mean():+.2f}"})


def show(df, keys, title, min_n=15):
    print(f"\n{title}")
    t = df.groupby(keys, sort=True, observed=True).apply(summary, include_groups=False)
    t = t[t.n >= min_n] if min_n else t
    print(t.to_string())


def main(instrument="ES"):
    pd.set_option("display.width", 200)
    ev, inv, n_days = run(instrument)
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    ev.to_csv(out / f"{instrument}_ib_tail_return.csv", index=False)
    min_pts = cfg_min_tail_pts(instrument)
    ev["tail_b"] = pd.cut(ev.tail_pts, [0, 2, 4, 8, 1e9], right=False,
                          labels=["< 2 п.", "2–4 п.", "4–8 п.", "≥ 8 п."])
    ev_all = ev
    ev = ev[ev.tail_pts >= min_pts].copy()
    inv = inv[inv.tail_pts >= min_pts]
    setups = inv[inv.how == "tail"]
    print(f"Дней: {n_days}. Сетап (B обновил экстремум A, тейл IB): лонг {int((setups.side == 'лонг').sum())},"
          f" шорт {int((setups.side == 'шорт').sum())}. Возвратов в тейл: лонг {int((ev.side == 'лонг').sum())},"
          f" шорт {int((ev.side == 'шорт').sum())}. Тейл ≥ {min_pts:g} п. (короче — только в разрезе по длине).")
    order_pre = ["без обновления", "обновили раньше", "тот же: экстр.→тейл", "тот же: тейл→экстр."]
    ev["pre"] = pd.Categorical(ev.pre, order_pre, ordered=True)
    ev_all["tail_b"] = ev_all.tail_b.cat.as_ordered()
    ev["Xg"] = pd.Categorical(np.where(ev.k >= 6, "G–L", np.where(ev.k >= 4, "E–F", ev.X)),
                              ["C", "D", "E–F", "G–L"], ordered=True)
    ev = ev.sort_values(["side", "k"])
    for side in ("лонг", "шорт"):
        e = ev[ev.side == side]
        print(f"\n================ {side.upper()} ================"
              + ("  (зеркально: High → Low, тейл сверху)" if side == "шорт" else ""))
        show(ev_all[ev_all.side == side], ["tail_b"], "Длина тейла (все тейлы)", 0)
        show(e, ["pre"], "Возврат в тейл: что было до захода", 0)
        show(e, ["Xg", "pre"], "Возврат в тейл: период захода × обновление до захода", 10)
        show(e, ["tail_src", "pre"], "Чей тейл (A — B выше A; B — B ушёл за A и развернулся)", 10)
        show(e[e.k >= 3], ["otf", "pre"], "Заход в D и позже: однонаправленно ли шли периоды C..X−1 до захода", 10)
        show(e, ["open_cat"], "Место открытия к вчерашнему профилю («по ходу» — выше для лонга, ниже для шорта)", 10)
        show(e, ["per", "pre"], "Устойчивость: до 2025 / 2025–2026", 10)
        w = e[e.new_high]
        dep = w.depth.quantile([0.5, 0.75, 0.9])
        print(f"\nГлубина захода в тейл у сделок, давших новый экстремум (доля тейла от верха): "
              f"медиана {dep[0.5]:.2f}, 75% {dep[0.75]:.2f}, 90% {dep[0.9]:.2f}; "
              f"прокол Low IB и всё равно новый экстремум — {pct(e.new_high & ~e.tail_ok)}% всех заходов")

        print("\nЗапас стопа под Low IB (возвраты в тейл; цель — экстремум дня на момент захода)")
        print(pd.DataFrame([{"запас, п.": b, "стоп %": pct(e[f"stop_{b:g}"]),
                             "экстр. раньше стопа %": pct(e[f"first_{b:g}"]),
                             "ср. R": f"{e[f'R_{b:g}'].mean():+.2f}"} for b in BUFFERS]).set_index("запас, п.").to_string())

        s = inv[inv.side == side]
        print("\nИнвалидация с открытия C (все дни с сетапом), выход по close дня или по стопу")
        rows = []
        for how, name in (("tail", "под тейлом (Low IB)"),
                          ("tail_then_up", "под тейлом → под обновившим High (C+)"),
                          ("last_up", "под B → под обновившим High"),
                          ("otf", "под прошлым периодом (OTF)")):
            g = s[s.how == how]
            hit = g[g.hit]
            rows.append({"стоп": name, "n": len(g), "выбило %": pct(g.hit),
                         "из выбитых потом новый экстр. %": pct(hit["false"]),
                         "из выбитых тейл цел до конца %": pct(hit.tail_ok_after),
                         "ср. пунктов": f"{g.pnl.mean():+.2f}", "медиана": f"{g.pnl.median():+.2f}",
                         "доля плюсовых %": pct(g.pnl > 0)})
        print(pd.DataFrame(rows).set_index("стоп").to_string())
        lu = s[(s.how == "tail_then_up") & s.hit & s.moved].copy()
        lu["когда"] = pd.Categorical(np.where(lu.hit_k >= 6, "G–L", np.where(lu.hit_k >= 4, "E–F",
                                     [LETTERS[k] for k in lu.hit_k])), ["C", "D", "E–F", "G–L"], ordered=True)
        print("\nПодтянутый стоп «под обновившим High» (уже выше тейла) выбит — в каком периоде и что дальше")
        print(lu.groupby("когда", observed=True).apply(lambda g: pd.Series({
            "n": len(g), "потом новый экстр. %": pct(g["false"]), "тейл цел %": pct(g.tail_ok_after)}),
            include_groups=False).to_string())


if __name__ == "__main__":
    main(*sys.argv[1:2])
