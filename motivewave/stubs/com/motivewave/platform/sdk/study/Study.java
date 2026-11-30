// ЗАГЛУШКА для проверки компиляции без MotiveWave. Не входит в сборку.
package com.motivewave.platform.sdk.study;

import com.motivewave.platform.sdk.common.*;
import com.motivewave.platform.sdk.common.desc.*;
import com.motivewave.platform.sdk.draw.Figure;
public abstract class Study {
  public void initialize(Defaults d){}
  protected SettingsDescriptor createSD(){return new SettingsDescriptor();}
  public Settings getSettings(){return null;}
  public void clearState(){}
  protected void calculate(int index, DataContext ctx){}
  protected void calculateValues(DataContext ctx){}
  public void onBarUpdate(DataContext ctx){}
  public void onBarClose(DataContext ctx){}
  public void addFigure(Figure f){} public void clearFigures(){} public void beginFigureUpdate(){} public void endFigureUpdate(){}
}
