package patterns.splevels;

import com.motivewave.platform.sdk.common.BarSize;
import com.motivewave.platform.sdk.common.DataContext;
import com.motivewave.platform.sdk.common.DataSeries;
import com.motivewave.platform.sdk.common.Defaults;
import com.motivewave.platform.sdk.common.Instrument;
import com.motivewave.platform.sdk.common.Settings;
import com.motivewave.platform.sdk.common.desc.BarSizeDescriptor;
import com.motivewave.platform.sdk.common.desc.BooleanDescriptor;
import com.motivewave.platform.sdk.common.desc.ColorDescriptor;
import com.motivewave.platform.sdk.common.desc.IntegerDescriptor;
import com.motivewave.platform.sdk.common.desc.SettingGroup;
import com.motivewave.platform.sdk.common.desc.SettingTab;
import com.motivewave.platform.sdk.common.desc.SettingsDescriptor;
import com.motivewave.platform.sdk.draw.Figure;
import com.motivewave.platform.sdk.draw.Line;
import com.motivewave.platform.sdk.study.Study;
import com.motivewave.platform.sdk.study.StudyHeader;

import java.awt.BasicStroke;
import java.awt.Color;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * SP Naked Levels — голые tVAH / tVAL / tPOC RTH-сессий, которые переживают single prints.
 *
 * Уровень завершённой RTH-сессии тянется вправо тонкой полупрозрачной линией, пока в одной из следующих
 * RTH-сессий его цену не накроют минимум 2 TPO-периода (30 мин). Один принт (single print) уровень не гасит.
 *
 * Обёртка SDK: настройки и линии. Расчёт — LevelEngine (без SDK). Вызовы SDK — только те, что есть в sdk-stubs/
 * (их сигнатуры сняты с класса, собранного настоящим SDK, — те же, что у TPO Zones). В jar классы лежат в пакете
 * версии (build.sh: patterns.splevels → patterns.splevels.v1_6), версия и сборка — в строке info индикатора.
 */
@StudyHeader(
    namespace = "com.patterns",
    id = "SP_NAKED_LEVELS_1_6",
    name = "SP Naked Levels 1.6",
    label = "SP Naked Levels",
    desc = "Голые tVAH / tVAL / tPOC RTH-сессий: линия живёт, пока уровень не накроют 2 TPO-принта в одной сессии; single print не гасит",
    menu = "Patterns",
    overlay = true,
    studyOverlay = false,
    requiresVolume = false,
    supportsBarUpdates = false)
public class SpLevelsStudy extends Study {
  /** Версия и сборка: build.sh подставляет в BUILD дату и коммит; в исходниках — "dev". */
  static final String VERSION = "1.6";
  static final String BUILD = "dev";

  // ---- сессии: только RTH ES, 08:30–15:00 CT
  static final ZoneId TZ = ZoneId.of("America/Chicago");
  static final int RTH_START_MIN = 8 * 60 + 30, RTH_END_MIN = 15 * 60, ETH_START_MIN = 17 * 60;
  /** Квадрат TPO — как в профиле MotiveWave на графике (tickInterval 4: у ES квадрат 1 п.). */
  static final int TICKS_PER_SQUARE = 4;
  /** Голые линии — вправо за последнюю свечу на столько. */
  static final long EXTEND_MS = 86_400_000L;

  // ---- ключи настроек
  static final String BAR30 = "bar30", MIN_PRINTS = "minPrints", SESSIONS = "sessions", VA_PCT = "vaPct",
      SHOW_COVERED = "showCovered", OPACITY = "opacity", WIDTH = "width";
  static final Map<LevelType, String> SHOW = new EnumMap<>(LevelType.class), COLOR = new EnumMap<>(LevelType.class);
  static final Map<LevelType, Color> DEF_COLOR = new EnumMap<>(LevelType.class);
  static {
    for (LevelType t : LevelType.values()) {
      SHOW.put(t, "show_" + t.name());
      COLOR.put(t, "color_" + t.name());
    }
    DEF_COLOR.put(LevelType.TVAH, new Color(0x1e90ff));
    DEF_COLOR.put(LevelType.TVAL, new Color(0x1e90ff));
    DEF_COLOR.put(LevelType.TPOC, new Color(0xff8c00));
  }
  static final DateTimeFormatter D = DateTimeFormatter.ofPattern("dd.MM"),
      DT = DateTimeFormatter.ofPattern("dd.MM HH:mm");

  /** Что было на 30m при последнем расчёте: число баров и диапазон последнего бара. */
  private String computedKey;

