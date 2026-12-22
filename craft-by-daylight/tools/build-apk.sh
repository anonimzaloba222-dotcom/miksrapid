#!/bin/sh
# Сборка подписанного APK без Gradle.
# Нужны: ANDROID_BUILD_TOOLS (build-tools 34), ANDROID_JAR (platform 34), JDK 17+.
set -e
cd "$(dirname "$0")/.."
: "${ANDROID_BUILD_TOOLS:?укажите путь к build-tools}"
: "${ANDROID_JAR:?укажите путь к android.jar}"
KEYSTORE="${KEYSTORE:-build/release.keystore}"
KEYPASS="${KEYPASS:-craftbydaylight}"
tools/build-web.sh
rm -rf build/apk && mkdir -p build/apk/classes build/apk/dex
"$ANDROID_BUILD_TOOLS/aapt2" compile --dir android/res -o build/apk/res.zip
"$ANDROID_BUILD_TOOLS/aapt2" link -o build/apk/unsigned.apk -I "$ANDROID_JAR" --manifest android/AndroidManifest.xml -A www build/apk/res.zip
javac -nowarn -g:none --release 8 -classpath "$ANDROID_JAR" -d build/apk/classes $(find android/java -name '*.java')
"$ANDROID_BUILD_TOOLS/d8" --release --min-api 24 --lib "$ANDROID_JAR" --output build/apk/dex $(find build/apk/classes -name '*.class')
(cd build/apk/dex && zip -q ../unsigned.apk classes.dex)
"$ANDROID_BUILD_TOOLS/zipalign" -f -p 4 build/apk/unsigned.apk build/apk/aligned.apk
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storepass "$KEYPASS" -keypass "$KEYPASS" -alias cbd -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Craft by Daylight"
fi
"$ANDROID_BUILD_TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-pass "pass:$KEYPASS" --out build/CraftByDaylight.apk build/apk/aligned.apk
"$ANDROID_BUILD_TOOLS/apksigner" verify build/CraftByDaylight.apk
echo "готово: build/CraftByDaylight.apk"
