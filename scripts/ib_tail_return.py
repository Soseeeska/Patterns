"""Тейл A (инициатива на открытии) и заход в него периодом C / D …: продолжаем ли лонг (шорт).

Сетап (лонг; шорт — зеркально, тейл сверху):
  * тейл A — single prints периода A под Low B: B.low − A.low ≥ ib_tail.min_tail_points;
  * B обновил High A (B.high > A.high);
  * однонаправленное убеждение: в лонг-сценарии считаются обновления High; пробой Low A
    (тейла) — инвалидация.
Событие: первый период X ≥ C, чей Low зашёл в тейл (Low ≤ Low B − 1 тик), но не прошил
его насквозь (Low X ≥ Low A). Главный случай — X = C и C в этом же периоде обновил High дня
(порядок внутри периода не важен). Для сравнения — X без обновления High, X = D, E, ….
После события (с периода X+1) до конца дня:
  * новый High — выше максимума дня на конец X;
  * тейл пробит — Low ниже Low A;
  * что раньше — новый High или пробой тейла (оба в одном периоде — считается пробоем);
  * по периодам: обновил ли период High дня, Low прошлого периода, пробил ли тейл.
Тейл сверху: на конец периода j single prints над вторым по высоте High ≥ min_top_tail_points,
и их оставил уже завершённый период (следующие периоды туда не вернулись). Считается без
подглядывания: состояние на конец j → что дальше.
Инвалидация после события C (вход по open D, выход по стопу или close дня): под Low A,
под Low C (внутри тейла), под Low каждого следующего периода, обновившего High.

Запуск:  python -m scripts.ib_tail_return [ES]
Результат: output/<INSTR>_ib_tail_return.csv (события), output/<INSTR>_ib_tail_tpo_<N>.png
(TPO-примеры: заход C / D в тейл), таблицы — в stdout.
"""
from __future__ import annotations

import math
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.stage1_profiles import load_adjusted
from scripts.top_zones_plot import INK, MUTED, SURFACE
from tpo.data import ROOT, load_config
from tpo.day_context import LETTERS, open_location
from tpo.day_type import classify_days

OPEN_LONG = {"ниже Low": "вне диапазона против", "Low–VAL": "вне value в диапазоне (против)",
             "внутри VA": "внутри value", "VAH–High": "вне value в диапазоне (по ходу)",
             "выше High": "вне диапазона по ходу"}
TAIL = "#1baf7a"
# форма вчерашнего профиля в «лонговых» координатах: для шорта b ↔ P
MIRROR_SHAPE = {"P": "b", "b": "P"}
SHAPE_OK = ("P", "D")                    # лонг: вчера P или D; шорт (зеркально): b или D
SHAPE_NAME = {"лонг": {"P": "P", "D": "D", "b": "b", "B": "B (DD)", "thin": "тонкий"},
              "шорт": {"P": "b", "D": "D", "b": "P", "B": "B (DD)", "thin": "тонкий"}}
OPEN_ORDER = ["вне диапазона против", "вне value в диапазоне (против)", "внутри value",
              "вне value в диапазоне (по ходу)", "вне диапазона по ходу"]


def top_tail(H, j, min_top):
    """Тейл сверху на конец периода j: (владелец или None, длина)."""
    h = H[:j + 1]
    own = int(np.argmax(h))
    ln = h[own] - np.delete(h, own).max()
    if ln >= min_top - 1e-9 and own < j:
        return own, ln
    return None, ln


def tail_function(a_low, b_close, y):
    """Что сделал тейл A к концу IB относительно вчера (лонговые координаты):
    выбил цену из value / из диапазона (close B за VAH / High, тейл начался не выше уровня),
    весь IB вне диапазона, либо функции нет."""
    if a_low > y.high:
        return "весь IB вне диапазона"
    if b_close > y.high:
        return "выбил из диапазона"
    if b_close > y.vah and a_low <= y.vah:
        return "выбил из value"
    if b_close > y.vah:
        return "без функции: уже за value"
    return "без функции: close B не за value"


