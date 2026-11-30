// ЗАГЛУШКА для проверки компиляции без MotiveWave. Не входит в сборку.
package com.motivewave.platform.sdk.common;

public interface DataContext {
  DataSeries getDataSeries(); DataSeries getDataSeries(BarSize bs); Instrument getInstrument(); long getCurrentTime();
}
