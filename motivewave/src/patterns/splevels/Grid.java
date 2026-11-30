package patterns.splevels;

/**
 * Сетка квадратов TPO, как в профиле MotiveWave (tickInterval 4 у ES: квадрат 1 п.).
 * Квадрат q — цены [q·size, (q+1)·size). Период ставит принт в квадраты от квадрата своего low до квадрата
 * своего high; high ровно на границе в верхний квадрат не заходит (как в TPO Zones).
 */
public final class Grid {
  public final double size;
  private static final double EPS = 1e-9;

  public Grid(double size) { this.size = size; }

  public int lowRow(double low) { return (int) Math.floor(low / size + EPS); }

  public int highRow(double high, double low) {
    return Math.max(lowRow(low), (int) Math.floor(high / size - EPS));
  }

  /** Середина квадрата — там рисуется линия уровня. */
  public double center(int row) { return (row + 0.5) * size; }

  public double bottom(int row) { return row * size; }
}
