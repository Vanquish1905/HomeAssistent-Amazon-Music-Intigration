#!/bin/bash
# Builds play-search-helper.apk. Usage: build.sh <build-tools folder> <android.jar> <keystore>
# The keystore is not in the repository. Keep it: updates need the same one.
set -e
BT="$1"; JAR="$2"; KEY="$3"; cd "$(dirname "$0")"; rm -rf build; mkdir -p build/classes
[ -f "$KEY" ] || keytool -genkeypair -keystore "$KEY" -storepass android -keypass android -alias helper \
  -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Play Search Helper"
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -o build/unsigned.apk build/res.zip
javac -nowarn --release 11 -cp "$JAR" -d build/classes src/de/homemusic/playsearch/*.java
java -cp "$BT/lib/d8.jar" com.android.tools.r8.D8 --release --min-api 26 --lib "$JAR" --output build build/classes/de/homemusic/playsearch/*.class
(cd build && jar uf unsigned.apk classes.dex)
"$BT/zipalign" -f 4 build/unsigned.apk build/aligned.apk
java -jar "$BT/lib/apksigner.jar" sign --ks "$KEY" --ks-pass pass:android --out build/play-search-helper.apk build/aligned.apk
java -jar "$BT/lib/apksigner.jar" verify build/play-search-helper.apk && echo "Built: build/play-search-helper.apk"
