"""Проверочная картинка: 30m-свечи ES и уровни из EsReplay (как их нарисует студия).

    ./build.sh --check
    python motivewave/check_plot.py [сессий_на_картинке] [--covered]

Как в студии по умолчанию, рисуются только голые уровни; --covered — ещё и перекрытые до точки перекрытия.
Пишет motivewave/build/es_replay/check.png.
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent
COLORS = {"tVAH": "#1e90ff", "tVAL": "#1e90ff", "tPOC": "#ff8c00"}


def main(n_sessions: int = 20, show_covered: bool = False) -> None:
    bars = pd.read_csv(ROOT.parent / "data/ES_30m_RTH.csv", header=None,
                       names=["ts", "o", "h", "l", "c", "v"])
    bars["date"] = bars.ts.str[:8]
    dates = sorted(bars.date.unique())[-n_sessions:]
    bars = bars[bars.date.isin(dates)].reset_index(drop=True)
    bars["t"] = pd.to_datetime(bars.ts, format="%Y%m%d %H%M%S")
    x_of = {t: i for i, t in enumerate(bars.t)}            # начало бара -> x
    end_x = {t + pd.Timedelta(minutes=30): i + 1 for t, i in x_of.items()}  # конец бара -> x

    lv = pd.read_csv(ROOT / "build/es_replay/levels.csv", dtype={"session": str, "covered_session": str})
    lv["draw_from"] = pd.to_datetime(lv.draw_from)
    lv["covered_at"] = pd.to_datetime(lv.covered_at)

    fig, ax = plt.subplots(figsize=(18, 8), dpi=110)
    for i, b in bars.iterrows():
        col = "#2e8b57" if b.c >= b.o else "#c0392b"
        ax.vlines(i + 0.5, b.l, b.h, color=col, lw=0.8)
        ax.vlines(i + 0.5, min(b.o, b.c), max(b.o, b.c), color=col, lw=3)
    for d, g in bars.groupby("date"):
        ax.axvline(g.index[0], color="#999", lw=0.5, ls=":")
        ax.text(g.index[0] + 0.3, bars.h.max(), f"{d[6:]}.{d[4:6]}", fontsize=7, color="#666", va="top")

    n = len(bars)
    lo, hi = bars.l.min(), bars.h.max()
    for _, r in lv.iterrows():
        if not show_covered and not pd.isna(r.covered_at):
            continue
        if not (lo - 5 <= r.price <= hi + 5):
            continue
        x0 = end_x.get(r.draw_from, 0 if r.draw_from < bars.t.iloc[0] else None)
        if x0 is None:
            continue
        x1 = n if pd.isna(r.covered_at) else end_x.get(r.covered_at)
        if x1 is None or x1 <= 0:
            continue
        ax.hlines(r.price, x0, x1, color=COLORS[r.type], lw=1.0, alpha=0.55)
        if pd.isna(r.covered_at):
            sp = f" sp{r.sp_passes}" if r.sp_passes else ""
            ax.text(n + 0.3, r.price, f"{r.type} {r.session[6:]}.{r.session[4:6]}{sp}",
                    fontsize=6.5, color=COLORS[r.type], va="center")
    ax.set_xlim(0, n + 9)
    ax.set_ylim(lo - 5, hi + 5)
    ax.set_xticks([])
    ax.set_title("ES 30m RTH: голые tVAH / tVAL / tPOC, переживающие single prints "
                 + ("(линия кончается на 2-м принте в одной сессии)" if show_covered
                    else "(перекрытые 2 принтами в одной сессии не рисуются)"),
                 fontsize=10)
    ax.grid(axis="y", lw=0.3, alpha=0.4)
    out = ROOT / "build/es_replay/check.png"
    fig.tight_layout()
    fig.savefig(out)
    print(out)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--covered"]
    main(int(args[0]) if args else 20, "--covered" in sys.argv[1:])
