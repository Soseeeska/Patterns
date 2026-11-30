#!/usr/bin/env bash
# Сборка студии для MotiveWave.
#
#   ./build.sh /path/to/mwave_sdk.jar   -> build/SinglePrintLevels.jar (класть в MotiveWave Extensions/lib)
#   ./build.sh --check                  -> компиляция против заглушек SDK + тесты ядра + прогон на ES из data/
set -euo pipefail
cd "$(dirname "$0")"
RELEASE=17   # MotiveWave 6.x/7.x работает на Java 17+

if [[ "${1:-}" == "--check" ]]; then
  rm -rf build/check && mkdir -p build/check/stubs build/check/main build/check/test
  javac --release $RELEASE -encoding UTF-8 -d build/check/stubs $(find stubs -name '*.java')
  javac --release $RELEASE -encoding UTF-8 -cp build/check/stubs -d build/check/main $(find src -name '*.java')
  javac --release $RELEASE -encoding UTF-8 -cp build/check/main -d build/check/test $(find test -name '*.java')
  java -cp build/check/main:build/check/test com.patterns.mw.CoreTest
  if [[ -f ../data/ES_30m_RTH.csv ]]; then
    java -cp build/check/main:build/check/test com.patterns.mw.EsReplay ../data/ES_30m_RTH.csv 0.25 build/es_replay 60
  fi
  exit 0
fi

SDK="${1:?укажите путь к mwave_sdk.jar (обычно в папке установки MotiveWave: lib/ или Contents/Java/)}"
rm -rf build/classes && mkdir -p build/classes
javac --release $RELEASE -encoding UTF-8 -cp "$SDK" -d build/classes $(find src -name '*.java')
jar cf build/SinglePrintLevels.jar -C build/classes .
echo "OK: build/SinglePrintLevels.jar"
