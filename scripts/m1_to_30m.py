"""30m RTH-бары из минуток автора (ESZ6 1 min RTH) в формате data/ES_30m_RTH.csv.

Минутки начинаются раньше 30m-выгрузки (2017-04 против 2020-12): из них получается ряд длиннее. На общем отрезке
30m из минуток совпадают с data/ES_30m_RTH.csv до тика (проверка — scripts/invalidation_1m.py).
Неполные 30m-бары (меньше 30 минут) остаются как есть — так же, как в выгрузке платформы.

Запуск:  python -m scripts.m1_to_30m <файл минуток> [выход, по умолчанию data/ES_30m_RTH_from1m.csv]
"""
from __future__ import annotations

import sys

import pandas as pd

from scripts.invalidation_1m import RTH_START, load_1m
from tpo.data import ROOT


def main(path: str, out: str = str(ROOT / "data" / "ES_30m_RTH_from1m.csv")) -> None:
    m = load_1m(path)
    m["period"] = m.minute // 30
    b = m.groupby(["date", "period"]).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                                           close=("close", "last"), volume=("volume", "sum")).reset_index()
    ts = (b.date + pd.to_timedelta(RTH_START + 30 * b.period, unit="min")).dt.tz_localize(
        "America/Chicago").dt.tz_convert("Europe/Berlin")
    s = ts.dt.strftime("%Y%m%d %H%M%S")
    lines = [f"{t},{o:g},{h:g},{l:g},{c:g},{int(v)}" for t, o, h, l, c, v in
             zip(s, b.open, b.high, b.low, b.close, b.volume)]
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{len(lines)} баров, {b.date.nunique()} дней ({b.date.min():%Y-%m-%d} – {b.date.max():%Y-%m-%d}) → {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