FUNC_ORDER = ["выбил из диапазона", "выбил из value", "весь IB вне диапазона",
              "без функции: уже за value", "без функции: close B не за value"]
FUNC_OK = ("выбил из диапазона", "выбил из value")


def day_record(O, H, L, C, y, tick, min_tail, min_top):
    """Сетап и событие для одного направления (цены уже «лонговые»)."""
    if not (H[1] > H[0] and L[1] - L[0] >= min_tail - 1e-9):
        return None
    n = len(H)
    ibl, top = L[0], L[1]
    r = {"tail_pts": top - ibl, "ibl": ibl, "top": top,
         "open_cat": OPEN_LONG[open_location(O[0], y)], "X": None,
         # весь сетап, с C до конца дня: тейл цел, новый High над IB, что раньше
         "s_tail_ok": bool(L[2:].min() >= ibl), "s_new_high": bool(H[2:].max() > H[:2].max())}
    s_first = "ни то, ни другое"
    for j in range(2, n):
        if L[j] < ibl:
            s_first = "пробой тейла"
            break
        if H[j] > H[:2].max():
            s_first = "новый High"
            break
    r["s_first"] = s_first
    r["func"] = tail_function(L[0], C[1], y)
    X = next((j for j in range(2, n) if L[j] <= top - tick), None)
    if X is None:
        return r
    r.update(X=X, through=bool(L[X] < ibl))
    hb = H[:X].max()
    upd = bool(H[X] > hb)
    T = max(hb, H[X])
    r.update(upd=upd, prior_upd=any(H[j] > H[:j].max() for j in range(2, X)), T=T,
             ext_top=H[X] - hb if upd else 0.0, cover=min((top - L[X]) / (top - ibl), 1.0),
             close_upper=bool(C[X] - L[X] >= 0.5 * (H[X] - L[X])))
    # исход после X
    first, k_first = "ни то, ни другое", -1
    for j in range(X + 1, n):
        if L[j] < ibl:
            first, k_first = "пробой тейла", j
            break
        if H[j] > T:
            first, k_first = "новый High", j
            break
    r.update(first=first, k_first=k_first,
             new_high=bool(X + 1 < n and H[X + 1:].max() > T),
             tail_ok=bool(L[X:].min() >= ibl),
             close_vs_entry=C[-1] - (top - tick))
    # по периодам после X
    for j in range(X + 1, n):
        r[f"p{j}_hi"] = bool(H[j] > H[:j].max())
        r[f"p{j}_prevlow"] = bool(L[j] < L[j - 1])
        r[f"p{j}_brk"] = bool(L[j] < ibl and L[X:j].min() >= ibl)
        r[f"p{j}_cum_hi"] = bool(H[X + 1:j + 1].max() > T)
        r[f"p{j}_cum_brk"] = bool(L[X:j + 1].min() < ibl)
    # состояния «тейл сверху» на конец j, пока тейл A цел
    st = []
    for j in range(X + 1, n - 1):
        if L[X:j + 1].min() < ibl:
            break
        own, ln = top_tail(H, j, min_top)
        st.append({"j": j, "top_owner": own, "top_len": ln,
                   "later_hi": bool(H[j + 1:].max() > H[:j + 1].max()),
                   "later_brk": bool(L[j + 1:].min() < ibl)})
    r["states"] = st
    # инвалидация после события C: вход по open D
    if X == 2 and upd:
        E = O[3]
        for name in ("A", "C", "trail"):
            stop = ibl if name == "A" else L[2]
            hi, res = H[:3].max(), None
            for j in range(3, n):
                if L[j] < stop:
                    res = {"hit": True, "pnl": stop - tick - E,
                           "after_hi": bool(j + 1 < n and H[j + 1:].max() > max(hi, H[j])),
                           "tail_ok": bool(L[j:].min() >= ibl)}
                    break
                if H[j] > hi:
                    hi = H[j]
                    if name == "trail":
                        stop = max(stop, L[j])
            res = res or {"hit": False, "pnl": C[-1] - E, "after_hi": False, "tail_ok": True}
            r.update({f"inv_{name}_{k}": v for k, v in res.items()})
    return r


