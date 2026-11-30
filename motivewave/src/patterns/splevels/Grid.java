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

  /**
   * Цена линии уровня — всегда край квадрата (у ES ровно .00), как края принтов в профиле MotiveWave:
   * tVAH — верхний край квадрата VAH (верх value area), tVAL — нижний край квадрата VAL (низ value area),
   * tPOC — нижний край квадрата POC (цена строки).
   */
  public double price(LevelType t, int row) {
    return t == LevelType.TVAH ? bottom(row + 1) : bottom(row);
  }

  /** Нижний край квадрата (цена строки). */
  public double bottom(int row) { return row * size; }
}
