"""Инвалидации внутридневной гипотезы по 30m RTH-барам.

Все детекторы написаны для гипотезы «лонг» (dir = +1). Шорт считается теми же
функциями на зеркальном дне: цены умножаются на −1, High ↔ Low, VAH ↔ VAL
(`mirror_day`). Событие — момент, когда гипотеза отменена: индекс бара k
(инвалидация известна на закрытии бара k), цена события и линия «обратной
инвалидации» (за ней — 2 close подряд, и гипотеза снова жива).

Типы (гипотеза лонг; шорт — зеркально):
  va_return_2   open выше VAH вчера; 2 close подряд внутри VA вчера («вернулась и задержалась»)
  va_return_1   то же, но хватает одного close внутри VA (вариант для сравнения)
  otd           open ≤ High вчера; в A–C цена прошила High вчера и в A–C же close ниже open
  otd_late      прошив в A–C, close ниже open — позже C
  ib_fail_*     close за IB High (пробой, с C), потом первый close внутри IB:
                shallow — глубина < 25% IB, d25 — первый close с глубиной ≥ 25%, d50 — ≥ 50%
  gap_fill      гэп вверх ≥ gap_min от close вчера; цена коснулась close вчера
  reject        после close выше High вчера следующий close снова ниже High (отторжение вместо принятия)
  accept_undo   2 close подряд выше High вчера (принятие), потом close ниже High — принятие отменено
  accept_vs_sup open ≥ Low вчера, 2 close подряд ниже Low вчера: ждали отторжения от Low (лонг), рынок принял цену
  vwap_mid / vwap_half
                open между VAH и High вчера (цель по контексту — High вчера), цена закрылась выше VWAP;
                потом close ниже VWAP (флип мида) / ниже VWAP − 0.5σ (флип противоположной 0.5)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

LETTERS = "ABCDEFGHIJKLM"


@dataclass
class Day:
    O: float
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray
    vw: np.ndarray | None = None    # VWAP и σ на закрытии каждого 30m-бара, если посчитаны по минуткам
    sd: np.ndarray | None = None
    mH: np.ndarray | None = None    # минутки дня (High / Low), минута i — в 30m-баре i // 30
    mL: np.ndarray | None = None


@dataclass
class Prev:
    high: float
    low: float
    vah: float
    val: float
    poc: float
    close: float


@dataclass
class Event:
    kind: str
    k: int                      # бар, на закрытии которого гипотеза отменена
    price: float                # цена события (close бара k или уровень касания)
    reverse: np.ndarray         # линия обратной инвалидации по барам (2 close подряд выше неё)
    sub: str = ""               # подтип
    target: float = np.nan      # противоположная цель (для va_return — другой край VA)
    extra: dict = field(default_factory=dict)


def mirror_day(d: Day, p: Prev) -> tuple[Day, Prev]:
    neg = lambda x: None if x is None else -x
    return (Day(-d.O, -d.L, -d.H, -d.C, d.V, neg(d.vw), d.sd, neg(d.mL), neg(d.mH)),
            Prev(-p.low, -p.high, -p.val, -p.vah, -p.poc, -p.close))


def vwap_bands(d: Day) -> tuple[np.ndarray, np.ndarray]:
    """VWAP и σ на закрытии каждого 30m-бара: из минуток, если есть (d.vw), иначе грубо по 30m-барам."""
    if d.vw is not None:
        return d.vw, d.sd
    tp = (d.H + d.L + d.C) / 3
    v = np.maximum(d.V.astype(float), 1.0)
    cv = np.cumsum(v)
    vw = np.cumsum(tp * v) / cv
    var = np.cumsum(v * tp ** 2) / cv - vw ** 2
    return vw, np.sqrt(np.maximum(var, 0.0))


def _line(x: float, n: int) -> np.ndarray:
    return np.full(n, x, dtype=float)


def va_return(d: Day, p: Prev) -> list[Event]:
    out = []
    n = len(d.C)
    if d.O <= p.vah:
        return out
    sub = "над VA в диапазоне" if d.O <= p.high else "над диапазоном"
    inside = (d.C >= p.val) & (d.C <= p.vah)
    j1 = np.flatnonzero(inside)
    if len(j1):
        k = int(j1[0])
        out.append(Event("va_return_1", k, d.C[k], _line(p.vah, n), sub, p.val))
    two = np.flatnonzero(inside[1:] & inside[:-1])
    if len(two):
        k = int(two[0]) + 1
        out.append(Event("va_return_2", k, d.C[k], _line(p.vah, n), sub, p.val))
    return out


def otd(d: Day, p: Prev, last: int = 2) -> list[Event]:
    """Прошив High вчера в A–C, потом close ниже open."""
    n = len(d.C)
    if d.O > p.high:
        return []
    t = np.flatnonzero(d.H[:last + 1] > p.high)
    if not len(t):
        return []
    t = int(t[0])
    below = np.flatnonzero(d.C[t:] < d.O)
    if not len(below):
        return []
    k = t + int(below[0])
    kind = "otd" if k <= last else "otd_late"
    return [Event(kind, k, d.C[k], _line(d.O, n), f"прошив в {LETTERS[t]}")]


def ib_fail(d: Day, p: Prev, ib_n: int = 2) -> list[Event]:
    n = len(d.C)
    ibh, ibl = d.H[:ib_n].max(), d.L[:ib_n].min()
    rng = max(ibh - ibl, 1e-9)
    br = np.flatnonzero(d.C[ib_n:] > ibh)
    if not len(br):
        return []
    b = ib_n + int(br[0])
    out = []
    depth = (ibh - d.C) / rng
    back = [j for j in range(b + 1, n) if d.C[j] <= ibh]
    if not back:
        return out
    first = back[0]
    sub = f"пробой в {LETTERS[b]}"
    if depth[first] < 0.25:
        out.append(Event("ib_fail_shallow", first, d.C[first], _line(ibh, n), sub))
    for name, thr in (("ib_fail_d25", 0.25), ("ib_fail_d50", 0.5)):
        js = [j for j in back if depth[j] >= thr]
        if js:
            out.append(Event(name, js[0], d.C[js[0]], _line(ibh, n), sub))
    return out


def gap_fill(d: Day, p: Prev, gap_min: float) -> list[Event]:
    n = len(d.C)
    if d.O - p.close < gap_min:
        return []
    sub = "гэп внутри диапазона" if d.O <= p.high else "гэп за диапазон"
    j = np.flatnonzero(d.L <= p.close)
    if not len(j):
        return []
    k = int(j[0])
    return [Event("gap_fill", k, p.close, _line(d.O, n), sub)]


def accept_reject(d: Day, p: Prev) -> list[Event]:
    n = len(d.C)
    out = []
    if d.O <= p.high:
        a = np.flatnonzero(d.C > p.high)
        if len(a) and a[0] + 1 < n:
            a = int(a[0])
            if d.C[a + 1] <= p.high:
                out.append(Event("reject", a + 1, d.C[a + 1], _line(p.high, n), f"попытка в {LETTERS[a]}"))
            else:
                bk = np.flatnonzero(d.C[a + 2:] <= p.high)
                if len(bk):
                    k = a + 2 + int(bk[0])
                    out.append(Event("accept_undo", k, d.C[k], _line(p.high, n), f"принятие с {LETTERS[a]}"))
    if d.O >= p.low:
        below = d.C < p.low
        two = np.flatnonzero(below[1:] & below[:-1])
        if len(two):
            k = int(two[0]) + 1
            out.append(Event("accept_vs_sup", k, d.C[k], _line(p.low, n)))
    return out


def vwap_flips(d: Day, p: Prev) -> list[Event]:
    """Гипотеза лонг из открытия между VAH и High вчера; цель по контексту — High вчера."""
    n = len(d.C)
    if not (p.vah < d.O <= p.high):
        return []
    vw, sd = vwap_bands(d)
    above = np.flatnonzero(d.C[1:] > vw[1:])        # VWAP после A; на A флип не считаем
    if not len(above):
        return []
    s = 1 + int(above[0])
    out = []
    for kind, line in (("vwap_mid", vw), ("vwap_half", vw - 0.5 * sd)):
        j = np.flatnonzero(d.C[s + 1:] < line[s + 1:])
        if len(j):
            k = s + 1 + int(j[0])
            reached = d.H[:k + 1].max() >= p.high
            out.append(Event(kind, k, d.C[k], vw.copy(),
                             "цель (High вчера) уже взята" if reached else "цель ещё не взята"))
    return out


def all_events(d: Day, p: Prev, gap_min: float) -> list[Event]:
    ev = []
    for f in (va_return, otd, ib_fail, accept_reject, vwap_flips):
        ev += f(d, p)
    ev += gap_fill(d, p, gap_min)
    return ev


# ---------------------------------------------------------------- исходы
def outcome(d: Day, k: int, price: float, R: float, reverse: np.ndarray) -> dict:
    """Исходы после события (бары k+1 … конец RTH), гипотеза лонг.

    resumed  — после события новый High дня выше High до события (старая сторона ожила);
    stop     — лонг по цене события: −R раньше +R (1), +R раньше (0), в одном баре (0.5), ни то ни другое (nan);
    close_beyond — день закрылся ниже цены события;
    reversed — потом 2 close подряд выше линии обратной инвалидации;
    resumed_while_off — новый High случился до обратной инвалидации (лонги были «выключены» — упущено);
    resumed_after_rev — после обратной инвалидации новый High дня (включать лонги обратно было верно).
    """
    n = len(d.C)
    pre = d.H[:k + 1].max()
    Ha, La, Ca = d.H[k + 1:], d.L[k + 1:], d.C[k + 1:]
    stop = np.nan
    for h, l in zip(Ha, La):
        dn, up = l <= price - R, h >= price + R
        if dn and up:
            stop = 0.5
            break
        if dn:
            stop = 1.0
            break
        if up:
            stop = 0.0
            break
    ab = d.C > reverse
    rk = next((j for j in range(k + 2, n) if ab[j - 1] and ab[j]), None)
    new_hi = np.flatnonzero(d.H > pre)
    new_hi = new_hi[new_hi > k]
    first_new = int(new_hi[0]) if len(new_hi) else None
    low_pre = d.L[:k + 1].min()
    return {"resumed": first_new is not None, "stop": stop, "close_beyond": bool(d.C[-1] < price),
            "reversed": rk is not None, "dist": pre - price,
            # новая сторона: после события новый Low дня (день расширяется против гипотезы)
            "extended": bool(La.min() < low_pre), "dist2": price - low_pre,
            # новый экстремум случился, пока гипотеза была «выключена» (до обратной инвалидации)
            "resumed_while_off": first_new is not None and (rk is None or first_new <= rk),
            # после обратной инвалидации старая сторона дала новый экстремум (rk < n-1)
            "resumed_after_rev": (bool(d.H[rk + 1:].max() > max(pre, d.H[:rk + 1].max()))
                                  if rk is not None and rk < n - 1 else np.nan)}


def stop_first_1m(mH: np.ndarray, mL: np.ndarray, start: int, price: float, R: float,
                  T: float | None = None) -> tuple[float, bool]:
    """Лонг по price с минуты start, стоп R, цель T (по умолчанию = R): 1 — стоп раньше цели, 0 — цель раньше,
    nan — ни то ни другое до конца RTH. Стоп и цель в одной минуте — стоп (второе значение — была ли такая минута)."""
    T = R if T is None else T
    h, l = mH[start:], mL[start:]
    dn = np.flatnonzero(l <= price - R)
    up = np.flatnonzero(h >= price + T)
    i_dn = dn[0] if len(dn) else np.inf
    i_up = up[0] if len(up) else np.inf
    if np.isinf(i_dn) and np.isinf(i_up):
        return np.nan, False
    return (1.0 if i_dn <= i_up else 0.0), bool(i_dn == i_up)


def new_side_trade_1m(mH: np.ndarray, mL: np.ndarray, start: int, price: float, stop: float,
                      target: float) -> float:
    """Сделка в НОВУЮ сторону (для гипотезы лонг — шорт) по price с минуты start: 1 — цель (price − target) раньше
    стопа (price + stop), 0 — стоп раньше или в одной минуте с целью, nan — ни то ни другое до конца RTH."""
    h, l = mH[start:], mL[start:]
    st = np.flatnonzero(h >= price + stop)
    tg = np.flatnonzero(l <= price - target)
    i_st = st[0] if len(st) else np.inf
    i_tg = tg[0] if len(tg) else np.inf
    if np.isinf(i_st) and np.isinf(i_tg):
        return np.nan
    return 1.0 if i_tg < i_st else 0.0


def new_side_mfe_1m(mH: np.ndarray, mL: np.ndarray, start: int, price: float, stop: float) -> float:
    """Сколько пунктов цена прошла в новую сторону (вниз для гипотезы лонг) до того, как ушла на stop против
    (минута стопа не считается), или до конца RTH."""
    h, l = mH[start:], mL[start:]
    st = np.flatnonzero(h >= price + stop)
    end = st[0] if len(st) else len(l)
    return float(max(price - l[:end].min(), 0.0)) if end > 0 else 0.0


def minute_vwap(mH, mL, mC, mV, per: int = 30) -> tuple[np.ndarray, np.ndarray]:
    """VWAP и σ (по типичной цене минуток, вес — объём) на закрытии каждого 30m-бара."""
    tp = (mH + mL + mC) / 3
    v = np.maximum(mV.astype(float), 1.0)
    cv = np.cumsum(v)
    vw = np.cumsum(tp * v) / cv
    sd = np.sqrt(np.maximum(np.cumsum(v * tp ** 2) / cv - vw ** 2, 0.0))
    ends = np.arange(per - 1, len(mC), per)
    return vw[ends], sd[ends]


def context(d: Day, p: Prev, k: int) -> dict:
    """Контекст к моменту события (только бары до k), в системе «гипотеза лонг»."""
    O = d.O
    if p.val <= O <= p.vah:
        loc = "внутри VA вчера"
    elif p.vah < O <= p.high:
        loc = "вне VA в диапазоне, по гипотезе"
    elif O > p.high:
        loc = "вне диапазона, по гипотезе"
    elif p.low <= O < p.val:
        loc = "вне VA в диапазоне, против"
    else:
        loc = "вне диапазона, против"
    a_rng = max(d.H[0] - d.L[0], 1e-9)
    od_up = (O - d.L[0]) <= 0.1 * a_rng and len(d.L) > 1 and d.L[1] > O
    od_dn = (d.H[0] - O) <= 0.1 * a_rng and len(d.H) > 1 and d.H[1] < O
    nh = sum(d.H[j] > d.H[:j].max() for j in range(1, k))
    nl = sum(d.L[j] < d.L[:j].min() for j in range(1, k))
    if (od_up and k >= 2) or (nh >= 2 and nl == 0):
        conv = "одностороннее по гипотезе"
    elif (od_dn and k >= 2) or (nl >= 2 and nh == 0):
        conv = "одностороннее против"
    else:
        conv = "баланс / смешанный"
    return {"open_loc": loc, "conviction": conv,
            "open_type": "OD по гипотезе" if od_up else ("OD против" if od_dn else "без OD")}
