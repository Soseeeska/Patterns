package patterns.splevels;


import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;

/** Тесты ядра без JUnit: java -cp build/test com.patterns.mw.CoreTest */
public final class CoreTest {
  private static int failed, passed;

  public static void main(String[] args) {
    valueAreaMotiveWave();
    valueAreaFridayScreenshot();
    pocTieBreak();
    gridSquares();
    singlePrintDoesNotCover();
    singlePrintsInSeveralSessionsDoNotCover();
    twoPrintsInOneSessionCover();
    oneAndOneAcrossSessionsDoNotAdd();
    minPrintsOneIsClassicNaked();
    currentSessionCoversButGivesNoLevels();
    System.out.printf("CoreTest: %d passed, %d failed%n", passed, failed);
    if (failed > 0) System.exit(1);
  }

  // --- профиль ---

  static void valueAreaMotiveWave() {
    RowProfile p = new RowProfile();
    // счёт по строкам 0..6: 1 2 4 6 3 2 1  (сумма 19, 68% = 12.92)
    int[] c = {1, 2, 4, 6, 3, 2, 1};
    for (int r = 0; r < c.length; r++) p.add(r, r, c[r]);
    int[] va = p.valueArea(0.68);
    // POC=3. Сверху 3, снизу 4 -> вниз (10). Сверху 3, снизу 2 -> вверх (13 >= 12.92).
    check("VA poc", va[0] == 3);
    check("VA val", va[1] == 2);
    check("VA vah", va[2] == 4);

    RowProfile t = new RowProfile();
    int[] d = {2, 3, 5, 3, 2};   // 15, 68% = 10.2
    for (int r = 0; r < d.length; r++) t.add(r, r, d[r]);
    int[] vt = t.valueArea(0.68);
    // равенство 3/3 -> вверх (8); сверху 2, снизу 3 -> вниз (11)
    check("VA tie goes up: val", vt[1] == 1);
    check("VA tie goes up: vah", vt[2] == 3);
  }

  /** Пятница 27.11.2026, RTH, квадраты 1 п. — счёт TPO снят со скриншота профиля MotiveWave (VA 7261–7320, POC 7284). */
  static void valueAreaFridayScreenshot() {
    int[] top = {2,2,2,2,2,2,2,2,2,2,2,2,2,3,3,3,3,3,3,3,4,4,4,4,4,4,4,5,5,5,4,4,5,5,5,5,6,5,5,5,4,4,
        3,3,3,3,3,3,3,3,3,3,3,3,2,2,3,3,3,3,3,3,3,3,3,3,3,3,2,2,3,2,2,1,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,2,1,1,1,1};
    RowProfile p = new RowProfile();
    for (int i = 0; i < top.length; i++) p.add(7320 - i, 7320 - i, top[i]);
    int[] va = p.valueArea(0.68);
    check("Friday POC 7284", va[0] == 7284);
    check("Friday VAH = top 7320", va[2] == 7320);
    check("Friday VAL 7261..7264 (MW 7261)", va[1] >= 7261 && va[1] <= 7264);
  }

  static void pocTieBreak() {
    RowProfile p = new RowProfile();
    p.add(10, 20, 1);
    p.add(12, 12, 1);
    p.add(18, 18, 1);
    // максимумы на 12 и 18; центр 15 — равноудалены -> нижняя
    check("POC tie -> lower", p.pocRow() == 12);
    p.add(17, 17, 1);
    p.add(17, 17, 1);
    check("POC single max", p.pocRow() == 17);
  }

  static void gridSquares() {
    Grid g = new Grid(1.0);   // ES: 4 тика = квадрат 1 п.
    check("grid low 7284.75 -> 7284", g.lowRow(7284.75) == 7284);
    check("grid low 7285.00 -> 7285", g.lowRow(7285.00) == 7285);
    check("grid high 7285.00 prints in 7285", g.highRow(7285.00, 7284.00) == 7285);
    check("grid high 7284.75 stays in 7284", g.highRow(7284.75, 7284.00) == 7284);
    check("grid high 7285.25 -> 7285", g.highRow(7285.25, 7284.00) == 7285);
    check("grid flat bar 7285.00", g.highRow(7285.00, 7285.00) == 7285);
    check("tVAH line = top edge of square", g.price(LevelType.TVAH, 7320) == 7321.0);
    check("tVAL line = bottom edge of square", g.price(LevelType.TVAL, 7261) == 7261.0);
    check("tPOC line = square price", g.price(LevelType.TPOC, 7284) == 7284.0);
  }

  // --- правило перекрытия ---

