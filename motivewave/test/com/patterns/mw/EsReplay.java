package com.patterns.mw;

import com.patterns.mw.core.LevelEngine;
import com.patterns.mw.core.LevelType;
import com.patterns.mw.core.NakedLevel;
import com.patterns.mw.core.Session;

import java.io.IOException;
import java.io.PrintWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Прогон ядра на 30m-барах ES из data/ (без MotiveWave).
 *
 * Аргументы: csv tick outDir [sessions]
 * Пишет outDir/profiles.csv (tPOC/tVAL/tVAH по дням — для сверки с Python)
 * и outDir/levels.csv (все уровни последних sessions сессий и где их перекрыли).
 * Объёмный профиль тут приближённый: объём 30m-бара размазан по его диапазону.
 */
public final class EsReplay {
  static final ZoneId TZ = ZoneId.of("Europe/Berlin");
  static final DateTimeFormatter IN = DateTimeFormatter.ofPattern("yyyyMMdd HHmmss");
  static final DateTimeFormatter OUT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm");

  public static void main(String[] args) throws IOException {
    Path csv = Path.of(args[0]);
    double tick = Double.parseDouble(args[1]);
    Path out = Path.of(args[2]);
    int window = args.length > 3 ? Integer.parseInt(args[3]) : 60;
    Files.createDirectories(out);

    Map<String, Session> byDate = new LinkedHashMap<>();
    for (String line : Files.readAllLines(csv)) {
      String[] f = line.split(",");
      if (f.length < 6) continue;
      String date = f[0].substring(0, 8);
      long t = LocalDateTime.parse(f[0], IN).atZone(TZ).toInstant().toEpochMilli();
      double hi = Double.parseDouble(f[2]), lo = Double.parseDouble(f[3]), vol = Double.parseDouble(f[5]);
      Session s = byDate.computeIfAbsent(date, d -> new Session(t, t + 24L * 3600_000));
      int lr = (int) Math.round(lo / tick), hr = (int) Math.round(hi / tick);
      s.addTpoPeriod(t, t + 30 * 60_000, lr, hr);
      if (vol > 0) s.volume.spread(lr, hr, vol);
    }
    List<String> dates = new ArrayList<>(byDate.keySet());
    List<Session> sessions = new ArrayList<>(byDate.values());

    try (PrintWriter w = new PrintWriter(out.resolve("profiles.csv").toFile())) {
      w.println("date,tpoc,tval,tvah");
      for (int i = 0; i < sessions.size(); i++) {
        int[] va = sessions.get(i).tpo.valueArea(0.70);
        w.printf("%s,%s,%s,%s%n", dates.get(i), va[0] * tick, va[1] * tick, va[2] * tick);
      }
    }

    int from = Math.max(0, sessions.size() - window);
    List<Session> win = sessions.subList(from, sessions.size());
    boolean[] complete = new boolean[win.size()];
    java.util.Arrays.fill(complete, true);
    List<NakedLevel> levels = LevelEngine.run(win, complete, 0.70, 2, EnumSet.allOf(LevelType.class));

    Map<Long, String> dateOf = new LinkedHashMap<>();
    for (int i = 0; i < sessions.size(); i++) dateOf.put(sessions.get(i).start, dates.get(i));
    int naked = 0, survivedSp = 0, nakedAfterSp = 0;
    try (PrintWriter w = new PrintWriter(out.resolve("levels.csv").toFile())) {
      w.println("session,type,price,draw_from,covered_at,covered_session,sp_passes");
      for (NakedLevel l : levels) {
        w.printf("%s,%s,%s,%s,%s,%s,%d%n", dateOf.get(l.sessionStart), l.type.label, l.row * tick,
            fmt(l.drawFrom), l.isNaked() ? "" : fmt(l.coveredAt),
            l.isNaked() ? "" : dateOf.get(l.coveredInSession), l.singlePrintPasses);
        if (l.isNaked()) naked++;
        if (l.singlePrintPasses > 0) survivedSp++;
        if (l.isNaked() && l.singlePrintPasses > 0) nakedAfterSp++;
      }
    }
    System.out.printf("sessions=%d, window=%d, levels=%d, naked=%d, survived single print=%d (still naked %d)%n",
        sessions.size(), win.size(), levels.size(), naked, survivedSp, nakedAfterSp);
  }

  static String fmt(long ms) {
    return OUT.format(Instant.ofEpochMilli(ms).atZone(TZ));
  }
}
