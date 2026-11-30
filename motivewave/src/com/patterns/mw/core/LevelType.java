package com.patterns.mw.core;

/** Уровни TPO-профиля (по времени), которые даёт каждая завершённая сессия. */
public enum LevelType {
  TVAH("tVAH"),
  TVAL("tVAL"),
  TPOC("tPOC");

  public final String label;

  LevelType(String label) {
    this.label = label;
  }
}
