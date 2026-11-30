// ЗАГЛУШКА для проверки компиляции без MotiveWave. Не входит в сборку.
package com.motivewave.platform.sdk.common;

public interface Instrument {
  float getTickSize();
  double round(double price);
  long getStartOfDay(long time, boolean rth);
  long getEndOfDay(long time, boolean rth);
  void forEachTick(long start, long end, boolean loadTicks, TickOperation op);
}
