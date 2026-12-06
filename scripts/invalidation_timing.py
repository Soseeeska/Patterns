"""Время и потенциал трёх рабочих инвалидаций + картинки дней.

Для каждого события (ES_X, минутки, события с C; лонг-гипотеза → убеждение шорт, и зеркально):
  запаздывание — минут от экстремума старой стороны (High дня до события для лонг-гипотезы) до момента, когда
                 инвалидация известна (закрытие 30m-бара; у гэпа — минута касания);
  уже прошли   — пунктов от этого экстремума до цены события: столько цена прошла против старой стороны, пока
                 инвалидация формировалась;
  до цели      — пунктов до ближайшего уровня в сторону убеждения (VAH / POC / VAL / High / Low / close вчера, Low дня
                 до события, IB Low; не ближе 1 тика); нет уровня — «открытый ход»;
  цель взята   — уровень достигнут после события;
  ход после    — сколько пунктов цена прошла в сторону убеждения после события до конца RTH (максимум);
  ход до стопа — сколько прошла по убеждению, прежде чем уйти на 2.5 п. против.

Запуск:  python -m scripts.invalidation_timing <файл минуток>
Результат: output/ES_X_invalidation_timing.md, картинки output/inv_examples/*.png
"""
from __future__ import annotations

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.invalidation_1m import RTH_START, check_and_adjust, load_1m
from scripts.invalidation_stats import build, md
from scripts.regime_cd import RULE_DRIVE, RULE_OVERLAP, panel
from scripts.stage1_profiles import load_adjusted
from tpo.data import ROOT, load_config
from tpo.invalidation import LETTERS, new_side_mfe_1m

INSTR = "ES_X"
RULES = {"va_return_2": "Возврат в VA (2 close)", "va_return_1": "Возврат в VA (1 close)",
         "gap_fill": "Закрытие гэпа", "accept_vs_sup": "Принятие за экстремумом вчера"}
STOP = 2.5


def hhmm(minute: int) -> str:
    t = RTH_START + int(minute)
    return f"{t // 60:02d}:{t % 60:02d}"


def event_minute(e, mL, mH) -> int:
    """Минута, на которой инвалидация известна (включительно)."""
    if e.kind == "gap_fill":
        lo = e.k * 30
        arr = mL[lo:] if e.dir == "лонг" else -mH[lo:]
        lvl = e.price if e.dir == "лонг" else -e.price
        return lo + int(np.flatnonzero(arr <= lvl)[0])
    return (e.k + 1) * 30 - 1


