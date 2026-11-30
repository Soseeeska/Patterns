@echo off
rem Сборка студии на Windows: build.bat "C:\Program Files\MotiveWave\lib\mwave_sdk.jar"
setlocal enabledelayedexpansion
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: build.bat "path\to\mwave_sdk.jar"
  exit /b 1
)
if exist build\classes rmdir /s /q build\classes
mkdir build\classes
set SOURCES=
for /r src %%f in (*.java) do set SOURCES=!SOURCES! "%%f"
javac --release 17 -encoding UTF-8 -cp "%~1" -d build\classes %SOURCES% || exit /b 1
jar cf build\SinglePrintLevels.jar -C build\classes . || exit /b 1
echo OK: build\SinglePrintLevels.jar