def run(instrument="ES"):
    cfg = load_config(instrument=instrument)
    bars, daily, profiles, _, tick = load_adjusted(instrument, cfg)
    daily = classify_days(daily, profiles, cfg, tick)
    c = cfg["ib_tail"]
    exp = cfg["data"]["expected_periods_per_day"]
    d = daily.sort_values("date").reset_index(drop=True)
    by_day = {k: g.sort_values("period") for k, g in bars.groupby("date")}
    split = pd.Timestamp(cfg["day_context"]["split_date"])
    recs, n_days = [], 0
    for i in range(1, len(d)):
        y, t = d.iloc[i - 1], d.iloc[i]
        if t.short_day or y.short_day or len(by_day[t.date]) != exp:
            continue
        n_days += 1
        g = by_day[t.date]
        o, h, l, cl = (g[x].to_numpy(float) for x in ("open", "high", "low", "close"))
        for side, s in (("лонг", 1), ("шорт", -1)):
            if s == 1:
                args = (o, h, l, cl, y)
            else:
                yy = pd.Series({"high": -y.low, "low": -y.high, "vah": -y.val, "val": -y.vah, "poc": -y.poc})
                args = (-o, -l, -h, -cl, yy)
            r = day_record(*args, tick, c["min_tail_points"], c["min_top_tail_points"])
            if r:
                shp = y.profile_shape if s == 1 else MIRROR_SHAPE.get(y.profile_shape, y.profile_shape)
                recs.append(dict(r, date=t.date, side=side, sign=s, prev_shape=shp,
                                 per="до 2025" if t.date < split else "2025–2026"))
    return pd.DataFrame(recs), n_days, bars, cfg, tick, daily


def pct(s):
    s = pd.Series(s, dtype=float)
    return f"{100 * s.mean():.1f}" if len(s) else "—"


def outcome(g):
    return pd.Series({"n": len(g), "новый High %": pct(g.new_high), "тейл цел %": pct(g.tail_ok),
                      "High раньше пробоя %": pct(g["first"] == "новый High"),
                      "пробой раньше High %": pct(g["first"] == "пробой тейла"),
                      "close выше входа %": pct(g.close_vs_entry > 0)})


def table(df, keys, title, min_n=8):
    print(f"\n{title}")
    t = df.groupby(keys, sort=True, observed=True).apply(outcome, include_groups=False)
    print(t[t.n >= min_n].to_string() if len(t) else "—")


def grp_x(k):
    return LETTERS[k] if k <= 4 else ("F–H" if k <= 7 else "I–L")


def per_period(e, X):
    rows = []
    for j in range(X + 1, 13):
        rows.append({"период": LETTERS[j], "обновил High %": pct(e[f"p{j}_hi"]),
                     "обновил Low прошлого %": pct(e[f"p{j}_prevlow"]),
                     "пробил тейл в этом периоде %": pct(e[f"p{j}_brk"]),
                     "новый High к концу периода %": pct(e[f"p{j}_cum_hi"]),
                     "тейл пробит к концу периода %": pct(e[f"p{j}_cum_brk"])})
    return pd.DataFrame(rows).set_index("период")


def states(e):
    st = [dict(s, date=r.date) for _, r in e.iterrows() for s in r.states]
    st = pd.DataFrame(st)
    if st.empty:
        return st
    st["сверху"] = [("тейл " + LETTERS[int(o)]) if pd.notna(o) else "нет" for o in st.top_owner]
    st["сверху_да"] = np.where(st.top_owner.notna(), "есть тейл сверху", "нет тейла сверху")
    st["момент"] = pd.Categorical(np.where(st.j <= 5, "D–F", np.where(st.j <= 8, "G–I", "J–L")),
                                  ["D–F", "G–I", "J–L"], ordered=True)
    return st


def st_table(st, keys, title, min_n=10):
    print(f"\n{title}")
    t = st.groupby(keys, sort=True, observed=True).apply(lambda g: pd.Series({
        "строк": len(g), "дней": g.date.nunique(), "дальше новый High %": pct(g.later_hi),
        "дальше пробой тейла %": pct(g.later_brk)}), include_groups=False)
    print(t[t["строк"] >= min_n].to_string())


