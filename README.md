# Veyra

**Swipe. Send. Continue.**

[GitHub · darthackerarth/veyra](https://github.com/darthackerarth/veyra)

Gesture-driven, secure, cross-platform media handoff over local networks and Bluetooth.

Veyra sends links and files from an Android phone to a Linux desktop over the local network. Pair the two devices, share a link or choose a file, then send it with a button or an in-app directional swipe. The receiver can open web links in the desktop's existing browser session, and you can play received audio and video with mpv.

[Português brasileiro](README.pt-BR.md) · [Architecture](docs/ARCHITECTURE.md) · [Protocol](docs/PROTOCOL.md) · [Test report](docs/TEST_REPORT.md) · [Roadmap](ROADMAP.md)

## Veyra 0.3 alpha

Windows and Android quick handoff are in validation in the [draft pull request](https://github.com/darthackerarth/veyra/pull/1). See [Windows installation](docs/WINDOWS_INSTALLATION.md), [app compatibility](docs/COMPATIBILITY.md), and [physical acceptance](docs/ACCEPTANCE_03.md).

## Development status

The Linux amd64 receiver was built and packaged on Kali. GitHub Actions passed the Linux TCP and GUI tests and built an [Android debug APK and unsigned AAB](https://github.com/darthackerarth/veyra/actions/runs/53175727291/artifacts/18414819114). Physical Android–Linux validation is pending. Check [Compatibility](docs/COMPATIBILITY.md) for verified behavior and current limits.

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