  @Override
  public void initialize(Defaults defaults) {
    SettingsDescriptor sd = createSD();
    SettingTab tab = sd.addTab("Общие");

    SettingGroup lv = tab.addGroup("Уровни");
    lv.addRow(new BooleanDescriptor(SHOW.get(LevelType.TVAH), "tVAH", true));
    lv.addRow(new ColorDescriptor(COLOR.get(LevelType.TVAH), "Цвет tVAH", DEF_COLOR.get(LevelType.TVAH)));
    lv.addRow(new BooleanDescriptor(SHOW.get(LevelType.TPOC), "tPOC", true));
    lv.addRow(new ColorDescriptor(COLOR.get(LevelType.TPOC), "Цвет tPOC", DEF_COLOR.get(LevelType.TPOC)));
    lv.addRow(new BooleanDescriptor(SHOW.get(LevelType.TVAL), "tVAL", true));
    lv.addRow(new ColorDescriptor(COLOR.get(LevelType.TVAL), "Цвет tVAL", DEF_COLOR.get(LevelType.TVAL)));

    SettingGroup view = tab.addGroup("Вид");
    view.addRow(new IntegerDescriptor(OPACITY, "Непрозрачность линий, %", 45, 5, 100, 5));
    view.addRow(new IntegerDescriptor(WIDTH, "Толщина линий", 1, 1, 5, 1));
    // по умолчанию перекрытые уровни не рисуются: на графике только голые линии
    view.addRow(new BooleanDescriptor(SHOW_COVERED, "Показывать перекрытые уровни до точки перекрытия", false));

    SettingGroup rule = tab.addGroup("Правило");
    rule.addRow(new IntegerDescriptor(MIN_PRINTS, "Принтов в одной сессии, чтобы погасить уровень", 2, 1, 20, 1));
    rule.addRow(new IntegerDescriptor(SESSIONS, "Сессий назад", 30, 2, 500, 1));
    rule.addRow(new IntegerDescriptor(VA_PCT, "Value Area, %", 68, 50, 95, 1));
    rule.addRow(new BarSizeDescriptor(BAR30, "TPO-период (30 мин, не менять)", BarSize.minute(30)));
  }

  @Override
  public Long getMinStartTime(DataContext ctx) {
    int sessions = getSettings().getInteger(SESSIONS, 30);
    return System.currentTimeMillis() - (sessions * 2L + 14) * 86_400_000L;
  }

  // ------------------------------------------------------------------ расчёт
  @Override
  protected void calculateValues(DataContext ctx) {
    DataSeries s = series(ctx);
    computedKey = null;
    beginFigureUpdate();
    try {
      clearFigures();
      if (s == null || s.size() == 0) return;
      Settings st = getSettings();
      Instrument ins = ctx.getInstrument();
      double tick = ins != null && ins.getTickSize() > 0 ? ins.getTickSize() : 0.25;
      Grid grid = new Grid(TICKS_PER_SQUARE * tick);
      int minPrints = st.getInteger(MIN_PRINTS, 2);
      int maxSessions = st.getInteger(SESSIONS, 30);
      double vaPct = st.getInteger(VA_PCT, 68) / 100.0;
      EnumSet<LevelType> types = EnumSet.noneOf(LevelType.class);
      for (LevelType t : LevelType.values()) if (st.getBoolean(SHOW.get(t), true)) types.add(t);

      // RTH-сессии и их 30m-периоды
      TreeMap<LocalDate, Session> byDate = new TreeMap<>();
      long lastBar = s.getStartTime(s.size() - 1);
      for (int i = 0; i < s.size(); i++) {
        long t = s.getStartTime(i);
        float h = s.getHigh(i), l = s.getLow(i);
        if (!(h > 0) || !(l > 0)) continue;
        LocalDateTime lt = LocalDateTime.ofInstant(Instant.ofEpochMilli(t), TZ);
        int m = lt.getHour() * 60 + lt.getMinute();
        if (m < RTH_START_MIN || m >= RTH_END_MIN) continue;
        LocalDate d = lt.toLocalDate();
        Session ss = byDate.get(d);
        if (ss == null) {
          long start = d.atStartOfDay(TZ).plusMinutes(RTH_START_MIN).toInstant().toEpochMilli();
          long end = d.atStartOfDay(TZ).plusMinutes(RTH_END_MIN).toInstant().toEpochMilli();
          ss = new Session(start, end);
          byDate.put(d, ss);
        }
        ss.addTpoPeriod(t, t + 30 * 60_000L, grid.lowRow(l), grid.highRow(h, l));
      }
      while (byDate.size() > maxSessions) byDate.pollFirstEntry();
      if (byDate.isEmpty()) return;

      List<Session> list = new ArrayList<>(byDate.values());
      // уровни текущего дня не показываются: RTH-сессия даёт уровни только с начала следующего торгового дня
      // (Globex 17:00 CT); сама текущая сессия при этом гасит старые уровни
      LocalDate today = tradingDay(lastBar);
      List<LocalDate> dates = new ArrayList<>(byDate.keySet());
      boolean[] complete = new boolean[list.size()];
      for (int i = 0; i < list.size(); i++) complete[i] = dates.get(i).isBefore(today);

      List<NakedLevel> levels = LevelEngine.run(list, complete, vaPct, minPrints, types);
      int naked = draw(levels, grid, tick, lastBar + 30 * 60_000L + EXTEND_MS);
      computedKey = key(s);
      info("SP Naked Levels " + VERSION + " (сборка " + BUILD + "): RTH-сессий " + list.size()
          + ", уровней " + levels.size() + ", голых " + naked);
    } catch (Exception e) {
      error("SP Naked Levels " + VERSION + " (сборка " + BUILD + "): " + e);
    } finally {
      endFigureUpdate();
    }
  }

