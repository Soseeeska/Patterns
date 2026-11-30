package patterns.splevels;

/**
 * Сетка квадратов TPO, как в профиле MotiveWave (tickInterval 4 у ES: квадрат 1 п.).
 * Квадрат q — тики цен q·size … q·size + size − тик (у ES квадрат 7285 — это 7285.00, .25, .50, .75).
 * Период ставит принт в каждый квадрат, где был хоть один его тик: от квадрата low до квадрата high включительно
 * (high 7285.00 — уже квадрат 7285).
 */
public final class Grid {
  public final double size;
  private static final double EPS = 1e-9;

  public Grid(double size) { this.size = size; }

  public int lowRow(double low) { return (int) Math.floor(low / size + EPS); }

  public int highRow(double high, double low) {
    return Math.max(lowRow(low), (int) Math.floor(high / size + EPS));
  }

  /** Середина квадрата — там рисуется линия уровня. */
  public double center(int row) { return (row + 0.5) * size; }

  public double bottom(int row) { return row * size; }
}
