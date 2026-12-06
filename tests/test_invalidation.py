import numpy as np

from tpo.invalidation import Day, Prev, gap_fill, ib_fail, mirror_day, otd, outcome, va_return


def day(o, h, l, c):
    return Day(o, np.array(h, float), np.array(l, float), np.array(c, float), np.ones(len(c)))


PREV = Prev(high=110, low=90, vah=105, val=95, poc=100, close=101)


def test_va_return_needs_two_closes():
    d = day(107, [108, 108, 106, 106], [106, 104, 103, 102], [107, 104, 106, 103])
    ev = {e.kind: e.k for e in va_return(d, PREV)}
    assert ev["va_return_1"] == 1
    assert "va_return_2" not in ev            # close внутри VA не два подряд


def test_otd_in_first_three_periods():
    d = day(108, [111, 109, 107], [107, 106, 104], [110, 107, 105])
    (e,) = otd(d, PREV)
    assert e.kind == "otd" and e.k == 1


def test_ib_fail_depth():
    # IB 100–110, пробой close 112 в C, возврат 108 (20%), потом 104 (60%)
    d = day(100, [105, 110, 113, 112, 109], [100, 101, 109, 107, 103], [104, 109, 112, 108, 104])
    kinds = {e.kind: e.k for e in ib_fail(d, PREV)}
    assert kinds == {"ib_fail_shallow": 3, "ib_fail_d25": 4, "ib_fail_d50": 4}


def test_gap_fill_and_mirror():
    d = day(104, [105, 103], [102, 100], [103, 101])
    (e,) = gap_fill(d, PREV, 2.0)
    assert e.k == 1 and e.price == 101
    md, mp = mirror_day(d, PREV)
    assert gap_fill(md, mp, 2.0) == []        # в зеркале гэп вниз — гипотезы шорт по гэпу нет


def test_outcome_resumed_and_stop():
    d = day(100, [105, 103, 106], [99, 100, 101], [104, 101, 105])
    o = outcome(d, 1, 101.0, 2.0, np.full(3, np.inf))
    assert o["resumed"] and o["stop"] == 0.0 and not o["close_beyond"]


def test_stop_first_1m_order_and_tie():
    from tpo.invalidation import stop_first_1m
    mH = np.array([100.5, 101.0, 103.0]); mL = np.array([99.5, 97.5, 99.0])
    assert stop_first_1m(mH, mL, 0, 100.0, 2.0) == (1.0, False)      # −2 во второй минуте раньше +2
    assert stop_first_1m(np.array([102.0]), np.array([98.0]), 0, 100.0, 2.0) == (1.0, True)
    s, t = stop_first_1m(mH, mL, 2, 100.0, 5.0)
    assert np.isnan(s) and not t


def test_regime_overlap_and_drive():
    from tpo.invalidation import Prev as P
    from tpo.regime import features
    # каждый период целиком в новых ценах вверх: перекрытие 0, close D у верхнего края
    H = np.array([101.0, 102, 103, 104]); L = np.array([100.0, 101, 102, 103]); C = H - 0.25
    f = features(100.0, H, L, C, np.ones(4), 3, P(110, 90, 105, 95, 100, 100), 10.0, 2.0, 4.0, 0.25)
    assert f["overlap"] == 0.0 and f["drive_rel"] > 0.3 and f["pos_extreme"] == 0.875 and f["rot_abs"] == 6


def test_new_side_trade_and_mfe():
    from tpo.invalidation import new_side_mfe_1m, new_side_trade_1m
    mH = np.array([100.5, 101.0, 100.0]); mL = np.array([99.0, 97.0, 94.0])
    assert new_side_trade_1m(mH, mL, 0, 100.0, 2.5, 2.5) == 1.0           # цель −2.5 во второй минуте, стопа нет
    assert new_side_trade_1m(np.array([103.0]), np.array([97.0]), 0, 100.0, 2.5, 2.5) == 0.0   # в одной минуте — стоп
    assert new_side_mfe_1m(mH, mL, 0, 100.0, 2.5) == 6.0
