#!/bin/sh
# Builds derelict.apk. Needs: aapt apksigner zipalign dalvik-exchange android-sdk-platform-23 (Ubuntu), a JDK.
# Usage: android/build.sh [output.apk]   (KEYSTORE=path to reuse a signing key, so updates install over the old app)
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(realpath -m "${1:-$ROOT/derelict.apk}")
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
KEYSTORE=$(realpath -m "${KEYSTORE:-$ROOT/android/debug.keystore}")
W=$(mktemp -d)
mkdir -p "$W/classes" "$W/root/assets"
javac -nowarn --release 8 -cp "$JAR" -d "$W/classes" "$ROOT"/android/java/app/derelict/*.java
dalvik-exchange --dex --output="$W/root/classes.dex" "$W/classes"
aapt package -f -M "$ROOT/android/AndroidManifest.xml" -S "$ROOT/android/res" -I "$JAR" \
  --min-sdk-version 24 --target-sdk-version 34 -F "$W/base.apk"
# Added with zip, not aapt: aapt silently unpacks *.gz assets.
cp -r "$ROOT/index.html" "$ROOT/src" "$ROOT/assets" "$W/root/assets/"
"${PYTHON:-python3}" "$ROOT/android/shrink.py" "$W/root/assets/assets"  # needs numpy + pillow
(cd "$W/root" && zip -q -r "$W/base.apk" classes.dex && zip -q -r -0 "$W/base.apk" assets)
zipalign -f 4 "$W/base.apk" "$W/aligned.apk"
[ -f "$KEYSTORE" ] || keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android \
  -alias key -keyalg RSA -keysize 2048 -validity 10000 -dname CN=Derelict
apksigner sign --ks "$KEYSTORE" --ks-pass pass:android --out "$OUT" "$W/aligned.apk"
apksigner verify "$OUT"
rm -rf "$W"
ls -lh "$OUT"