def measure(ev: pd.DataFrame, m1: dict, daily: pd.DataFrame) -> pd.DataFrame:
    prev = daily.set_index("date").shift(1)
    ib = daily.set_index("date")[["ib_high", "ib_low"]]
    rows = []
    for e in ev.itertuples():
        g = m1[e.date]
        mH, mL = g.high.to_numpy(float), g.low.to_numpy(float)
        em = event_minute(e, mL, mH)
        y = prev.loc[e.date]
        lv = np.array([y.vah, y.poc, y.val, y.high, y.low, y.close])
        if e.dir == "лонг":       # убеждение шорт
            ext_m = int(np.argmax(mH[:em + 1]))
            ext = mH[ext_m]
            moved = ext - e.price
            cand = np.r_[lv, mL[:em + 1].min(), ib.loc[e.date, "ib_low"]]
            cand = cand[cand <= e.price - 0.25]
            tgt = cand.max() if len(cand) else np.nan
            after = mL[em + 1:]
            mfe = e.price - after.min() if len(after) else 0.0
            hit = bool(len(after) and not np.isnan(tgt) and after.min() <= tgt)
            c2 = lv[lv <= e.price - 1.0]
            t2 = c2.max() if len(c2) else np.nan
            hit2 = bool(len(after) and not np.isnan(t2) and after.min() <= t2)
            sH, sL, pr = mH, mL, e.price
        else:                      # убеждение лонг — зеркально
            ext_m = int(np.argmin(mL[:em + 1]))
            ext = mL[ext_m]
            moved = e.price - ext
            cand = np.r_[lv, mH[:em + 1].max(), ib.loc[e.date, "ib_high"]]
            cand = cand[cand >= e.price + 0.25]
            tgt = cand.min() if len(cand) else np.nan
            after = mH[em + 1:]
            mfe = after.max() - e.price if len(after) else 0.0
            hit = bool(len(after) and not np.isnan(tgt) and after.max() >= tgt)
            c2 = lv[lv >= e.price + 1.0]
            t2 = c2.min() if len(c2) else np.nan
            hit2 = bool(len(after) and not np.isnan(t2) and after.max() >= t2)
            sH, sL, pr = -mL, -mH, -e.price
        # ключевой уровень правила и первая минута после экстремума, когда цена его пересекла
        key = {"va_return_2": (y.vah, y.val), "va_return_1": (y.vah, y.val), "gap_fill": (y.close, y.close),
               "accept_vs_sup": (y.low, y.high)}[e.kind]
        kl = key[0] if e.dir == "лонг" else key[1]
        seg = mL[ext_m:em + 1] if e.dir == "лонг" else -mH[ext_m:em + 1]
        hit_k = np.flatnonzero(seg <= (kl if e.dir == "лонг" else -kl) - (0.25 if e.kind == "accept_vs_sup" else 0))
        key_m = ext_m + int(hit_k[0]) if len(hit_k) else em
        rows.append({"key_min": key_m, "confirm": em - key_m, "to_key": abs(ext - kl), "past_key": abs(e.price - kl),
                     "ev_min": em, "ext_min": ext_m, "lag": em - ext_m, "moved": moved, "ext": ext,
                     "target": tgt, "to_target": abs(e.price - tgt) if not np.isnan(tgt) else np.nan,
                     "target_hit": hit if not np.isnan(tgt) else np.nan, "mfe_after": mfe,
                     "level2": t2, "to_level2": abs(e.price - t2) if not np.isnan(t2) else np.nan,
                     "level2_hit": hit2 if not np.isnan(t2) else np.nan,
                     "mfe_stop": new_side_mfe_1m(sH, sL, em + 1, pr, STOP) if em + 1 < len(mH) else 0.0})
    new = pd.DataFrame(rows)
    return pd.concat([ev.reset_index(drop=True).drop(columns=[c for c in new.columns if c in ev.columns]), new], axis=1)


def q(s, p):
    s = pd.Series(s).dropna()
    return round(float(s.quantile(p)), 1) if len(s) else np.nan


def summary(g: pd.DataFrame) -> dict:
    pct = lambda s: round(100 * pd.Series(s).dropna().astype(float).mean(), 1)
    return {"n": len(g),
            "от экстремума до события, мин (медиана / 75%)": f"{q(g.lag, .5):.0f} / {q(g.lag, .75):.0f}",
            "из них подтверждение после касания уровня, мин": f"{q(g.confirm, .5):.0f} / {q(g.confirm, .75):.0f}",
            "от экстремума до уровня, п.": q(g.to_key, .5),
            "за уровнем к подтверждению, п.": q(g.past_key, .5),
            "уже прошли против, п. (медиана / 75%)": f"{q(g.moved, .5)} / {q(g.moved, .75)}",
            "до ближайшего уровня (с Low дня и IB), п.": q(g.to_target, .5),
            "до уровня вчера ≥ 1 п. дальше, п. (медиана / 25%)": f"{q(g.to_level2, .5)} / {q(g.to_level2, .25)}",
            "уровень вчера < 5 п. %": pct(g.to_level2 < 5),
            "уровней вчера по ходу нет %": pct(g.to_level2.isna()),
            "уровень вчера взят %": pct(g.level2_hit),
            "ход после, п. (медиана / 25%)": f"{q(g.mfe_after, .5)} / {q(g.mfe_after, .25)}",
            "ход после ≥ уже прошли %": pct(g.mfe_after >= g.moved),
            "ход до стопа 2.5 ≥ 5 п. %": pct(g.mfe_stop >= 5)}


