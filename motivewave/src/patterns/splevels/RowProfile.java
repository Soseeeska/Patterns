package patterns.splevels;

import java.util.Arrays;

/**
 * Профиль по строкам цены: TPO-счёт на каждую строку.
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
   * Value Area как у TPO-профиля MotiveWave (Range Type: Time): от POC по одной строке — сравнивается
   * следующая строка сверху и следующая снизу, добавляется большая; при равенстве — верхняя. Пока счёт
   * не дойдёт до pct от всех TPO. Сверено по скриншоту 27.11.2026 (RTH): верх профиля с 2 принтами
   * входит в VA раньше строк с 3 принтами внизу — так получается только при «равенство — вверх».
   * Возвращает {poc, val, vah} в строках.
   */
  public int[] valueArea(double pct) {
    int n = counts.length;
    int poc = pocRow() - low;
    double target = pct * total();
    int lo = poc, hi = poc;
    double acc = counts[poc];
    while (acc < target && (lo > 0 || hi < n - 1)) {
      double up = hi < n - 1 ? counts[hi + 1] : -1;
      double dn = lo > 0 ? counts[lo - 1] : -1;
      if (up >= dn) acc += counts[++hi];
      else acc += counts[--lo];
    }
    return new int[] {low + poc, low + lo, low + hi};
  }

  private double sum(int a, int b) {
    double s = 0;
    for (int i = a; i <= b; i++) s += counts[i];
    return s;
  }
}
