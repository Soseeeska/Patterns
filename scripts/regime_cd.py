"""Баланс или односторонний день — признак к концу C / D, и что он даёт инвалидациям.

Панель: полный RTH-день × момент (конец C, конец D), ряд ES_X (30m из минуток, 2017-04 – 2026-12). Признаки —
tpo/regime.py (только бары до конца периода и вчерашний день). Цель — итоговый тип дня: баланс (Normal / Non-trend /
Neutral) против одностороннего (Normal Variation / Double Distribution / Trend).
Модели: логистическая регрессия и бустинг; каждый год предсказывается моделью, обученной на остальных годах
(вне выборки для каждого дня). Отдельно — дерево глубины 2–3, обученное до 2023, проверка 2023+ (читаемые правила).
Потом инвалидации (scripts/invalidation_stats.build) делятся по P(баланс) к моменту события: событие в C — прогноз
на конец C, позже — на конец D; база — бары того же класса дней с тем же периодом и расстоянием до экстремума.

Запуск:  python -m scripts.regime_cd [ES_X] [файл минуток — для раздела 8: сделка 2.5 п. по минуткам]
Результат: output/<INSTR>_regime_cd.csv (прогнозы), output/<INSTR>_regime_cd.md
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier, export_text

from scripts.invalidation_stats import DIST_BINS, NAMES as INV_NAMES, build, md
from scripts.stage1_profiles import load_adjusted
from tpo.data import ROOT, load_config
from tpo.day_type import classify_days
from tpo.regime import BALANCE, NAMES, features

TEST_FROM = pd.Timestamp("2023-01-01")
PER = {2: "C", 3: "D"}
RULE_OVERLAP, RULE_DRIVE = 0.69, 0.22      # из дерева D глубины 2, обученного до 2023


def panel(instrument: str) -> pd.DataFrame:
    cfg = load_config(instrument=instrument)
    bars, daily, prof, _, tick = load_adjusted(instrument, cfg)
    d = classify_days(daily, prof, cfg, tick)
    d = d[~d.short_day].sort_values("date").reset_index(drop=True)
    d["avg_rng"] = (d.high - d.low).rolling(20, min_periods=10).mean().shift(1)
    d["avg_ib"] = (d.ib_high - d.ib_low).rolling(20, min_periods=10).mean().shift(1)
    per = {k: g.sort_values("period") for k, g in bars.groupby("date")}
    cumv = pd.DataFrame({k: per[x].volume.to_numpy()[:4].cumsum() for k, x in enumerate(d.date)}).T
    avg_v = cumv.rolling(20, min_periods=10).mean().shift(1)
    rows = []
    for i in range(1, len(d)):
        t, y = d.iloc[i], d.iloc[i - 1]
        if np.isnan(t.avg_rng):
            continue
        g = per[t.date]
        O, H, L, C, V = (float(g.open.iloc[0]), *(g[c].to_numpy(float) for c in ("high", "low", "close", "volume")))
        for k in (2, 3):
            f = features(O, H, L, C, V, k, y, t.avg_rng, t.avg_ib, avg_v.iloc[i, k], tick,
                         cfg["day_type"]["min_extension_share_of_ib"])
            rows.append({"date": t.date, "k": k, "day_type": t.day_type, "re_direction": t.re_direction,
                         "balance": int(t.day_type in BALANCE),
                         "prev_balance": int(y.day_type in BALANCE), **f})
    return pd.DataFrame(rows)


FEATS = list(NAMES) + ["prev_balance"]


def models():
    return {"логрегрессия": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.5)),
            "бустинг": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                                      min_samples_leaf=40)}


def oof(p: pd.DataFrame, k: int) -> pd.DataFrame:
    s = p[p.k == k].reset_index(drop=True)
    X, y, yr = s[FEATS].fillna(s[FEATS].median()), s.balance, s.date.dt.year
    out = pd.DataFrame({"date": s.date, "k": k, "balance": y})
    for name, m in models().items():
        pr = np.full(len(s), np.nan)
        for year in sorted(yr.unique()):
            tr, te = yr != year, yr == year
            pr[te] = m.fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
        out[name] = pr
    out["p_bal"] = out[["логрегрессия", "бустинг"]].mean(axis=1)
    return out


def pct(x):
    return round(100 * float(np.mean(x)), 1) if len(x) else np.nan


def main(instrument: str = "ES_X", m1_path: str | None = None) -> None:
    """m1_path — файл минуток автора: тогда в разделе 7 ещё сделка 2.5 п. со стопом / целью по минуткам."""
    p = panel(instrument)
    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    tr_m, te_m = p.date < TEST_FROM, p.date >= TEST_FROM
    parts = [f"# Баланс или односторонний день к C / D, {instrument}: {p.date.nunique()} дней "
             f"({p.date.min():%Y-%m-%d} – {p.date.max():%Y-%m-%d}), балансов {pct(p[p.k == 2].balance)}%\n"]

    # 1. по одному признаку
    rows = []
    for k in (2, 3):
        s = p[p.k == k]
        for f in FEATS:
            x = s[f].fillna(s[f].median())
            a_tr = roc_auc_score(s.balance[tr_m[s.index]], x[tr_m[s.index]])
            a_te = roc_auc_score(s.balance[te_m[s.index]], x[te_m[s.index]])
            rows.append({"момент": PER[k], "признак": NAMES.get(f, "вчера баланс"), "f": f,
                         "AUC до 2023": round(a_tr, 3), "AUC 2023+": round(a_te, 3),
                         "сила": round(abs(a_te - 0.5) + abs(a_tr - 0.5), 3),
                         "знак": "↑ баланс" if a_tr > 0.5 else "↓ баланс"})
    uni = pd.DataFrame(rows).sort_values(["момент", "сила"], ascending=[True, False])
    parts += ["## 1. Признаки по одному (AUC для «баланс»; 0.5 — ничего)\n",
              md(uni.drop(columns=["f", "сила"]).groupby("момент").head(12))]

    # 2. доля балансов по квинтилям лучших признаков
    parts.append("\n## 2. Доля балансов по квинтилям (D; до 2023 / 2023+)\n")
    sD = p[p.k == 3]
    top = uni[uni["момент"] == "D"].f.head(6).tolist()
    for f in top:
        x = sD[f]
        if x.nunique() <= 3:
            q = x
        else:
            q = pd.qcut(x.rank(method="first"), 5, labels=False)
        t = pd.Series({qq: f"{pct(g.balance[g.date < TEST_FROM])} / {pct(g.balance[g.date >= TEST_FROM])} "
                           f"[{x[g.index].min():.2f}–{x[g.index].max():.2f}]"
                       for qq, g in sD.groupby(q.rename("_q").to_numpy())})
        parts.append(f"- **{NAMES.get(f, f)}**: " + " · ".join(t.tolist()))

    # 3. модели вне выборки
    preds = pd.concat([oof(p, 2), oof(p, 3)], ignore_index=True)
    preds.to_csv(out_dir / f"{instrument}_regime_cd.csv", index=False, float_format="%.4f")
    rows = []
    for k in (2, 3):
        s = preds[preds.k == k]
        for col in ("логрегрессия", "бустинг", "p_bal"):
            rows.append({"момент": PER[k], "модель": col if col != "p_bal" else "среднее",
                         "AUC все годы": round(roc_auc_score(s.balance, s[col]), 3),
                         "AUC 2023+": round(roc_auc_score(s.balance[s.date >= TEST_FROM],
                                                          s[col][s.date >= TEST_FROM]), 3)})
    parts += ["\n## 3. Модели (каждый год — модель без него)\n", md(pd.DataFrame(rows))]
    rows = []
    for k in (2, 3):
        s = preds[preds.k == k]
        b = pd.cut(s.p_bal, [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 1.0])
        for iv, g in s.groupby(b, observed=True):
            rows.append({"момент": PER[k], "P(баланс)": str(iv), "дней": len(g),
                         "балансов факт %": pct(g.balance), "до 2023 %": pct(g.balance[g.date < TEST_FROM]),
                         "2023+ %": pct(g.balance[g.date >= TEST_FROM])})
    parts += ["\n## 4. Калибровка: обещано → сбылось\n", md(pd.DataFrame(rows))]

    # 5. дерево — читаемые правила
    for k in (2, 3):
        s = p[p.k == k]
        tr, te = s[s.date < TEST_FROM], s[s.date >= TEST_FROM]
        for depth in (2, 3):
            tree = DecisionTreeClassifier(max_depth=depth, min_samples_leaf=60, random_state=0)
            tree.fit(tr[FEATS].fillna(tr[FEATS].median()), tr.balance)
            a = roc_auc_score(te.balance, tree.predict_proba(te[FEATS].fillna(tr[FEATS].median()))[:, 1])
            leaf_tr = tree.apply(tr[FEATS].fillna(tr[FEATS].median()))
            leaf_te = tree.apply(te[FEATS].fillna(tr[FEATS].median()))
            txt = export_text(tree, feature_names=FEATS, decimals=2, show_weights=False)
            lv = [f"лист {lf}: до 2023 {pct(tr.balance[leaf_tr == lf])}% ({(leaf_tr == lf).sum()}), "
                  f"2023+ {pct(te.balance[leaf_te == lf])}% ({(leaf_te == lf).sum()})"
                  for lf in sorted(set(leaf_tr))]
            parts += [f"\n## 5. Дерево {PER[k]}, глубина {depth}: AUC 2023+ {a:.3f}\n", "```", txt.strip(),
                      "```", "\n".join("- " + x for x in lv)]

    # 6. инвалидации по P(баланс)
    m1 = None
    if m1_path:
        from scripts.invalidation_1m import check_and_adjust, load_1m
        m1, _chk = check_and_adjust(load_1m(m1_path), instrument)
    ev, base, _ = build(instrument, m1)
    pk = preds.set_index(["date", "k"]).p_bal
    th = preds[preds.k == 3].p_bal.quantile([1 / 3, 2 / 3]).to_numpy()

    def cls(dates, ks):
        kk = np.where(np.asarray(ks) >= 3, 3, 2)
        v = pk.reindex(pd.MultiIndex.from_arrays([pd.to_datetime(dates), kk])).to_numpy()
        return np.select([v < th[0], v < th[1], v >= th[1]], ["тренд-похожий", "средний", "баланс-похожий"], "")

    ev = ev[ev.k >= 2].copy()
    base = base[base.k >= 2].copy()
    ev["cls"], base["cls"] = cls(ev.date, ev.k), cls(base.date, base.k)
    ev, base = ev[ev.cls != ""], base[base.cls != ""]
    bt = base.groupby(["cls", "k", "db"])[["resumed", "stop"]].mean()
    m = bt.reindex(pd.MultiIndex.from_arrays([ev.cls, ev.k, ev.db])).to_numpy()
    ev["cb_resumed"], ev["cb_stop"] = m[:, 0], m[:, 1]
    rows = []
    order = ["тренд-похожий", "средний", "баланс-похожий"]
    for kind in INV_NAMES:
        for c in order:
            g = ev[(ev.kind == kind) & (ev.cls == c)]
            if len(g) < 15:
                continue
            rows.append({"инвалидация": kind, "класс дня к C/D": c, "n": len(g),
                         "нет нового экстр. %": pct(~g.resumed), "база класса %": pct(1 - g.cb_resumed),
                         "база общая %": pct(1 - g.b_resumed), "стоп раньше %": pct(g.stop.dropna()),
                         "база стоп класса %": pct(g.cb_stop.dropna()),
                         "до 2023 / 2023+": f"{pct(~g.resumed[g.date < TEST_FROM])} / "
                                            f"{pct(~g.resumed[g.date >= TEST_FROM])}",
                         "стоп до 2023 / 2023+": f"{pct(g.stop[g.date < TEST_FROM].dropna())} / "
                                                 f"{pct(g.stop[g.date >= TEST_FROM].dropna())}"})
    parts += [f"\n## 6. Инвалидации (с C) по классу дня: P(баланс) к D, терцили {th[0]:.2f} / {th[1]:.2f}\n",
              md(pd.DataFrame(rows))]
    # 7. простое правило к концу D: периоды уходят в новые цены и цена ушла от open
    pD = p[p.k == 3].set_index("date")
    rule = (pD.overlap <= RULE_OVERLAP) & (pD.drive_rel > RULE_DRIVE)
    parts.append(f"\n## 7. Правило к D: перекрытие ≤ {RULE_OVERLAP} и |close D − open| > {RULE_DRIVE} среднего диапазона\n")
    parts.append(f"- дней по правилу: {pct(rule)}%; балансов среди них {pct(pD.balance[rule & (pD.index < TEST_FROM)])}% "
                 f"до 2023 / {pct(pD.balance[rule & (pD.index >= TEST_FROM)])}% 2023+; "
                 f"остальные дни — {pct(pD.balance[~rule & (pD.index < TEST_FROM)])}% / "
                 f"{pct(pD.balance[~rule & (pD.index >= TEST_FROM)])}%")
    tc = pD.day_type[rule].value_counts(normalize=True).mul(100).round(1)
    parts.append("- типы дней по правилу: " + ", ".join(f"{a} {b}%" for a, b in tc.items()))
    e3, b3 = ev[ev.k >= 3].copy(), base[base.k >= 3].copy()
    e3["r"] = rule.reindex(e3.date).to_numpy()
    b3["r"] = rule.reindex(b3.date).to_numpy()
    cols = ["resumed", "stop", "stop1r", "stop2r"]
    bt = b3.groupby(["r", "k", "db"])[cols].mean()
    m = bt.reindex(pd.MultiIndex.from_arrays([e3.r, e3.k, e3.db])).to_numpy()
    for i, c in enumerate(cols):
        e3["rb_" + c] = m[:, i]
    m1_rows = []
    rows = []
    for kind in INV_NAMES:
        for r_, lab in ((True, "тренд по правилу"), (False, "нет")):
            g = e3[(e3.kind == kind) & (e3.r == r_)]
            if len(g) < 15:
                continue
            rows.append({"инвалидация": kind, "к D": lab, "n": len(g), "нет нового экстр. %": pct(~g.resumed),
                         "база %": pct(1 - g.rb_resumed), "стоп раньше %": pct(g.stop.dropna()),
                         "база стоп %": pct(g.rb_stop.dropna()),
                         "нет нового до 2023 / 2023+": f"{pct(~g.resumed[g.date < TEST_FROM])} / "
                                                       f"{pct(~g.resumed[g.date >= TEST_FROM])}",
                         "стоп до 2023 / 2023+": f"{pct(g.stop[g.date < TEST_FROM].dropna())} / "
                                                 f"{pct(g.stop[g.date >= TEST_FROM].dropna())}"})
            if m1 is not None:
                a, b_ = g[g.date < TEST_FROM], g[g.date >= TEST_FROM]
                m1_rows.append({"инвалидация": kind, "к D": lab, "n": len(g),
                                "2.5 / 2.5: стоп %": pct(g.stop1r.dropna()), "база %": pct(g.rb_stop1r.dropna()),
                                "до 2023 / 2023+": f"{pct(a.stop1r.dropna())} / {pct(b_.stop1r.dropna())}",
                                "2.5 / 5: стоп %": pct(g.stop2r.dropna()), "база % ": pct(g.rb_stop2r.dropna()),
                                "до 2023 / 2023+ ": f"{pct(a.stop2r.dropna())} / {pct(b_.stop2r.dropna())}",
                                "не решилось %": pct(g.stop1r.isna())})
    parts += ["\nИнвалидации с D и позже; база — бары дней того же класса с тем же периодом и расстоянием:\n",
              md(pd.DataFrame(rows))]
    if m1_rows:
        allr = e3.groupby("r")[["stop1r", "rb_stop1r", "stop2r", "rb_stop2r"]].mean().mul(100).round(1)
        parts += ["\n## 8. Минутки: сделка в старую сторону от точки инвалидации, стоп 2.5 п. (с D)\n",
                  "Цель 2.5 п. (1:1, безубыток при 50% стопов) или 5 п. (1:2, безубыток при 66.7%). Стоп и цель в одной "
                  "минуте — стоп. База — любой бар дней того же класса с тем же периодом и расстоянием до экстремума.\n",
                  md(pd.DataFrame(m1_rows)),
                  "\nВсе типы вместе (тренд по правилу / нет): " + "; ".join(
                      f"{'тренд' if r_ else 'нет'}: 1:1 {allr.loc[r_, 'stop1r']} / база {allr.loc[r_, 'rb_stop1r']}, "
                      f"1:2 {allr.loc[r_, 'stop2r']} / база {allr.loc[r_, 'rb_stop2r']}" for r_ in allr.index)]
    text = "\n".join(parts) + "\n"
    (out_dir / f"{instrument}_regime_cd.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
