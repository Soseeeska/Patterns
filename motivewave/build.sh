#!/usr/bin/env bash
# Сборка SP Naked Levels для MotiveWave: dist/SpLevels-<VERSION>.jar
#   ./build.sh                                (против sdk-stubs/, как TPO Zones)
#   MW_SDK=/путь/к/mwave_sdk.jar ./build.sh   (с настоящим SDK; он скомпилирован под Java 24 — нужен javac 24+)
#   ./build.sh --check                        (тесты ядра и прогон на data/ES_30m_RTH.csv)
# sdk-stubs/ — заглушки SDK из TPO Zones: сигнатуры сняты с класса, собранного настоящим SDK. Индикатор вызывает только
# их. В jar заглушки не попадают. Классы в jar лежат в пакете версии (patterns.splevels → patterns.splevels.v1_4), чтобы
# jar разных версий не подменяли друг друга в MotiveWave. Байткод — Java 21.
set -euo pipefail
cd "$(dirname "$0")"
VERSION=1.4
PKG="patterns.splevels.v${VERSION//./_}"
JAVAC="${JAVAC:-javac}"

if [[ "${1:-}" == "--check" ]]; then
  rm -rf build/check && mkdir -p build/check/main build/check/test
  "$JAVAC" --release 21 -encoding UTF-8 -d build/check/main $(find src -name '*.java' ! -name 'SpLevelsStudy.java')
  "$JAVAC" --release 21 -encoding UTF-8 -cp build/check/main -d build/check/test $(find test -name '*.java')
  java -cp build/check/main:build/check/test patterns.splevels.CoreTest
  [[ -f ../data/ES_30m_RTH.csv ]] && java -cp build/check/main:build/check/test patterns.splevels.EsReplay ../data/ES_30m_RTH.csv 0.25 build/es_replay 60
  exit 0
fi

STAMP="$(date +%F) $(git rev-parse --short HEAD 2>/dev/null || echo nogit)$(git diff --quiet HEAD -- . 2>/dev/null || echo -dirty)"
SDK="${MW_SDK:-lib/mwave_sdk.jar}"
rm -rf build/classes build/src build/stubs && mkdir -p build/classes build/src dist
for f in src/patterns/splevels/*.java; do
  sed -e "s/^package patterns\.splevels;/package ${PKG};/" \
      -e "s/static final String BUILD = \"dev\";/static final String BUILD = \"${STAMP}\";/" "$f" > "build/src/$(basename "$f")"
done
grep -q "BUILD = \"${STAMP}\"" build/src/SpLevelsStudy.java || { echo "не подставилась сборка в SpLevelsStudy.BUILD"; exit 1; }
if [ -f "$SDK" ]; then
  CP="$SDK"
else
  echo "нет $SDK — сборка против sdk-stubs/"
  mkdir -p build/stubs
  "$JAVAC" --release 21 -d build/stubs $(find sdk-stubs -name '*.java')
  CP=build/stubs
fi
"$JAVAC" --release 21 -encoding UTF-8 -cp "$CP" -d build/classes build/src/*.java
JAR="dist/SpLevels-${VERSION}.jar"
jar --create --file "$JAR" -C build/classes .
echo "$JAR  ($PKG, сборка $STAMP)"
