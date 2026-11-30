package com.patterns.mw.core;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;

/**
 * Голые уровни, которые переживают single prints.
 *
 * Правило: уровень (VAH/VAL/VPOC/tVAH/tVAL/tPOC) завершённой сессии тянется
 * вправо, пока в одной из следующих сессий его строку не накроют минимум
 * {@code minPrints} TPO-периодов (по умолчанию 2). Сессия, в которой строка
 * уровня получила меньше принтов (один single print), уровень не гасит:
 * счёт обнуляется в начале каждой сессии.
 */
public final class LevelEngine {
  private LevelEngine() {}

  /** Уровни одной сессии (только те типы, что есть в {@code types}). */
  public static List<NakedLevel> levelsOf(Session s, double vaPct, EnumSet<LevelType> types) {
    List<NakedLevel> out = new ArrayList<>();
    long from = s.lastPeriodEnd();
    if (!s.tpo.isEmpty()) {
      int[] va = s.tpo.valueArea(vaPct);
      add(out, types, LevelType.TPOC, va[0], s, from);
      add(out, types, LevelType.TVAL, va[1], s, from);
      add(out, types, LevelType.TVAH, va[2], s, from);
    }
    if (!s.volume.isEmpty() && s.volume.total() > 0) {
      int[] va = s.volume.valueArea(vaPct);
      add(out, types, LevelType.VPOC, va[0], s, from);
      add(out, types, LevelType.VAL, va[1], s, from);
      add(out, types, LevelType.VAH, va[2], s, from);
    }
    return out;
  }

  private static void add(List<NakedLevel> out, EnumSet<LevelType> types, LevelType t,
                          int row, Session s, long from) {
    if (types.contains(t)) out.add(new NakedLevel(t, row, s.start, from));
  }

  /**
   * Прогоняет уровень по сессиям {@code later} (по порядку времени) и
   * отмечает, где его перекрыли.
   */
  public static void track(NakedLevel lvl, List<Session> later, int minPrints) {
    for (Session s : later) {
      int prints = 0;
      for (Session.Period p : s.periods()) {
        if (!p.covers(lvl.row)) continue;
        if (++prints >= minPrints) {
          lvl.coveredAt = p.end();
          lvl.coveredInSession = s.start;
          return;
        }
      }
      if (prints > 0) lvl.singlePrintPasses++;
    }
  }

  /**
   * Полный расчёт. {@code sessions} — по возрастанию времени;
   * {@code complete[i]} — сессия завершена и может давать уровни
   * (текущая, ещё идущая сессия только «гасит» уровни).
   */
  public static List<NakedLevel> run(List<Session> sessions, boolean[] complete, double vaPct,
                                     int minPrints, EnumSet<LevelType> types) {
    List<NakedLevel> all = new ArrayList<>();
    for (int i = 0; i < sessions.size(); i++) {
      if (!complete[i]) continue;
      List<Session> later = sessions.subList(i + 1, sessions.size());
      for (NakedLevel lvl : levelsOf(sessions.get(i), vaPct, types)) {
        track(lvl, later, minPrints);
        all.add(lvl);
      }
    }
    return all;
  }
}