def invalidation(e):
    rows = []
    for name, lab in (("A", "под Low A (тейл)"), ("C", "под Low C (внутри тейла)"),
                      ("trail", "под Low C → под каждый период, обновивший High")):
        h = e[f"inv_{name}_hit"].astype(bool)
        hit = e[h]
        rows.append({"стоп": lab, "n": len(e), "выбило %": pct(h),
                     "из выбитых потом новый High %": pct(hit[f"inv_{name}_after_hi"].astype(bool)),
                     "из выбитых тейл A цел %": pct(hit[f"inv_{name}_tail_ok"].astype(bool)),
                     "ср. пунктов": f"{e[f'inv_{name}_pnl'].mean():+.2f}",
                     "медиана": f"{e[f'inv_{name}_pnl'].median():+.2f}",
                     "плюсовых %": pct(e[f"inv_{name}_pnl"] > 0)})
    return pd.DataFrame(rows).set_index("стоп")


def setup_outcome(g):
    return pd.Series({"n": len(g), "тейл цел до close %": pct(g.s_tail_ok),
                      "новый экстр. над IB %": pct(g.s_new_high),
                      "экстр. раньше пробоя %": pct(g.s_first == "новый High"),
                      "пробой раньше экстр. %": pct(g.s_first == "пробой тейла"),
                      "заходили в тейл %": pct(g.X.notna())})


def ranked(df, keys, fn, sort_col, title, min_n=8):
    print(f"\n{title}")
    t = df.groupby(keys, sort=True, observed=True).apply(fn, include_groups=False)
    t = t[t.n >= min_n]
    if len(t):
        t = t.assign(_k=t[sort_col].astype(float)).sort_values("_k", ascending=False).drop(columns="_k")
    print(t.to_string() if len(t) else "—")


def shape_section(df, ev, side):
    d = df[df.side == side].copy()
    names = SHAPE_NAME[side]
    d["вчера"] = d.prev_shape.map(names)
    d["open"] = pd.Categorical(d.open_cat, OPEN_ORDER, ordered=True)
    ok = d[d.prev_shape.isin(SHAPE_OK)]
    other = d[~d.prev_shape.isin(SHAPE_OK)]
    want = " / ".join(names[x] for x in SHAPE_OK)
    print(f"\n================ {side.upper()}: вчера {want} ================")
    print(f"Сетапов с тейлом A: вчера {want} — {len(ok)}, другие формы — {len(other)}.")
    base = pd.concat([ok.assign(гр=f"вчера {want}"), other.assign(гр="вчера другая форма")])
    ranked(base, ["гр"], setup_outcome, "новый экстр. над IB %",
           "Весь сетап (тейл A ≥ 3 п., B обновил экстремум A): с C до закрытия", 0)
    ranked(ok, ["вчера"], setup_outcome, "новый экстр. над IB %", "… по форме вчера")
    ranked(ok, ["open"], setup_outcome, "новый экстр. над IB %", f"… вчера {want}: место открытия")
    ranked(ok, ["вчера", "open"], setup_outcome, "новый экстр. над IB %", "… форма × место открытия")
    e = ev[(ev.side == side) & ~ev.through & ev.prev_shape.isin(SHAPE_OK)].copy()
    e["вчера"] = e.prev_shape.map(names)
    e["open"] = pd.Categorical(e.open_cat, OPEN_ORDER, ordered=True)
    e["заход"] = np.where(e.X == 2, "C", "D и позже")
    ranked(e, ["заход"], outcome, "новый High %", f"Первый заход в тейл (вчера {want}): кто зашёл", 0)
    ranked(e[e.X == 2], ["open"], outcome, "новый High %", "… заход C: место открытия")
    ranked(e[e.X == 2], ["вчера"], outcome, "новый High %", "… заход C: форма вчера")
    ranked(e[e.X > 2], ["open"], outcome, "новый High %", "… заход D и позже: место открытия")
    ec = e[(e.X == 2) & e.upd]
    print(f"\nC обновил экстремум и зашёл в тейл, вчера {want}: n = {len(ec)}")
    if len(ec):
        print(outcome(ec).to_string())


