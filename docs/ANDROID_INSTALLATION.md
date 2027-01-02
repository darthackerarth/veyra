# Android installation

## Install the CI test build

Download and extract the Android artifact from the [0.3 pull request checks](https://github.com/darthackerarth/veyra/pull/1/checks). Install `veyra-0.3.0-alpha-debug.apk` via the Android package installer or with `adb install -r veyra-0.3.0-alpha-debug.apk`. The ZIP also contains the unsigned app bundle and file checksums. Device testing is still required for an alpha release.

## Build from source

The app targets Android SDK 35 and uses Android 10 / API 29 as its minimum. Building requires JDK 17, Gradle 8.13, Android SDK Platform 35 and Build Tools 35.0.0. Obtain the tools from their official distributors. The Gradle binary checksum is pinned in [CI](../.github/workflows/ci.yml).

```sh
export JAVA_HOME=/absolute/path/to/jdk-17
export ANDROID_HOME=/absolute/path/to/android-sdk
export PATH="$JAVA_HOME/bin:/absolute/path/to/gradle-8.13/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
sdkmanager 'platforms;android-35' 'build-tools;35.0.0' platform-tools
./scripts/build-android.sh
adb install -r dist/veyra-0.3.0-alpha-debug.apk
```

Use `sdkmanager --licenses` if the SDK reports an unaccepted license. Android Studio can alternatively open `apps/android` with the specified Gradle installation and SDK. Enable developer options and USB debugging to use ADB, then authorize the computer when prompted. On-device installation of a trusted debug APK can use the system package installer if your policy permits it. The build script stages the branded APK, AAB and checksum file in `dist/`. The debug APK is signed by Gradle with a development key. The release AAB is unsigned and needs an owner-managed signing flow before distribution.

The Android receiver picker uses DNS-SD while Veyra is visible. The opt-in quick handoff service also resolves DNS-SD in the background and attempts reconnection using the paired pin. The app declares network access and Wi-Fi multicast access, and uses the system Share Sheet and the document picker. It uses file access granted by the selected content provider. File names are sanitized when staged. One file can be pending at a time and requires free local storage for its staged copy. Sending can pause if the OS destroys the app process, and a successfully staged file remains resumable.

See the [quick start](../README.md) to pair and test sending. Use **Check connection** to verify the paired address, or **Update address** after selecting or entering the new address. After changing a desktop's certificate, revoke or forget the old pairing and enter a new invite. Consult Android's local network policy when updating the target SDK. [Android local network protection](https://developer.android.com/privacy-and-security/local-network-permission)

## Quick handoff

Open **Quick handoff** in the Android app. Switch on **Keep Veyra ready in the background**, allow notifications, grant floating window permission and enable access to active media sessions in Android Settings. Switch on **Show floating control** if you want to activate with a double tap. You can also add the **Arm Veyra** tile or use the notification action to display the temporary control.

Play media in an eligible app, double tap Veyra's floating control and swipe from the purple indicator. When several computers are paired, assign a direction to each under **Gestures**. A received confirmation reports delivery and may also report an accepted desktop open request. If the app supplies no usable identifier, invoke **Share → Veyra** from the source app. The foreground notification includes an explicit stop action and an action to retry a staged quick-handoff file.

Consult the [compatibility matrix](COMPATIBILITY.md) and [physical acceptance procedure](ACCEPTANCE_03.md).
