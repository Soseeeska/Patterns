"""Три рабочие инвалидации как контекст однонаправленного убеждения на день.

Инвалидация лонг-гипотезы = убеждение «шорт до конца дня» (и зеркально). Для каждого события (ряд ES_X, 2017–2026,
минутки автора) — что потом делает день:
  старая сторона мертва — нет нового экстремума дня в сторону отменённой гипотезы;
  новая сторона расширяется — новый экстремум дня в сторону убеждения;
  close дня по убеждению — день закрылся дальше цены события в сторону убеждения;
  сделка по убеждению (минутки, вход по цене события) — стоп 2.5 п., цель 2.5 п. (1:1, безубыток 50%) или 5 п.
  (1:2, безубыток 33.3%); стоп и цель в одной минуте — стоп;
  ход по убеждению до стопа — сколько пунктов цена прошла в сторону убеждения, прежде чем уйти на 2.5 п. против.
База — любой бар любого дня того же направления с тем же периодом и теми же расстояниями до High и Low дня
(в долях среднего диапазона): то, что было бы без сигнала.

Запуск:  python -m scripts.conviction_view <файл минуток> [ES_X]
Результат: output/<INSTR>_conviction.md, output/<INSTR>_conviction_events.csv
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from scripts.invalidation_1m import check_and_adjust, load_1m
from scripts.invalidation_stats import DIST_BINS, build, md
from scripts.regime_cd import RULE_DRIVE, RULE_OVERLAP, panel
from tpo.data import ROOT

RULES = {"va_return_2": "Возврат в VA (2 close)", "gap_fill": "Закрытие гэпа",
         "accept_vs_sup": "Принятие за экстремумом вчера"}
OOS_END = pd.Timestamp("2020-12-16")
METRICS = [("old_dead", "старая сторона мертва"), ("extended", "новая сторона расширяется"),
           ("close_by", "close дня по убеждению"), ("ns_1r", "2.5/2.5 по убеждению: цель"),
           ("ns_2r", "2.5/5 по убеждению: цель")]
LOC = {  # место открытия в системе «убеждение шорт» (лонг — зеркально)
    "внутри VA вчера": "open внутри VA",
    "вне VA в диапазоне, по гипотезе": "open над VA (в диапазоне)",
    "вне диапазона, по гипотезе": "open над High",
    "вне VA в диапазоне, против": "open под VA (в диапазоне)",
    "вне диапазона, против": "open под Low",
}


def pct(s):
    s = pd.Series(s).dropna().astype(float)
    return round(100 * s.mean(), 1) if len(s) else np.nan


def summary(g: pd.DataFrame) -> dict:
    out = {"n": len(g)}
    for col, name in METRICS:
        out[name] = f"{pct(g[col])} / {pct(g['b_' + col])}"
    out["ход до стопа 2.5, медиана п."] = f"{g.ns_mfe.median():.1f} / {g.b_ns_mfe.median():.1f}"
    out["ход ≥ 5 п. до стопа %"] = f"{pct(g.ns_mfe >= 5)} / {pct(g.b_mfe5)}"
    return out


def table(ev: pd.DataFrame, by: list[str], min_n: int = 20) -> pd.DataFrame:
    rows = []
    for key, g in ev.groupby(by, sort=False, observed=True):
        if len(g) < min_n:
            continue
        key = key if isinstance(key, tuple) else (key,)
        rows.append({**dict(zip(by, key)), **summary(g)})
    return pd.DataFrame(rows)


def main(path: str, instrument: str = "ES_X") -> None:
    m1, _ = check_and_adjust(load_1m(path), instrument)
    ev, base, _ = build(instrument, m1)
    ev = ev[ev.kind.isin(list(RULES)) & (ev.k >= 2)].copy()
    base = base[base.k >= 2].copy()
    for f in (ev, base):
        f["old_dead"] = ~f.resumed.astype(bool)
        f["mfe5"] = np.where(f.ns_mfe.isna(), np.nan, (f.ns_mfe >= 5).astype(float))
        f["db2"] = pd.cut(f.dist2, DIST_BINS, labels=False)
    ev["close_by"] = ev.close_beyond
    base["close_by"] = base.close_beyond
    ev["sign"] = np.where(ev.dir == "лонг", 1, -1)
    keys = ["sign", "k", "db", "db2"]
    cols = ["old_dead", "extended", "close_by", "ns_1r", "ns_2r", "mfe5"]
    bt = base.groupby(keys)[cols].mean()
    m = bt.reindex(pd.MultiIndex.from_frame(ev[keys])).to_numpy()
    for i, c in enumerate(cols):
        ev["b_" + c] = m[:, i]
    med = base.groupby(keys).ns_mfe.median()
    ev["b_ns_mfe"] = med.reindex(pd.MultiIndex.from_frame(ev[keys])).to_numpy()

    p = panel(instrument)
    D = p[p.k == 3].set_index("date")
    rule = (D.overlap <= RULE_OVERLAP) & (D.drive_rel > RULE_DRIVE)
    ev["rule"] = np.where(ev.k >= 3, np.where(rule.reindex(ev.date).fillna(False).to_numpy(),
                                              "тренд по правилу", "нет"), "событие в C")
    ev["rule_name"] = ev.kind.map(RULES)
    ev["убеждение"] = np.where(ev.dir == "лонг", "шорт", "лонг")
    ev["выборка"] = np.where(ev.date < OOS_END, "2017–2020 (вне выборки)", "2020-12 – 2026")
    ev["open"] = ev.open_loc.map(LOC)
    ev["когда"] = ev.kb
    ev.to_csv(ROOT / "output" / f"{instrument}_conviction_events.csv", index=False, float_format="%.3f")

    order = list(RULES.values())
    ev["rule_name"] = pd.Categorical(ev.rule_name, order, ordered=True)
    ev = ev.sort_values(["rule_name", "date"])
    parts = [f"# Три инвалидации как убеждение на день, {instrument}: {len(ev)} событий (с C)\n",
             "Ячейки: событие / база (%). Сделки по убеждению — вход по цене события, стоп 2.5 п.\n",
             "## 1. Итог\n", md(table(ev, ["rule_name"])),
             "\n## 2. По направлению убеждения\n", md(table(ev, ["rule_name", "убеждение"])),
             "\n## 3. По месту открытия (для убеждения шорт; лонг — зеркально)\n",
             md(table(ev, ["rule_name", "open"], 15)),
             "\n## 4. По выборке\n", md(table(ev, ["rule_name", "выборка"])),
             "\n## 5. По периоду события\n", md(table(ev, ["rule_name", "когда"], 15)),
             "\n## 6. Правило к D (события с D)\n", md(table(ev[ev.k >= 3], ["rule_name", "rule"], 15)),
             "\n## 6a. Правило к D × выборка\n", md(table(ev[ev.k >= 3], ["rule_name", "rule", "выборка"], 15)),
             "\n## 6b. Правило к D × направление\n", md(table(ev[ev.k >= 3], ["rule_name", "rule", "убеждение"], 15)),
             "\n## 7. Подтипы\n", md(table(ev[ev["sub"].fillna("") != ""], ["rule_name", "sub"], 15)),
             "\n## 8. Направление × выборка\n", md(table(ev, ["rule_name", "убеждение", "выборка"], 15))]
    text = "\n".join(parts) + "\n"
    (ROOT / "output" / f"{instrument}_conviction.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