def table(f, by, min_n=15):
    rows = []
    for key, g in f.groupby(by, sort=False, observed=True):
        if len(g) >= min_n:
            key = key if isinstance(key, tuple) else (key,)
            rows.append({**dict(zip(by, key)), **summary(g)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ картинки
def plot_event(e, raw: pd.DataFrame, off: float, y, ibh, ibl, path, note: str) -> None:
    """5m-свечи дня в ценах графика (без back-adjust), уровни вчера, IB, экстремум, момент инвалидации, цель."""
    g = raw.sort_values("minute")
    b = g.assign(b=g.minute // 5).groupby("b").agg(o=("open", "first"), h=("high", "max"), l=("low", "min"),
                                                   c=("close", "last"))
    fig, ax = plt.subplots(figsize=(14, 7.5))
    fig.subplots_adjust(left=0.06, right=0.86, top=0.90, bottom=0.21)
    x = b.index.to_numpy()
    up = b.c >= b.o
    ax.vlines(x, b.l, b.h, color="#555", lw=0.8)
    ax.bar(x[up], (b.c - b.o)[up], bottom=b.o[up], width=0.7, color="#3a9d5d", edgecolor="#2d7a48", lw=0.5)
    ax.bar(x[~up], (b.o - b.c)[~up], bottom=b.c[~up], width=0.7, color="#d0504a", edgecolor="#a83c37", lw=0.5)
    sh = lambda v: v - off
    levels = [("VAH вчера", y.vah, "#2f6db5", "-"), ("VAL вчера", y.val, "#2f6db5", "-"), ("POC вчера", y.poc, "#c0392b", "-"),
              ("High вчера", y.high, "#333", "--"), ("Low вчера", y.low, "#333", "--"), ("close вчера", y.close, "#8e44ad", ":")]
    lo_v, hi_v = b.l.min(), b.h.max()
    near = [sh(v) for _, v, _, _ in levels if b.l.min() - 15 <= sh(v) <= b.h.max() + 15]
    lo_v, hi_v = min([lo_v] + near), max([hi_v] + near)
    shown = []
    for name, v, col, ls in sorted(levels, key=lambda z: z[1]):
        vv = sh(v)
        if lo_v <= vv <= hi_v:
            ax.axhline(vv, color=col, ls=ls, lw=0.9, alpha=0.8)
            if shown and abs(shown[-1][0] - vv) < (hi_v - lo_v) * 0.025:
                shown[-1] = (shown[-1][0], shown[-1][1].split(" ")[0] + " / " + name, shown[-1][2])
            else:
                shown.append((vv, name, col))
    for vv, name, col in shown:
        ax.text(1.005, vv, f"{name} {vv:.2f}", color=col, fontsize=8, va="center",
                transform=ax.get_yaxis_transform(), clip_on=False)
    ax.hlines([sh(ibh), sh(ibl)], 12, 78, colors="#999", linestyles="dotted", lw=1)
    ax.text(12, sh(ibh), " IB High", fontsize=7, color="#777", va="bottom")
    ax.text(12, sh(ibl), " IB Low", fontsize=7, color="#777", va="top")
    for p in range(1, 13):
        ax.axvline(p * 6 - 0.5, color="#eee", lw=0.6, zorder=0)
    for p in range(13):
        ax.text(p * 6 + 2.5, 1.005, LETTERS[p], transform=ax.get_xaxis_transform(), ha="center", va="bottom",
                fontsize=8.5, color="#666")
    ex_x, ev_x = e.ext_min / 5, e.ev_min / 5
    ax.plot(e.key_min / 5, sh(e.price + (e.past_key if e.dir == "лонг" else -e.past_key)), marker="x", color="#7d3c98",
            ms=9, mew=2, zorder=6)
    ax.annotate(f"касание уровня {hhmm(e.key_min)}", (e.key_min / 5, sh(e.price + (e.past_key if e.dir == "лонг" else -e.past_key))),
                xytext=(-10, 10 if e.dir == "лонг" else -16), textcoords="offset points", fontsize=7.5, color="#7d3c98",
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.8))
    ax.axvspan(ex_x, ev_x + 0.5, color="#f5c242", alpha=0.18, zorder=0)
    ax.plot(ex_x, sh(e.ext), marker="v" if e.dir == "лонг" else "^", color="#e67e22", ms=11, zorder=5)
    ax.annotate(f"{'High' if e.dir == 'лонг' else 'Low'} дня до инвалидации {hhmm(e.ext_min)} "
                f"(сторона {'лонг' if e.dir == 'лонг' else 'шорт'}-гипотезы)", (ex_x, sh(e.ext)), xytext=(10, -4 if e.dir == "лонг" else 2),
                textcoords="offset points", fontsize=8, color="#b9650f", va="top" if e.dir == "лонг" else "bottom")
    ax.axvline(ev_x + 0.5, color="#c0392b", lw=1.6)
    ax.plot(ev_x + 0.5, sh(e.price), marker="o", color="#c0392b", ms=8, zorder=6)
    ax.annotate(f"инвалидация {hhmm(e.ev_min + 1)}", (ev_x + 0.5, sh(e.price)), xytext=(-8, 16 if e.dir == "лонг" else -16),
                textcoords="offset points", fontsize=9, color="#c0392b", fontweight="bold", ha="right",
                va="bottom" if e.dir == "лонг" else "top",
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
    if not np.isnan(e.level2):
        ax.hlines(sh(e.level2), ev_x + 0.5, 78, colors="#27ae60", lw=2.2, alpha=0.85)
        ax.text(77.5, sh(e.level2), f"цель: уровень вчера {sh(e.level2):.2f} ({e.to_level2:.1f} п.)", color="#1e8449",
                fontsize=8.5, ha="right", va="bottom" if e.dir == "шорт" else "top",
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))
    ticks = list(range(0, 79, 6))
    ax.set_xticks(ticks)
    ax.set_xticklabels([hhmm(t * 5) for t in ticks], fontsize=8)
    ax.set_xlim(-1, 79)
    pad = (hi_v - lo_v) * 0.06
    ax.set_ylim(lo_v - pad, hi_v + pad)
    ax.set_ylabel("цена (график, CT)")
    conv = "шорт" if e.dir == "лонг" else "лонг"
    hyp = "лонг" if e.dir == "лонг" else "шорт"
    ax.set_title(f"{e.date:%Y-%m-%d} · гипотеза {hyp} → {RULES[e.kind]} отменяет её в {hhmm(e.ev_min + 1)} → "
                 f"убеждение {conv} · {e.rule}", fontsize=11.5, loc="left",
                 pad=20)
    lvl2 = ("уровней вчера по ходу нет" if np.isnan(e.level2) else
            f"до уровня вчера {e.to_level2:.1f} п. — {'взят' if e.level2_hit else 'не взят'}")
    txt = (f"от экстремума гипотезы до инвалидации: {e.lag:.0f} мин, цена уже прошла против гипотезы {e.moved:.1f} п.\n"
           f"из них подтверждение после касания уровня: {e.confirm:.0f} мин, за уровнем {e.past_key:.1f} п.\n"
           f"ход после инвалидации: {e.mfe_after:.1f} п.; до стопа 2.5 п.: {e.mfe_stop:.1f} п.; {lvl2}\n"
           f"сторона гипотезы ({'лонг' if e.dir == 'лонг' else 'шорт'}): {'новый экстремум был — правило не сработало' if e.resumed else 'нового экстремума не было до конца дня'}\n{note}")
    fig.text(0.06, 0.015, txt, fontsize=9.5, va="bottom",
             bbox=dict(boxstyle="round", fc="#fafafa", ec="#ccc"))
    fig.text(0.62, 0.015, "гипотеза — сторона, которую правило отменяет; убеждение — сторона после\n"
             "▲/▼ экстремум дня со стороны гипотезы · × касание ключевого уровня\n● инвалидация гипотезы\n"
             "жёлтое — время от экстремума до инвалидации\nзелёная — следующий уровень вчера по ходу убеждения\nцены — график (без склейки роллов), CT",
             fontsize=8.5, va="bottom", color="#555")
    ax.grid(axis="y", color="#f0f0f0")
    fig.savefig(path, dpi=110)
    plt.close(fig)


def pick_examples(f: pd.DataFrame) -> list[tuple[int, str]]:
    """10 дней 2025–2026: по каждому правилу — сработало в тренд-похожий день, сработало в обычный, не сработало;
    плюс случай «цель слишком близко». Детерминированно: самые свежие подходящие."""
    r = f[(f.date >= "2025-01-01") & f.kind.isin(["va_return_2", "gap_fill", "accept_vs_sup"])]
    used, out = set(), []

    def take(mask, note):
        c = r[mask & ~r.date.isin(used)].sort_values("date", ascending=False)
        if len(c):
            i = c.index[0]
            used.add(c.loc[i, "date"])
            out.append((i, note))

    for kind in ("va_return_2", "gap_fill", "accept_vs_sup"):
        k = r.kind == kind
        take(k & (r.rule == "тренд по правилу к D") & ~r.resumed & (r.mfe_after >= 10), "пример: сработало, тренд-похожий день")
        take(k & (r.rule != "тренд по правилу к D") & ~r.resumed & (r.mfe_after >= 5), "пример: сработало, обычный день")
        take(k & r.resumed, "пример: НЕ сработало — старая сторона ожила")
    take((r.to_level2 < 3) & ~r.resumed, "пример: уровень вчера в момент инвалидации ближе 3 п.")
    return out


def main(path: str) -> None:
    raw = load_1m(path)
    m1, _ = check_and_adjust(raw, INSTR)
    cfg = load_config(instrument=INSTR)
    _, daily, *_ = load_adjusted(INSTR, cfg)
    daily = daily[~daily.short_day].sort_values("date").reset_index(drop=True)
    ev, _, _ = build(INSTR, m1)
    ev = ev[ev.kind.isin(list(RULES)) & (ev.k >= 2)].copy()
    p = panel(INSTR)
    D = p[p.k == 3].set_index("date")
    rule = (D.overlap <= RULE_OVERLAP) & (D.drive_rel > RULE_DRIVE)
    ev["rule"] = np.where(ev.k >= 3, np.where(rule.reindex(ev.date).fillna(False).to_numpy(),
                                              "тренд по правилу к D", "обычный день к D"), "событие в C")
    f = measure(ev, m1, daily)
    f["правило"] = pd.Categorical(f.kind.map(RULES), list(RULES.values()), ordered=True)
    f["убеждение"] = np.where(f.dir == "лонг", "шорт", "лонг")
    f["когда"] = f.kb
    out = ROOT / "output"
    (out / "inv_examples").mkdir(parents=True, exist_ok=True)
    f.to_csv(out / f"{INSTR}_invalidation_timing.csv", index=False, float_format="%.3f")
    parts = [f"# Время и потенциал инвалидаций, {INSTR}: {len(f)} событий (с C)\n",
             "## 1. Итог\n", md(table(f, ["правило"])),
             "\n## 2. По периоду события\n", md(table(f, ["правило", "когда"])),
             "\n## 3. По классу дня\n", md(table(f, ["правило", "rule"])),
             "\n## 4. По направлению убеждения\n", md(table(f, ["правило", "убеждение"]))]
    # картинки
    raw_d = {d: g for d, g in raw.groupby("date")}
    dl = daily.set_index("date")
    prev = dl.shift(1)
    lines = []
    for n, (i, note) in enumerate(pick_examples(f), 1):
        e = f.loc[i]
        off = m1[e.date].open.iloc[0] - raw_d[e.date].sort_values("minute").open.iloc[0]
        name = f"{n:02d}_{e.date:%Y-%m-%d}_{e.kind}.png"
        plot_event(e, raw_d[e.date], off, prev.loc[e.date], dl.loc[e.date, "ib_high"], dl.loc[e.date, "ib_low"],
                   out / "inv_examples" / name, note)
        lines.append(f"- {name}: {note}; от экстремума {e.lag:.0f} мин (подтверждение {e.confirm:.0f}), прошли "
                     f"{e.moved:.1f} п., до уровня вчера {e.to_level2:.1f} п., ход после {e.mfe_after:.1f} п.")
    parts += ["\n## 5. Картинки (output/inv_examples)\n", "\n".join(lines)]
    text = "\n".join(parts) + "\n"
    (out / f"{INSTR}_invalidation_timing.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
