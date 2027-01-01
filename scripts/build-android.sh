#!/bin/sh
set -eu
project=$(realpath "$(dirname "$(realpath "$0")")/..")
cd "$project/apps/android"

gradle_version=$(gradle --version 2>/dev/null | awk '/^Gradle [0-9]/ { print $2 }')
if [ "$gradle_version" != "8.13" ]; then
    echo "Install Gradle 8.13 and place it on PATH." >&2
    exit 1
fi
if [ -z "${ANDROID_HOME:-}" ] && [ ! -f local.properties ]; then
    echo "Set ANDROID_HOME or configure the SDK in Android Studio." >&2
    exit 1
fi
gradle --no-daemon --no-build-cache --console=plain :app:lintDebug :app:assembleDebug :app:bundleRelease :app:veyraDependencyInventory "$@"

version=$(sed -n 's/^[[:space:]]*versionName = "\([^"]*\)"/\1/p' app/build.gradle.kts)
test -n "$version"
mkdir -p "$project/dist"
install -m 0644 app/build/outputs/apk/debug/app-debug.apk "$project/dist/veyra-$version-debug.apk"
install -m 0644 app/build/outputs/bundle/release/app-release.aab "$project/dist/veyra-$version-unsigned.aab"
(cd "$project/dist" && sha256sum "veyra-$version-debug.apk" "veyra-$version-unsigned.aab" > veyra-android.SHA256SUMS)
python3 "$project/scripts/android-audit.py" app/build/reports/veyra-dependencies.tsv "$version" \
    --sbom "$project/dist/veyra-android.cdx.json"
install -m 0644 app/build/reports/veyra-dependencies.tsv "$project/dist/veyra-android-dependencies.tsv"
