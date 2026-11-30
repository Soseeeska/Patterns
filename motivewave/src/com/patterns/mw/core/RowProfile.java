package com.patterns.mw.core;

import java.util.Arrays;

/**
 * Профиль по строкам цены: счёт (TPO или объём) на каждую строку.
 * Строка — целое число: floorDiv(цена в тиках, тиков в строке).
 * Без зависимостей от MotiveWave SDK.
 */
public final class RowProfile {
  private int low;                 // индекс строки, соответствующий counts[0]
  private double[] counts = new double[0];

  public boolean isEmpty() { return counts.length == 0; }
  public int low() { return low; }
  public int high() { return low + counts.length - 1; }

  public double at(int row) {
    int i = row - low;
    return (i < 0 || i >= counts.length) ? 0 : counts[i];
  }

  public double total() {
    double s = 0;
    for (double c : counts) s += c;
    return s;
  }

  /** Добавляет value в каждую строку диапазона [fromRow, toRow]. */
  public void add(int fromRow, int toRow, double value) {
    if (toRow < fromRow) { int t = fromRow; fromRow = toRow; toRow = t; }
    ensure(fromRow, toRow);
    for (int r = fromRow; r <= toRow; r++) counts[r - low] += value;
  }

  /** Равномерно распределяет total по строкам [fromRow, toRow]. */
  public void spread(int fromRow, int toRow, double total) {
    if (toRow < fromRow) { int t = fromRow; fromRow = toRow; toRow = t; }
    add(fromRow, toRow, total / (toRow - fromRow + 1));
  }

  private void ensure(int fromRow, int toRow) {
    if (counts.length == 0) {
      low = fromRow;
      counts = new double[toRow - fromRow + 1];
      return;
    }
    int newLow = Math.min(low, fromRow);
    int newHigh = Math.max(high(), toRow);
    if (newLow == low && newHigh == high()) return;
    double[] n = new double[newHigh - newLow + 1];
    System.arraycopy(counts, 0, n, low - newLow, counts.length);
    counts = n;
    low = newLow;
  }

  /** Строка с максимумом; при равенстве — ближайшая к центру диапазона, затем нижняя. */
  public int pocRow() {
    if (isEmpty()) throw new IllegalStateException("empty profile");
    double max = Arrays.stream(counts).max().getAsDouble();
    double center = (counts.length - 1) / 2.0;
    int best = -1;
    for (int i = 0; i < counts.length; i++) {
      if (counts[i] != max) continue;
      if (best < 0 || Math.abs(i - center) < Math.abs(best - center)) best = i;
    }
    return low + best;
  }

  /**
   * Value Area по Далтону: от POC сравниваются суммы двух следующих строк
   * сверху и снизу, добавляется большая пара; при равенстве — обе.
   * Возвращает {poc, val, vah} в строках.
   */
  public int[] valueArea(double pct) {
    int n = counts.length;
    int poc = pocRow() - low;
    double target = pct * total();
    int lo = poc, hi = poc;
    double acc = counts[poc];
    while (acc < target && (lo > 0 || hi < n - 1)) {
      double up = hi < n - 1 ? sum(hi + 1, Math.min(hi + 2, n - 1)) : -1;
      double dn = lo > 0 ? sum(Math.max(lo - 2, 0), lo - 1) : -1;
      if (up >= dn && up >= 0) {
        int newHi = Math.min(hi + 2, n - 1);
        acc += sum(hi + 1, newHi);
        hi = newHi;
        if (up == dn && lo > 0) {
          int newLo = Math.max(lo - 2, 0);
          acc += sum(newLo, lo - 1);
          lo = newLo;
        }
      } else {
        int newLo = Math.max(lo - 2, 0);
        acc += sum(newLo, lo - 1);
        lo = newLo;
      }
    }
    return new int[] {low + poc, low + lo, low + hi};
  }

  private double sum(int a, int b) {
    double s = 0;
    for (int i = a; i <= b; i++) s += counts[i];
    return s;
  }
}
