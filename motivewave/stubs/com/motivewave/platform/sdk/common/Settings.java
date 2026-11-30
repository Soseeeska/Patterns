// ЗАГЛУШКА для проверки компиляции без MotiveWave. Не входит в сборку.
package com.motivewave.platform.sdk.common;

public interface Settings {
  Integer getInteger(String key); boolean getBoolean(String key, boolean def); BarSize getBarSize(String key); PathInfo getPath(String key);
}
