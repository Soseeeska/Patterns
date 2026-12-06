"""Инвалидации на минутках: те же события (по 30m, как правила), но стоп / цель и VWAP — по 1m.

Что даёт минутка по сравнению с 30m (scripts/invalidation_stats.py):
  * порядок «стоп или цель» виден точно (на 30m при обоих в одном баре ставилось 0.5); в одной минуте — стоп;
  * закрытие гэпа — с минуты после касания close вчера, а не с конца 30m-бара;
  * VWAP и σ — по минуткам (типичная цена × объём), а не по 13 барам.
«Нет нового экстремума» и обратная инвалидация от минуток не зависят (High / Low 30m = High / Low минуток).

Вход: файл минуток ESZ6 RTH `YYYYMMDD HHMMSS,o,h,l,c,v`, время Europe/Berlin (выгрузка автора, в git не кладётся),
по умолчанию data/ES_1m_RTH.csv. Сначала сверка: 30m из минуток против data/ES_30m_RTH.csv.
Запуск:  python -m scripts.invalidation_1m [путь к минуткам] [ES_X|ES]
Результат: output/<INSTR>_invalidation_1m_events.csv, output/<INSTR>_invalidation_1m_tables.md
(INSTR по умолчанию ES_X — 30m из тех же минуток, 2017-04+; вторым аргументом можно ES).
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from scripts.invalidation_stats import NAMES, SPLIT, build, md
from scripts.stage1_profiles import load_adjusted
from tpo.data import ROOT, load_bars, load_config

RTH_START, RTH_MIN = 510, 390          # 08:30 CT, 390 минут
OOS_END = pd.Timestamp("2020-12-16")     # до этой даты — только из минуток: выводы по 30m получены после неё


def load_1m(path) -> pd.DataFrame:
    m = pd.read_csv(path, header=None, names=["ts", "open", "high", "low", "close", "volume"])
    ts = pd.to_datetime(m.ts.astype(str), format="%Y%m%d %H%M%S")
    loc = ts.dt.tz_localize("Europe/Berlin", ambiguous="NaT", nonexistent="NaT").dt.tz_convert(
        "America/Chicago").dt.tz_localize(None)
    m = m[loc.notna()].copy()
    loc = loc[m.index]
    mins = loc.dt.hour * 60 + loc.dt.minute
    keep = (mins >= RTH_START) & (mins < RTH_START + RTH_MIN)
    m, loc, mins = m[keep].copy(), loc[keep], mins[keep]
    m["date"] = loc.dt.normalize()
    m["minute"] = (mins - RTH_START).astype(int)
    return m.drop_duplicates(["date", "minute"]).sort_values(["date", "minute"]).reset_index(drop=True)


def check_and_adjust(m: pd.DataFrame, instrument: str = "ES_X") -> tuple[dict, pd.DataFrame]:
    """Сверка 30m из минуток с 30m-рядом и сдвиг минуток на back-adjust дня. Возвращает {date: минутки} только
    для дней, где все 390 минут есть и 30m совпали, и таблицу сверки."""
    cfg = load_config(instrument=instrument)
    raw = load_bars(instrument, cfg)
    adj, *_ = load_adjusted(instrument, cfg)
    m = m.copy()
    m["period"] = m.minute // 30
    agg = m.groupby(["date", "period"]).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                                             close=("close", "last"), n=("minute", "size")).reset_index()
    j = agg.merge(raw[["date", "period", "open", "high", "low", "close"]], on=["date", "period"],
                  suffixes=("_1m", "_30m"))
    for c in ("open", "high", "low", "close"):
        j[f"ok_{c}"] = np.isclose(j[f"{c}_1m"], j[f"{c}_30m"], atol=1e-6)
    j["ok"] = j[["ok_open", "ok_high", "ok_low", "ok_close"]].all(axis=1)
    day_ok = j.groupby("date").agg(ok=("ok", "all"), bars=("ok", "size"), mins=("n", "sum"))
    good = day_ok[day_ok.ok & (day_ok.mins == RTH_MIN)].index
    off = (adj[adj.period == 0].set_index("date").open - raw[raw.period == 0].set_index("date").open)
    out = {}
    for d, g in m[m.date.isin(good)].groupby("date"):
        g = g.sort_values("minute").reset_index(drop=True)
        o = off.get(d, 0.0)
        for c in ("open", "high", "low", "close"):
            g[c] = g[c] + o
        out[d] = g
    return out, j


def main(path: str = str(ROOT / "data" / "ES_1m_RTH.csv"), instrument: str = "ES_X") -> None:
    """instrument — 30m-ряд, с которым сверяются минутки и по которому считаются профили: ES_X (30m из тех же
    минуток, 2017-04+; см. scripts/m1_to_30m.py) или ES (выгрузка 30m, 2020-12+)."""
    m = load_1m(path)
    m1, chk = check_and_adjust(m, instrument)
    print(f"Минутки: {m.date.nunique()} дней ({m.date.min():%Y-%m-%d} – {m.date.max():%Y-%m-%d}); "
          f"30m-баров сверено {len(chk)}, совпали {100 * chk.ok.mean():.1f}% "
          f"(open {100 * chk.ok_open.mean():.1f} / high {100 * chk.ok_high.mean():.1f} / "
          f"low {100 * chk.ok_low.mean():.1f} / close {100 * chk.ok_close.mean():.1f}); "
          f"дней в расчёт: {len(m1)}")
    if not m1:
        raise SystemExit("Нет дней, где минутки совпали с 30m: проверьте формат и часовой пояс файла.")
    ev, base, _ = build(instrument, m1)
    ndays = ev.date.nunique()
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    ev.to_csv(out / f"{instrument}_invalidation_1m_events.csv", index=False, float_format="%.3f")
    pct = lambda s: round(100 * s.dropna().astype(float).mean(), 1) if len(s.dropna()) else np.nan

    def row(f):
        pre, post = f[f.date < SPLIT], f[f.date >= SPLIT]
        oos, ins = f[f.date < OOS_END], f[f.date >= OOS_END]
        return {"n": len(f), "нет нового экстр. %": pct(~f.resumed), "база %": pct(1 - f.b_resumed),
                "стоп раньше, 1m %": pct(f.stop1m), "база стоп 1m %": pct(f.b_stop1m),
                "стоп раньше, 30m %": pct(f.stop), "стоп и цель в одной минуте %": pct(f.tie1m),
                "2.5 п. / 5 п.: стоп %": pct(f.stop2r), "база 2.5/5 %": pct(f.b_stop2r),
                "стоп 1m до 2025 / 2025+": f"{pct(pre.stop1m)} / {pct(post.stop1m)} ({len(pre)}/{len(post)})",
                "нет нового экстр. / база: 2017–2020 · 2020-12+": (
                    f"{pct(~oos.resumed)} / {pct(1 - oos.b_resumed)} ({len(oos)}) · "
                    f"{pct(~ins.resumed)} / {pct(1 - ins.b_resumed)} ({len(ins)})")}

    def tab(f, by, min_n=15):
        rows = []
        for key, g in f.groupby(by, sort=False):
            if len(g) >= min_n:
                key = key if isinstance(key, tuple) else (key,)
                rows.append({**dict(zip(by, key)), **row(g)})
        return pd.DataFrame(rows)

    ev["kind"] = pd.Categorical(ev.kind, list(NAMES), ordered=True)
    ev = ev.sort_values(["kind", "k"])
    c = ev[ev.k >= 2]
    parts = [f"# Инвалидации на минутках, ES: {ndays} дней с событиями (минутки есть в {len(m1)}), {len(ev)} событий (лонг + шорт)\n",
             f"R = 0.2 среднего диапазона 20 дней; база стопа — любой бар с тем же периодом и расстоянием до экстремума.\n",
             "## 1. Все типы (с C и позже)\n", md(tab(c, ["kind"], 1)),
             "\n## 2. По периоду события\n", md(tab(ev, ["kind", "kb"])),
             "\n## 3. VWAP по минуткам: до / после цели\n", md(tab(c[c.kind.isin(["vwap_mid", "vwap_half"])], ["kind", "sub"], 5)),
             "\n## 4. По итоговому типу дня (с C)\n", md(tab(c, ["kind", "post"]))]
    text = "\n".join(parts) + "\n"
    (out / f"{instrument}_invalidation_1m_tables.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