  /** Сессия-источник: профиль 100..110, TPOC на 105 (ровно). */
  static Session origin() {
    Session s = new Session(0, 1000);
    s.addTpoPeriod(0, 100, 100, 110);
    s.addTpoPeriod(100, 200, 103, 107);
    s.addTpoPeriod(200, 300, 104, 106);
    s.addTpoPeriod(300, 400, 105, 105);
    return s;
  }

  static NakedLevel tpoc(List<NakedLevel> levels) {
    for (NakedLevel l : levels) if (l.type == LevelType.TPOC) return l;
    throw new AssertionError("no TPOC");
  }

  static List<NakedLevel> run(List<Session> sessions, int minPrints) {
    boolean[] complete = new boolean[sessions.size()];
    complete[0] = true;   // уровни даёт только первая сессия
    return LevelEngine.run(sessions, complete, 0.68, minPrints, EnumSet.of(LevelType.TPOC));
  }

  static void singlePrintDoesNotCover() {
    Session a = origin();
    check("origin TPOC = 105", tpoc(run(List.of(a), 2)).row == 105);
    Session b = new Session(1000, 2000);
    b.addTpoPeriod(1000, 1100, 120, 125);
    b.addTpoPeriod(1100, 1200, 95, 121);   // одиночный проход через 105
    b.addTpoPeriod(1200, 1300, 90, 98);
    NakedLevel l = tpoc(run(List.of(a, b), 2));
    check("single print: naked", l.isNaked());
    check("single print: 1 pass", l.singlePrintPasses == 1);
  }

  static void singlePrintsInSeveralSessionsDoNotCover() {
    List<Session> list = new ArrayList<>(List.of(origin()));
    for (int k = 1; k <= 3; k++) {
      Session s = new Session(k * 1000L, k * 1000L + 1000);
      s.addTpoPeriod(k * 1000L, k * 1000L + 100, 101, 109);   // по одному принту в каждой сессии
      s.addTpoPeriod(k * 1000L + 100, k * 1000L + 200, 111, 115);
      list.add(s);
    }
    NakedLevel l = tpoc(run(list, 2));
    check("3 sessions x single print: naked", l.isNaked());
    check("3 sessions x single print: 3 passes", l.singlePrintPasses == 3);
  }

  static void twoPrintsInOneSessionCover() {
    Session a = origin();
    Session b = new Session(1000, 2000);
    b.addTpoPeriod(1000, 1100, 104, 108);   // 1-й принт
    Session c = new Session(2000, 3000);
    c.addTpoPeriod(2000, 2100, 99, 106);    // 1-й принт
    c.addTpoPeriod(2100, 2200, 110, 112);
    c.addTpoPeriod(2200, 2300, 105, 109);   // 2-й принт в той же сессии -> гасит
    c.addTpoPeriod(2300, 2400, 100, 108);
    NakedLevel l = tpoc(run(List.of(a, b, c), 2));
    check("2 prints: covered", !l.isNaked());
    check("2 prints: at end of 2nd print period", l.coveredAt == 2300);
    check("2 prints: in session c", l.coveredInSession == 2000);
    check("2 prints: survived 1 single print before", l.singlePrintPasses == 1);
  }

  static void oneAndOneAcrossSessionsDoNotAdd() {
    Session a = origin();
    Session b = new Session(1000, 2000);
    b.addTpoPeriod(1900, 2000, 104, 106);   // последний период сессии b
    Session c = new Session(2000, 3000);
    c.addTpoPeriod(2000, 2100, 104, 106);   // первый период сессии c
    NakedLevel l = tpoc(run(List.of(a, b, c), 2));
    check("1+1 across sessions: still naked", l.isNaked());
  }

  static void minPrintsOneIsClassicNaked() {
    Session a = origin();
    Session b = new Session(1000, 2000);
    b.addTpoPeriod(1000, 1100, 120, 125);
    b.addTpoPeriod(1100, 1200, 95, 121);
    NakedLevel l = tpoc(run(List.of(a, b), 1));
    check("minPrints=1: covered at first touch", l.coveredAt == 1200);
  }

  static void currentSessionCoversButGivesNoLevels() {
    Session a = origin();
    Session live = new Session(1000, 2000);
    live.addTpoPeriod(1000, 1100, 105, 106);
    live.addTpoPeriod(1100, 1200, 104, 105);
    boolean[] complete = {true, false};
    List<NakedLevel> l = LevelEngine.run(List.of(a, live), complete, 0.68, 2, EnumSet.allOf(LevelType.class));
    check("live session: levels only from origin", l.stream().allMatch(x -> x.sessionStart == 0));
    check("live session: TPOC covered live", !tpoc(l).isNaked() && tpoc(l).coveredAt == 1200);
  }

  static void check(String name, boolean ok) {
    if (ok) passed++;
    else {
      failed++;
      System.out.println("FAIL: " + name);
    }
  }
}
