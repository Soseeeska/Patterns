package com.patterns.mw;

import com.motivewave.platform.sdk.common.*;
import com.motivewave.platform.sdk.common.desc.*;
import com.motivewave.platform.sdk.draw.*;
import com.motivewave.platform.sdk.study.Study;
import com.motivewave.platform.sdk.study.StudyHeader;
import com.patterns.mw.core.LevelEngine;
import com.patterns.mw.core.LevelType;
import com.patterns.mw.core.NakedLevel;
import com.patterns.mw.core.RowProfile;
import com.patterns.mw.core.Session;

import java.awt.Color;
import java.awt.Font;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Голые VAH / VAL / VPOC и tVAH / tVAL / tPOC, которые переживают single prints.
 *
 * Уровень завершённой сессии тянется вправо тонкой полупрозрачной линией,
 * пока в какой-то следующей сессии его цену не накроют минимум 2 TPO-периода
 * (настраивается). Один принт (single print) уровень не гасит.
 *
 * Расчёт — в {@link LevelEngine} (без зависимостей от SDK); здесь только
 * сбор баров из MotiveWave и отрисовка.
 */
@StudyHeader(
    namespace = "com.patterns",
    id = "SP_NAKED_LEVELS",
    name = "Naked VA/POC через single prints",
    label = "SP Naked Levels",
    desc = "Голые VAH/VAL/VPOC и tVAH/tVAL/tPOC; линия живёт, пока уровень не перекроют 2 TPO-принта в одной сессии",
    menu = "Patterns",
    overlay = true,
    requiresVolume = true,
    requiresBarUpdates = true)
public class SinglePrintLevels extends Study {
  // --- ключи настроек ---
  static final String TPO_BARSIZE = "tpoBarSize";
  static final String VOL_BARSIZE = "volBarSize";
  static final String USE_TICKS = "useTicks";
  static final String RTH_ONLY = "rthOnly";
  static final String ROW_TICKS = "rowTicks";
  static final String VA_PCT = "vaPct";
  static final String SESSIONS = "sessions";
  static final String MIN_PRINTS = "minPrints";
  static final String SHOW_COVERED = "showCovered";
  static final String EXTEND_RIGHT = "extendRight";
  static final String LABELS = "labels";

  private static final Map<LevelType, String> PATH_KEY = new EnumMap<>(LevelType.class);
  static {
    for (LevelType t : LevelType.values()) PATH_KEY.put(t, "path_" + t.name());
  }

  private static final Font LABEL_FONT = new Font("SansSerif", Font.PLAIN, 10);
  private static final long UPDATE_THROTTLE_MS = 1000;

  /** Объёмные профили завершённых сессий по тикам (дорого считать — кэш). */
  private final Map<Long, RowProfile> tickVolumeCache = new HashMap<>();
  private String tickCacheKey = "";
  private long lastCalcWallTime;

  @Override
  public void initialize(Defaults defaults) {
    var sd = createSD();

    var tab = sd.addTab("Расчёт");
    var prof = tab.addGroup("Профили");
    prof.addRow(new BarSizeDescriptor(TPO_BARSIZE, "TPO-период", BarSize.getBarSize(30)));
    prof.addRow(new BarSizeDescriptor(VOL_BARSIZE, "Бары для объёмного профиля", BarSize.getBarSize(1)));
    prof.addRow(new BooleanDescriptor(USE_TICKS, "Объём из тиков (точнее, медленнее)", false));
    prof.addRow(new BooleanDescriptor(RTH_ONLY, "Только RTH-сессии", true));
    prof.addRow(new IntegerDescriptor(ROW_TICKS, "Строка профиля, тиков", 1, 1, 1000, 1));
    prof.addRow(new IntegerDescriptor(VA_PCT, "Value Area, %", 70, 1, 100, 1));

    var rule = tab.addGroup("Правило перекрытия");
    rule.addRow(new IntegerDescriptor(MIN_PRINTS, "Принтов в одной сессии, чтобы погасить уровень", 2, 1, 50, 1));
    rule.addRow(new IntegerDescriptor(SESSIONS, "Сессий назад", 30, 2, 1000, 1));

    var view = sd.addTab("Линии");
    var opts = view.addGroup("Отображение");
    opts.addRow(new BooleanDescriptor(SHOW_COVERED, "Показывать перекрытые уровни до точки перекрытия", true));
    opts.addRow(new BooleanDescriptor(EXTEND_RIGHT, "Голые уровни — до правого края", true));
    opts.addRow(new BooleanDescriptor(LABELS, "Подписи", false));

    var vol = view.addGroup("Объём");
    vol.addRow(path(LevelType.VAH, "VAH", new Color(30, 144, 255, 110), null));
    vol.addRow(path(LevelType.VPOC, "VPOC", new Color(255, 70, 70, 130), null));
    vol.addRow(path(LevelType.VAL, "VAL", new Color(30, 144, 255, 110), null));

    var tpo = view.addGroup("Время (TPO)");
    float[] dash = {4f, 4f};
    tpo.addRow(path(LevelType.TVAH, "tVAH", new Color(0, 190, 120, 110), dash));
    tpo.addRow(path(LevelType.TPOC, "tPOC", new Color(255, 165, 0, 130), dash));
    tpo.addRow(path(LevelType.TVAL, "tVAL", new Color(0, 190, 120, 110), dash));
  }

