package com.patterns.mw.core;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/**
 * Одна торговая сессия: TPO-периоды (по одному «принту» на каждую строку
 * от low до high периода) и объёмный профиль.
 */
public final class Session {
  /** TPO-период: время и диапазон в строках. */
  public record Period(long start, long end, int lowRow, int highRow) {
    public boolean covers(int row) { return row >= lowRow && row <= highRow; }
  }

  public final long start;   // начало сессии, мс
  public final long end;     // конец сессии по расписанию, мс
  public final RowProfile tpo = new RowProfile();
  /** Объёмный профиль; можно подменить готовым (например, из кэша тиков). */
  public RowProfile volume = new RowProfile();
  private final List<Period> periods = new ArrayList<>();
  private boolean sorted = true;

  public Session(long start, long end) {
    this.start = start;
    this.end = end;
  }

  public void addTpoPeriod(long pStart, long pEnd, int lowRow, int highRow) {
    if (highRow < lowRow) { int t = lowRow; lowRow = highRow; highRow = t; }
    if (!periods.isEmpty() && pStart < periods.get(periods.size() - 1).start()) sorted = false;
    periods.add(new Period(pStart, pEnd, lowRow, highRow));
    tpo.add(lowRow, highRow, 1);
  }

  public List<Period> periods() {
    if (!sorted) {
      periods.sort(Comparator.comparingLong(Period::start));
      sorted = true;
    }
    return periods;
  }

  /** Время конца последнего TPO-периода (или start, если периодов нет). */
  public long lastPeriodEnd() {
    List<Period> p = periods();
    return p.isEmpty() ? start : p.get(p.size() - 1).end();
  }
}
