# Veyra

**Swipe. Send. Continue.**

[GitHub · darthackerarth/veyra](https://github.com/darthackerarth/veyra)

Veyra sends links and files from Android to Windows or Linux over the local network. Pair once, then use the Android share sheet or the optional floating gesture control. External gestures require a compatible media session. An accepted open request does not confirm playback.

[Português brasileiro](README.pt-BR.md) · [Architecture](docs/ARCHITECTURE.md) · [Protocol](docs/PROTOCOL.md) · [Test report](docs/TEST_REPORT.md) · [Roadmap](ROADMAP.md)

## Veyra 0.3 alpha

Windows and Android quick handoff are in validation in the [draft pull request](https://github.com/darthackerarth/veyra/pull/1). See [Windows installation](docs/WINDOWS_INSTALLATION.md), [app compatibility](docs/COMPATIBILITY.md), and [physical acceptance](docs/ACCEPTANCE_03.md).

## Development status

See [current builds and validation](PROJECT_STATE.md). The steps below cover Linux. For Windows 11 use the [Windows guide](docs/WINDOWS_INSTALLATION.md).

## Quick start

1. Install the [.deb or source build](docs/LINUX_INSTALLATION.md). Launch **Veyra** from the menu as a normal user.
2. [Install the Android debug APK or build it from source](docs/ANDROID_INSTALLATION.md). Connect the phone and Linux machine to the same network.
3. On Linux, select **New pairing code**. On Android, select the discovered receiver or enter its local IP address, paste the complete invitation and tap **Pair**. Transfer the invitation privately within two minutes.
4. From a phone browser, select **Share → Veyra** and tap **Send**. To send a local video, select it through **Choose file** or share it from a file manager.
5. On Linux, open **Activity** and select the received item. Web links use the system browser. For available audio and video, install mpv and confirm **Open selected**.

To send by gesture, select the destination in Veyra, assign a swipe direction, double tap the gesture panel and swipe within three seconds. Use the distance slider to calibrate. Change auto-opening, receive directory and file limit in the desktop's **Settings**.

## Build and security

- [Kali and Linux installation](docs/LINUX_INSTALLATION.md)
- [Android build, permissions and installation](docs/ANDROID_INSTALLATION.md)
- [Windows](docs/WINDOWS_INSTALLATION.md), [macOS](docs/MACOS_INSTALLATION.md) and [iOS](docs/IOS_INSTALLATION.md) platform status
- [Development and verification](docs/DEVELOPMENT.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Threat model](docs/THREAT_MODEL.md) and [responsible disclosure](SECURITY.md)

Author · Arthur Moreira da Silva (`darthackerarth`)

License · [MIT](LICENSE)