  private static PathDescriptor path(LevelType t, String label, Color color, float[] dash) {
    // supportsDisable = true: у каждой линии есть свой чекбокс включения
    return new PathDescriptor(PATH_KEY.get(t), label, color, 1.0f, dash, true, false, false);
  }

  @Override
  public void clearState() {
    super.clearState();
    synchronized (this) {
      tickVolumeCache.clear();
    }
  }

  @Override
  protected void calculate(int index, DataContext ctx) {
    // всё считается в calculateValues: уровни рисуются фигурами, а не значениями баров
  }

  @Override
  protected void calculateValues(DataContext ctx) {
    recalc(ctx);
  }

  @Override
  public void onBarUpdate(DataContext ctx) {
    long now = System.currentTimeMillis();
    if (now - lastCalcWallTime < UPDATE_THROTTLE_MS) return;
    recalc(ctx);
  }

  @Override
  public void onBarClose(DataContext ctx) {
    recalc(ctx);
  }

  private synchronized void recalc(DataContext ctx) {
    lastCalcWallTime = System.currentTimeMillis();
    var st = getSettings();
    Instrument instr = ctx.getInstrument();
    double tick = instr.getTickSize();
    int rowTicks = Math.max(1, st.getInteger(ROW_TICKS));
    boolean rth = st.getBoolean(RTH_ONLY, true);
    boolean useTicks = st.getBoolean(USE_TICKS, false);
    int maxSessions = Math.max(2, st.getInteger(SESSIONS));
    int minPrints = Math.max(1, st.getInteger(MIN_PRINTS));
    double vaPct = st.getInteger(VA_PCT) / 100.0;

    EnumSet<LevelType> types = EnumSet.noneOf(LevelType.class);
    for (LevelType t : LevelType.values()) {
      PathInfo p = st.getPath(PATH_KEY.get(t));
      if (p != null && p.isEnabled()) types.add(t);
    }

    DataSeries chart = ctx.getDataSeries();
    DataSeries tpoSeries = ctx.getDataSeries(st.getBarSize(TPO_BARSIZE));
    if (chart == null || chart.size() == 0 || tpoSeries == null || tpoSeries.size() == 0 || types.isEmpty()) {
      beginFigureUpdate();
      clearFigures();
      endFigureUpdate();
      return;
    }

    // 1. Сессии и TPO-периоды: идём с конца, пока не наберём maxSessions сессий.
    TreeMap<Long, Session> sessions = new TreeMap<>();
    for (int i = tpoSeries.size() - 1; i >= 0; i--) {
      long t = tpoSeries.getStartTime(i);
      long sod = instr.getStartOfDay(t, rth);
      long eod = instr.getEndOfDay(t, rth);
      if (t < sod || t >= eod) continue;            // бар вне сессии (например, ETH при RTH)
      Session s = sessions.get(sod);
      if (s == null) {
        if (sessions.size() >= maxSessions) break;
        s = new Session(sod, eod);
        sessions.put(sod, s);
      }
      double hi = tpoSeries.getHigh(i), lo = tpoSeries.getLow(i);
      if (!valid(hi) || !valid(lo)) continue;
      s.addTpoPeriod(t, tpoSeries.getEndTime(i), row(lo, tick, rowTicks), row(hi, tick, rowTicks));
    }
    if (sessions.isEmpty()) return;

    long nowTime = ctx.getCurrentTime();
    List<Session> list = new ArrayList<>(sessions.values());
    boolean[] complete = new boolean[list.size()];
    for (int i = 0; i < list.size(); i++) complete[i] = nowTime >= list.get(i).end;

    // 2. Объёмные профили (нужны только завершённым сессиям — уровни дают только они).
    if (types.contains(LevelType.VAH) || types.contains(LevelType.VAL) || types.contains(LevelType.VPOC)) {
      if (useTicks) fillVolumeFromTicks(instr, list, complete, rth, tick, rowTicks);
      else fillVolumeFromBars(ctx.getDataSeries(st.getBarSize(VOL_BARSIZE)), sessions, tick, rowTicks);
    }

    // 3. Уровни и их перекрытие.
    List<NakedLevel> levels = LevelEngine.run(list, complete, vaPct, minPrints, types);

    // 4. Отрисовка.
    boolean showCovered = st.getBoolean(SHOW_COVERED, true);
    boolean extendRight = st.getBoolean(EXTEND_RIGHT, true);
    boolean labels = st.getBoolean(LABELS, false);
    long lastTime = chart.getEndTime(chart.size() - 1);
    SimpleDateFormat df = new SimpleDateFormat("dd.MM");

    beginFigureUpdate();
    clearFigures();
    for (NakedLevel lvl : levels) {
      if (!lvl.isNaked() && !showCovered) continue;
      double price = instr.round(lvl.row * (double) rowTicks * tick);
      long end = lvl.isNaked() ? lastTime : Math.min(lvl.coveredAt, lastTime);
      if (end < lvl.drawFrom) end = lvl.drawFrom;
      PathInfo path = st.getPath(PATH_KEY.get(lvl.type));
      Line line = new Line(new Coordinate(lvl.drawFrom, price), new Coordinate(end, price), path);
      if (lvl.isNaked() && extendRight) line.setExtendRightBounds(true);
      if (labels) {
        String text = lvl.type.label + " " + df.format(new Date(lvl.sessionStart));
        if (lvl.singlePrintPasses > 0) text += " sp" + lvl.singlePrintPasses;
        line.setText(text, LABEL_FONT);
      }
      addFigure(line);
    }
    endFigureUpdate();
  }

