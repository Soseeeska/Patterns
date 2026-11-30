package com.patterns.mw.core;

/** Уровни, которые даёт каждая завершённая сессия. */
public enum LevelType {
  VAH("VAH", false),
  VAL("VAL", false),
  VPOC("VPOC", false),
  TVAH("tVAH", true),
  TVAL("tVAL", true),
  TPOC("tPOC", true);

  public final String label;
  /** true — уровень по TPO-профилю (время), false — по объёмному. */
  public final boolean fromTpo;

  LevelType(String label, boolean fromTpo) {
    this.label = label;
    this.fromTpo = fromTpo;
  }
}