def func_section(df, ev, side):
    d = df[df.side == side].copy()
    names = SHAPE_NAME[side]
    want = " / ".join(names[x] for x in SHAPE_OK)
    d["функция"] = pd.Categorical(d.func, FUNC_ORDER, ordered=True)
    d["open"] = pd.Categorical(d.open_cat, OPEN_ORDER, ordered=True)
    d["вчера"] = np.where(d.prev_shape.isin(SHAPE_OK), f"вчера {want}", "вчера другая")
    lvl = "VAH / High" if side == "лонг" else "VAL / Low"
    print(f"\n================ {side.upper()}: функция тейла A (close B за {lvl} вчера) ================")
    ranked(d, ["функция"], setup_outcome, "тейл цел до close %", "Весь сетап: функция тейла", 0)
    d["есть функция"] = np.where(d.func.isin(FUNC_OK), "выбил из value / диапазона", "нет")
    ranked(d, ["есть функция", "per"], setup_outcome, "тейл цел до close %", "… устойчивость до 2025 / 2025–2026", 0)
    f = d[d.func.isin(FUNC_OK)]
    ranked(f, ["вчера"], setup_outcome, "тейл цел до close %", "Тейл выбил из value / диапазона: форма вчера", 0)
    ranked(f, ["функция", "вчера"], setup_outcome, "тейл цел до close %", "… функция × форма вчера")
    ranked(f, ["open"], setup_outcome, "тейл цел до close %", "… место открытия")
    e = ev[(ev.side == side) & ~ev.through].copy()
    e["функция"] = pd.Categorical(e.func, FUNC_ORDER, ordered=True)
    e["заход"] = np.where(e.X == 2, "C", "D и позже")
    e["вчера"] = np.where(e.prev_shape.isin(SHAPE_OK), f"вчера {want}", "вчера другая")
    ranked(e, ["функция", "заход"], outcome, "новый High %", "Первый заход в тейл: функция × кто зашёл")
    fe = e[e.func.isin(FUNC_OK)]
    ranked(fe, ["заход", "вчера"], outcome, "новый High %", "Тейл выбил из value / диапазона, заход: форма вчера")
    ec = fe[(fe.X == 2) & fe.upd]
    print(f"\nТейл выбил из value / диапазона, C обновил экстремум и зашёл в тейл: n = {len(ec)}")
    if len(ec):
        print(outcome(ec).to_string())


def pick_examples(ev, n):
    """Заход C / D в тейл (значит, обновил Low прошлого периода): разные исходы и стороны, свежие даты."""
    pool = ev[ev.X.isin([2, 3]) & ~ev.through & ev.func.isin(FUNC_OK)].sort_values("date", ascending=False)
    want = [(2, True, "новый High", 3), (2, True, "пробой тейла", 3),
            (3, None, "новый High", 2), (3, None, "пробой тейла", 2)]
    out, used = [], set()
    for x, upd, first, q in want:
        p = pool[(pool.X == x) & (pool["first"] == first)]
        if upd is not None:
            p = p[p.upd == upd]
        sides = ["лонг", "шорт"] * q
        for side in sides:
            if q == 0:
                break
            cand = p[(p.side == side) & ~p.date.isin(used)]
            if len(cand):
                out.append(cand.iloc[0])
                used.add(cand.iloc[0].date)
                q -= 1
    return out[:n]


def draw_prints_clip(ax, g, x0, R, lo, hi, hl_period=None, color=INK, fs=9.0):
    """TPO-буквы дня (как draw_prints), строки вне [lo, hi] не рисуются. Возвращает ширину."""
    filled = {}
    for b in g.itertuples():
        for k in range(math.floor(b.low / R), math.floor(b.high / R) + 1):
            col = filled.get(k, 0)
            filled[k] = col + 1
            yk = (k + 0.5) * R
            if not lo <= yk <= hi:
                continue
            hot = hl_period is not None and b.period == hl_period
            ax.text(x0 + col, yk, LETTERS[b.period], ha="center", va="center", fontsize=fs,
                    family="monospace", color="#e34948" if hot else color,
                    fontweight="bold" if hot else "normal", zorder=4)
    vis = [v for k, v in filled.items() if lo <= (k + 0.5) * R <= hi]
    return max(vis) if vis else 1


