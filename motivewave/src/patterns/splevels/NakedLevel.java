package patterns.splevels;

/** Уровень сессии и место, где его перекрыли (если перекрыли). */
public final class NakedLevel {
  public final LevelType type;
  public final int row;              // строка цены
  public final long sessionStart;    // сессия, которая дала уровень
  public final long drawFrom;        // откуда рисовать: конец сессии-источника
  /** Время конца TPO-периода, давшего N-й принт; -1 — уровень голый. */
  public long coveredAt = -1;
  /** Сессия, в которой уровень перекрыли; -1 — уровень голый. */
  public long coveredInSession = -1;
  /** TPO в квадрате уровня в его сессии (для сверки с Row Totals профиля MotiveWave). */
  public int prints;
  /** Сколько раз уровень прошли одиночным принтом и он выжил. */
  public int singlePrintPasses;

  public NakedLevel(LevelType type, int row, long sessionStart, long drawFrom) {
    this.type = type;
    this.row = row;
    this.sessionStart = sessionStart;
    this.drawFrom = drawFrom;
  }

  public boolean isNaked() { return coveredAt < 0; }

  @Override
  public String toString() {
    return type.label + "@" + row + (isNaked() ? " naked" : " covered@" + coveredAt);
  }
}
