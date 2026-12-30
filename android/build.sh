#!/usr/bin/env bash
# Builds build/terman.apk with plain SDK tools: no Gradle, no libraries. Needs JDK 17+ and Android SDK 36.
# Signing: TERMAN_KEYSTORE / TERMAN_KEYPASS for a release, otherwise the local debug key.
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-$HOME/Android/Sdk}"; BT="$SDK/build-tools/36.0.0"; JAR="$SDK/platforms/android-36/android.jar"
command -v javac >/dev/null || export JAVA_HOME="$HOME/jdk-21" PATH="$HOME/jdk-21/bin:$PATH"
APK=build/terman${TERMAN_PORT:+-test}.apk OUT=build/apk${TERMAN_PORT:+-test}; rm -rf "$OUT"; mkdir -p "$OUT/classes" "$OUT/dex" "$OUT/gen"
# The tests build one for their own port and name it apart: TERMAN_PORT
mkdir -p "$OUT/res/values"; cp -r res/. "$OUT/res/"; printf '<resources><integer name="port">%d</integer></resources>\n' "${TERMAN_PORT:-8557}" > "$OUT/res/values/port.xml"
"$BT/aapt2" compile --dir "$OUT/res" -o "$OUT/res.zip"
"$BT/aapt2" link -o "$OUT/unsigned.apk" "$OUT/res.zip" -I "$JAR" --manifest AndroidManifest.xml --java "$OUT/gen"
javac -source 8 -target 8 -Xlint:-options -Xlint:-deprecation -bootclasspath "$JAR" -cp "$BT/core-lambda-stubs.jar" -d "$OUT/classes" \
  $(find src "$OUT/gen" -name '*.java')
"$BT/d8" --release --min-api 30 --lib "$JAR" --output "$OUT/dex" $(find "$OUT/classes" -name '*.class')
jar -uf0M "$OUT/unsigned.apk" -C "$OUT/dex" classes.dex
"$BT/zipalign" -f 4 "$OUT/unsigned.apk" "$OUT/aligned.apk"
export PC_PASS="${TERMAN_KEYPASS:-android}"
"$BT/apksigner" sign --ks "${TERMAN_KEYSTORE:-$HOME/.android/debug.keystore}" --ks-pass env:PC_PASS --key-pass env:PC_PASS \
  --out "$APK" "$OUT/aligned.apk"
echo "built $PWD/$APK ($(stat -c %s "$APK") bytes)"