def plot_examples(ex, bars, daily, instrument, n_prior=5, lookback=60):
    out = ROOT / "output"
    paths = []
    days = sorted(bars.date.unique())
    dl = daily.set_index("date")
    for i, r in enumerate(ex, 1):
        g = bars[bars.date == r.date].sort_values("period")
        k = days.index(r.date)
        pd_ = days[k - 1]
        gp = bars[bars.date == pd_].sort_values("period")
        s, X = int(r.sign), int(r.X)
        lo, hi = min(g.low.min(), gp.low.min()) - 2, max(g.high.max(), gp.high.max()) + 2
        # до n_prior ближайших прошлых дней (раньше вчера), чей диапазон пересекается с днём события
        older = []
        for dd in reversed(days[max(0, k - 1 - lookback):k - 1]):
            row = dl.loc[dd]
            if row.short_day or row.high < g.low.min() or row.low > g.high.max():
                continue
            older.append(dd)
            if len(older) == n_prior:
                break
        older = older[::-1]
        R = 0.5 if hi - lo <= 45 else (1.0 if hi - lo <= 110 else (1.5 if hi - lo <= 170 else 2.0))
        seq = older + [pd_]
        fig, ax = plt.subplots(figsize=(7 + 3.0 * len(seq), max(7.0, (hi - lo) / R * 0.17)))
        fig.patch.set_facecolor(SURFACE)
        x = 0.0
        for n_d, dd in enumerate(seq):
            yd = dl.loc[dd]
            w = draw_prints_clip(ax, bars[bars.date == dd].sort_values("period"), x, R, lo, hi,
                                 color=INK if dd == pd_ else MUTED)
            for name, val, col in (("VAH", yd.vah, "#eb6834"), ("POC", yd.poc, "#6250d6"), ("VAL", yd.val, "#1baf7a")):
                if lo <= val <= hi:
                    ax.hlines(val, x - 0.5, x + w + 0.5, color=col, lw=1.0 if dd == pd_ else 0.8, ls="--", zorder=2)
                    if dd == pd_:
                        ax.text(x + w + 0.8, val, name, fontsize=8, color=col, va="center")
            gap = days.index(seq[n_d + 1]) - days.index(dd) - 1 if n_d + 1 < len(seq) else 0
            lab = f"{dd:%d.%m}" + (" — вчера" if dd == pd_ else "") + f", {yd.profile_shape}"
            out_ = ([f"↑ High {yd.high:.2f}"] if yd.high > hi else []) + ([f"↓ Low {yd.low:.2f}"] if yd.low < lo else [])
            if out_:
                lab += "\n" + ", ".join(out_)
            ax.text(x + w / 2, hi + 1.2 * R, lab, ha="center", fontsize=9 if dd != pd_ else 9.5,
                    color=INK if dd == pd_ else MUTED, va="bottom", linespacing=1.3)
            x += w + 3
            if gap:
                ax.text(x - 1.5, (lo + hi) / 2, f"⋯ {gap} дн.", ha="center", va="center", rotation=90,
                        fontsize=8, color=MUTED)
                x += 1
        x0 = x + 1
        ax.text(x0 + 3, hi + 1.2 * R, f"{r.date:%d.%m} — открытие: {r.open_cat}; тейл {r.func}", ha="left",
                fontsize=10, color=INK, va="bottom")
        right = x0 + draw_prints_clip(ax, g, x0, R, lo, hi, X) + 1
        t_lo, t_hi = sorted((s * r.ibl, s * r.top))
        ext = "High" if s == 1 else "Low"
        ax.fill_between([x0 - 1, right + 12], t_lo, t_hi, color=TAIL, alpha=0.16, lw=0, zorder=1)
        inv, T = s * r.ibl, s * r["T"]
        ax.hlines(inv, x0 - 1, right, color=TAIL, lw=1.4, zorder=2)
        ax.hlines(T, x0 - 1, right, color=MUTED, lw=0.9, ls="--", zorder=2)
        ax.annotate(f"{'Low' if s == 1 else 'High'} A — инвалидация {inv:.2f}", (right, inv),
                    xytext=(right + 0.6, inv), fontsize=9, color=TAIL, va="center", annotation_clip=False)
        mid = (t_lo + t_hi) / 2
        ax.annotate(f"тейл A {t_hi - t_lo:.2f} п.", (right, mid), xytext=(right + 0.6, mid + s * 2.2 * R),
                    fontsize=9, color=TAIL, va="center", annotation_clip=False)
        ax.annotate(f"{ext} дня на конец {LETTERS[X]} {T:.2f}", (right, T), xytext=(right + 0.6, T),
                    fontsize=9, color=MUTED, va="center", annotation_clip=False)
        side = "лонг (тейл A снизу)" if s == 1 else "шорт (тейл A сверху)"
        if r.upd:
            cond = f"{LETTERS[X]} обновил {ext} дня и зашёл в тейл"
        else:
            cond = f"{LETTERS[X]} зашёл в тейл без обновления {ext}" + \
                   (f" ({ext} обновлял C)" if r.prior_upd else "")
        res = {"новый High": f"дальше новый {ext} раньше пробоя тейла",
               "пробой тейла": f"дальше тейл пробит раньше нового {ext}",
               "ни то, ни другое": f"до конца дня ни нового {ext}, ни пробоя"}[r["first"]]
        when = f" ({LETTERS[int(r.k_first)]})" if r.k_first >= 0 else ""
        ax.set_title(f"{r.date:%d.%m.%Y} · {side}\n{cond}; {res}{when} · строка {R:g} п.",
                     fontsize=10.5, loc="left", color=INK, pad=34)
        ax.set_xlim(-1.5, right + 14)
        ax.set_ylim(lo, hi + 1.0 * R)
        ax.set_xticks([])
        ax.set_facecolor(SURFACE)
        ax.grid(axis="y", color="#ecebe7", lw=0.5)
        ax.tick_params(axis="y", labelsize=8.5, colors=MUTED)
        for sp in ("top", "right", "bottom"):
            ax.spines[sp].set_visible(False)
        ax.spines["left"].set_color("#c9c8c2")
        fig.text(0.01, 0.005, f"RTH TPO: A = 08:30 … M = 14:30 CT. Красные буквы — период {LETTERS[X]}, "
                 "зелёная полоса — тейл A, пунктир — экстремум дня на момент захода. Слева — вчера и до 5 прошлых дней, "
                 "пересекавшихся по цене с днём события (серые; окно обрезано по цене вчера + сегодня). "
                 "Цены back-adjusted (ESZ6).",
                 fontsize=8, color=MUTED)
        fig.tight_layout(rect=(0, 0.015, 1, 1))
        path = out / f"{instrument}_ib_tail_tpo_{i}.png"
        fig.savefig(path, dpi=130, facecolor=SURFACE)
        plt.close(fig)
        paths.append(path)
    return paths