  @Override
  protected void calculate(int index, DataContext ctx) {
    // пересчёт, когда на 30m появился новый бар или изменился диапазон последнего (новый принт)
    if (computedKey == null) return;
    DataSeries s = series(ctx);
    if (s == null || s.size() == 0) return;
    if (!key(s).equals(computedKey)) calculateValues(ctx);
  }

  /** Торговый день бара: с 17:00 CT (открытие Globex) — уже следующий день. */
  static LocalDate tradingDay(long t) {
    LocalDateTime lt = LocalDateTime.ofInstant(Instant.ofEpochMilli(t), TZ);
    return lt.getHour() * 60 + lt.getMinute() >= ETH_START_MIN ? lt.toLocalDate().plusDays(1) : lt.toLocalDate();
  }

  private static String key(DataSeries s) {
    int n = s.size() - 1;
    return s.size() + "|" + s.getStartTime(n) + "|" + s.getHigh(n) + "|" + s.getLow(n);
  }

  private DataSeries series(DataContext ctx) {
    BarSize bs = getSettings().getBarSize(BAR30);
    DataSeries s = bs == null ? null : ctx.getDataSeries(bs);
    if (s == null || s.size() == 0) {
      BarSize cb = ctx.getChartBarSize();
      if (cb != null && cb.getIntervalMinutes() == 30 && cb.isLinear()) s = ctx.getDataSeries();
    }
    return s;
  }

  // ------------------------------------------------------------------ отрисовка
  private int draw(List<NakedLevel> levels, Grid grid, double tick, long rightEnd) {
    Settings st = getSettings();
    int opacity = st.getInteger(OPACITY, 45);
    int width = st.getInteger(WIDTH, 1);
    boolean showCovered = st.getBoolean(SHOW_COVERED, false);
    Map<LevelType, Color> color = new EnumMap<>(LevelType.class);
    for (LevelType t : LevelType.values()) {
      Color c = st.getColor(COLOR.get(t));
      color.put(t, alpha(c == null ? DEF_COLOR.get(t) : c, opacity));
    }
    BasicStroke stroke = new BasicStroke(width);
    List<Figure> figs = new ArrayList<>();
    int naked = 0;
    for (NakedLevel l : levels) {
      if (l.isNaked()) naked++;
      else if (!showCovered) continue;
      double price = Math.round(grid.price(l.type, l.row) / tick) * tick;   // край квадрата, у ES ровно .00
      long t1 = l.isNaked() ? rightEnd : l.coveredAt;
      Line ln = new Line(l.drawFrom, price, t1, price);
      ln.setColor(color.get(l.type));
      ln.setStroke(stroke);
      ln.setPopupMessage(tip(l, grid, price));
      figs.add(ln);
    }
    addFigures(figs);
    return naked;
  }

  private static String tip(NakedLevel l, Grid grid, double price) {
    StringBuilder b = new StringBuilder()
        .append(l.type.label).append(' ').append(D.format(Instant.ofEpochMilli(l.sessionStart).atZone(TZ)))
        .append(": ").append(String.format("%.2f", price))
        .append(", квадрат ").append(String.format("%.2f", grid.bottom(l.row)))
        .append(" (").append(l.prints).append(" TPO)");
    if (l.singlePrintPasses > 0) b.append(", пережил single print: ").append(l.singlePrintPasses);
    if (l.isNaked()) b.append(", голый");
    else b.append(", перекрыт ").append(DT.format(Instant.ofEpochMilli(l.coveredAt).atZone(TZ)));
    return b.toString();
  }

  private static Color alpha(Color c, int pct) {
    return new Color(c.getRed(), c.getGreen(), c.getBlue(), Math.max(0, Math.min(255, Math.round(pct * 2.55f))));
  }
}
