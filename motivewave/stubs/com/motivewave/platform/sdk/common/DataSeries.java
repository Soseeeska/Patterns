// ЗАГЛУШКА для проверки компиляции без MotiveWave. Не входит в сборку.
package com.motivewave.platform.sdk.common;

public interface DataSeries {
  int size(); long getStartTime(int i); long getEndTime(int i);
  float getHigh(int i); float getLow(int i); long getVolume(int i);
}