def main(instrument="ES"):
    pd.set_option("display.width", 220)
    df, n_days, bars, cfg, _, daily = run(instrument)
    c = cfg["ib_tail"]
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    ev = df[df.X.notna()].copy()
    ev["X"] = ev.X.astype(int)
    ev["through"] = ev.through.astype(bool)
    ev["upd"] = ev.upd.astype(bool)
    ev.drop(columns=["states"]).to_csv(out / f"{instrument}_ib_tail_return.csv", index=False)
    print(f"Дней: {n_days}. Тейл A ≥ {c['min_tail_points']:g} п. и B обновил экстремум A: "
          f"лонг {int((df.side == 'лонг').sum())}, шорт {int((df.side == 'шорт').sum())}.")
    for side in ("лонг", "шорт"):
        d_all, e_all = df[df.side == side], ev[ev.side == side]
        e = e_all[~e_all.through].copy()
        e["кто"] = pd.Categorical(e.X.map(grp_x), ["C", "D", "E", "F–H", "I–L"], ordered=True)
        e["High в X"] = np.where(e.upd, "обновил", "не обновлял")
        print(f"\n================ {side.upper()} ================"
              + ("  (зеркально: High → Low, тейл A сверху)" if side == "шорт" else ""))
        print(f"Сетапов {len(d_all)}; в тейл не заходили {int(d_all.X.isna().sum())}; "
              f"первый заход прошил тейл насквозь {int(e_all.through.sum())} (исключены); событий {len(e)}.")
        table(e, ["кто", "High в X"], "Первый заход в тейл: какой период × обновил ли он High в том же периоде")
        table(e[e.X == 2], ["High в X", "per"], "Заход C: устойчивость до 2025 / 2025–2026")
        ec = e[(e.X == 2) & e.upd]
        ec2 = ec.assign(**{"C над IB": np.where(ec.ext_top >= c["min_top_tail_points"],
                                                 "≥ 3 п. (сверху принты C)", "< 3 п."),
                           "перекрыл тейл": np.where(ec.cover >= 0.5, "≥ половины", "< половины"),
                           "close C": np.where(ec.close_upper, "в верхней половине", "в нижней половине")})
        table(ec2, ["C над IB"], "C обновил High и зашёл в тейл: насколько C вышел над IB")
        table(ec2, ["перекрыл тейл"], "… насколько C перекрыл тейл")
        table(ec2, ["close C"], "… где закрылся C")
        table(ec2, ["open_cat"], "… место открытия к вчерашнему профилю")
        print(f"\nC обновил High и зашёл в тейл (n = {len(ec)}): что делает каждый следующий период")
        print(per_period(ec, 2).to_string())
        en = e[(e.X == 2) & ~e.upd]
        print(f"\nДля сравнения: C зашёл в тейл без обновления High (n = {len(en)})")
        print(per_period(en, 2).to_string())
        st_c, st_n = states(ec), states(en)
        st_table(st_c, ["сверху_да"], "C обновил High и зашёл в тейл → на конец периода j (тейл A ещё цел): "
                 "есть ли тейл сверху")
        st_table(st_c, ["момент", "сверху_да"], "… то же по моменту")
        st_table(st_c, ["сверху"], "… чей тейл сверху")
        st_table(st_n, ["сверху_да"], "C зашёл в тейл без обновления High → есть ли тейл сверху")
        st_table(st_n, ["сверху"], "… чей тейл сверху")
        st_table(states(e), ["сверху"], "Все первые заходы в тейл (любой период) → чей тейл сверху на конец периода")
        print("\nИнвалидация после «C обновил High и зашёл в тейл»: вход по open D, выход по стопу или close дня")
        print(invalidation(ec).to_string())
    print("\n\n################ ФУНКЦИЯ ТЕЙЛА: ВЫБИЛ ЛИ ЦЕНУ ИЗ VALUE / ДИАПАЗОНА ################")
    for side in ("лонг", "шорт"):
        func_section(df, ev, side)
    print("\n\n################ ВЧЕРАШНИЙ ПРОФИЛЬ × МЕСТО ОТКРЫТИЯ ################")
    print("Лонг: вчера P или D; шорт: вчера b или D. Строки отсортированы по продолжению.")
    for side in ("лонг", "шорт"):
        shape_section(df, ev, side)
    ex = pick_examples(ev, c["n_examples"])
    paths = plot_examples(ex, bars, daily, instrument, c["n_prior_days"], c["prior_lookback_days"])
    print("\nПримеры TPO:")
    for p, r in zip(paths, ex):
        print(f"  {p.name}: {r.date:%Y-%m-%d} {r.side}, вчера {SHAPE_NAME[r.side][r.prev_shape]}, "
              f"{r.open_cat}, {r.func}, заход {LETTERS[int(r.X)]}, "
              f"{'обновил' if r.upd else 'без обновления'}, {r['first']}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
