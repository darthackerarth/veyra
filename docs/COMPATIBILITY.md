# Compatibility

| Platform or feature | State | Verification |
| --- | --- | --- |
| Kali Linux amd64 receiver | Compiles and packages | Rust integration tests and local DEB inspection |
| Linux desktop GUI | Implemented | Hosted Ubuntu runner passed TCP and GUI smoke tests. Kali build and package validated locally. |
| Android sender, minimum API 29, target API 35 | APK and AAB built in CI | Lint and compilation passed. Physical phone tests pending. |
| Debian, Fedora, Arch | Candidate Linux platforms | Individual builds and desktop validation pending |
| Windows 10/11, macOS, iOS | Planned | No builds or platform support claim |
| LAN mDNS/DNS-SD and manual IP | Implemented in source | Physical discovery and IPv4/IPv6 interoperability pending |
| TLS 1.3, pinning, pairing, checksummed resume | Verified at protocol level | Rust integration suite over real TLS records |
| BLE and Bluetooth Classic | Planned | No GATT or Classic transport |
| Chromium-family and Firefox extensions | Planned | No native messaging or browser extension build |

See the [hosted Linux and Android build](https://github.com/darthackerarth/veyra/actions/runs/53175727291) for job details.

## Media integrations

The product currently implements generic link and file handling. The rows below classify the code path available to each provider. Provider-specific opening results require a physical or browser run before any vendor compatibility claim.

| Content source | Integration classification | Behavior | Test status |
| --- | --- | --- | --- |
| YouTube, Vimeo, Twitch | URL opening | Sends the shared URL including a timestamp if the URL already contains one | Generic URLs at protocol level |
| Instagram, TikTok, Spotify | URL opening | Hands the shared HTTP(S) URL to the target browser | Individual services pending |
| Netflix, Prime Video, Disney+ | URL opening | Existing browser session or normal provider sign-in | Individual services pending |
| Generic HTML5 video | URL opening | Opens the page. Playback time capture and restore require the planned extension | Generic URLs at protocol level |
| Local files, images and documents | Partial support | Transfers bytes and validates SHA-256. Other apps can open files from the receiving folder | File and integrity tests at protocol level |
| Local audio and video | Partial support | Transfers bytes and supports confirmed mpv launch on Linux | File tests at protocol level. Video playback pending |
| Protected streams and third-party session migration | Not supported | Uses authorized links and the browser's existing session | Outside current integration |

No adapter imports third-party credentials or accesses protected streams. App-owned OAuth integration, browser profile selection and content continuation after sign-in are future work.