  /** Объём каждого бара равномерно раскладывается по строкам от low до high. */
  private static void fillVolumeFromBars(DataSeries vs, TreeMap<Long, Session> sessions,
                                         double tick, int rowTicks) {
    if (vs == null || vs.size() == 0) return;
    long oldest = sessions.firstKey();
    for (int i = vs.size() - 1; i >= 0; i--) {
      long t = vs.getStartTime(i);
      if (t < oldest) break;
      var e = sessions.floorEntry(t);               // сессия, начавшаяся не позже бара
      Session s = e == null ? null : e.getValue();
      if (s == null || t >= s.end) continue;        // бар вне сессий окна (например, ETH при RTH)
      double hi = vs.getHigh(i), lo = vs.getLow(i);
      double v = vs.getVolume(i);
      if (!valid(hi) || !valid(lo) || !(v > 0)) continue;
      s.volume.spread(row(lo, tick, rowTicks), row(hi, tick, rowTicks), v);
    }
  }

  /** Объём по тикам; профили завершённых сессий кэшируются. */
  private void fillVolumeFromTicks(Instrument instr, List<Session> list, boolean[] complete,
                                   boolean rth, double tick, int rowTicks) {
    String key = rth + "|" + rowTicks;   // смена инструмента/таймфрейма вызывает clearState()
    if (!key.equals(tickCacheKey)) {
      tickVolumeCache.clear();
      tickCacheKey = key;
    }
    for (int i = 0; i < list.size(); i++) {
      if (!complete[i]) continue;                   // текущая сессия уровней не даёт
      Session s = list.get(i);
      RowProfile cached = tickVolumeCache.get(s.start);
      if (cached == null) {
        RowProfile vp = new RowProfile();
        try {
          // третий аргумент — подгружать тики, если их нет в кэше MotiveWave
          instr.forEachTick(s.start, s.end, true, tk -> {
            int r = row(tk.getPrice(), tick, rowTicks);
            vp.add(r, r, tk.getVolume());
          });
        } catch (Exception e) {
          // нет тиковой истории — уровни по объёму этой сессии не строятся
        }
        cached = vp;
        if (!vp.isEmpty()) tickVolumeCache.put(s.start, vp);
      }
      s.volume = cached;
    }
  }

  private static int row(double price, double tick, int rowTicks) {
    long ticks = Math.round(price / tick);
    return (int) Math.floorDiv(ticks, (long) rowTicks);
  }

  private static boolean valid(double v) {
    return !Double.isNaN(v) && v > 0;
  }
}
