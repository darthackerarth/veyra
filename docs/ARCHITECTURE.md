# Architecture

```mermaid
flowchart LR
    Share[Android Share Sheet or document picker] --> Activity[Android activity and in-app gestures]
    Activity --> Android[Android TLS client]
    Android --> KeyStore[(Android Keystore)]
    Android --> Outbox[(Private staging)]
    Avahi[Desktop Avahi publisher] -. DNS-SD hints .-> Activity
    Android == Pinned TLS 1.3 over TCP ==> Core[Rust receiver]
    Core --> Trust[(Private identity and peer verifiers)]
    Core --> Inbox[(Staging and receiving directory)]
    Core -->|Private subprocess pipes| GUI[Tk desktop]
    GUI --> History[(SQLite receipt history)]
    GUI --> Browser[System browser]
    GUI --> MPV[mpv on explicit confirmation]
```

The two endpoints are separate applications. The Linux receiver accepts one operation per TLS connection, and the Android activity initiates outbound sessions. The Rust library separates framing and validation, identity and TLS configuration, and the transfer state machine. The Linux binary supervises network concurrency and passes typed events to the desktop. Python owns Avahi advertisement, SQLite history and process launches. Android owns the authorized content URI, encrypted trust records, file staging and swipe mappings. There is no cloud dependency or telemetry.

The Kotlin project intentionally uses platform APIs and no app-level third-party runtime SDK beyond Kotlin. AGP 8.9.2 and Gradle 8.11.1 are pinned together. Android Keystore provides AES-GCM encryption for the serialized peer store. The JSSE provider negotiates TLS and checks the exact certificate pin before any application message is sent.

The Rust receiver uses rustls with the ring provider, Serde JSON, URL parsing with the `url` crate, and subtle for constant-time comparisons. OpenSSL generates the initial P-256 certificate and key. The choice uses the locally available toolchain and ecosystem primitives with no custom cryptographic algorithms. Ring is under security-only maintenance by the rustls team, and dependency review should track provider options. [RustSec maintenance advisory](https://rustsec.org/advisories/RUSTSEC-2025-0007.html)

Tk was selected for the first Linux build because this Kali environment already had Python/Tk and lacked WebKitGTK and network access for Tauri dependencies. The local process boundary keeps the receiver callable from a future desktop client. The unified core crate has modules for distinct responsibilities and can be split once a second consumer needs them. Linux-specific pieces include the local private-directory permission check, Avahi, atomic hard links and launch commands. macOS, Windows and iOS need native implementation and testing.

## Component names

| Component | Current form |
| --- | --- |
| `veyra-core` | Rust workspace crate |
| `veyra-protocol`, `veyra-security` | Framing and identity modules within `veyra-core` |
| `veyra-discovery` | Avahi publisher and Android DNS-SD client |
| `veyra-transport`, `veyra-media` | TLS and receive logic in the Rust crate, with Android sending and media input |
| `veyra-desktop` | Tk desktop application |
| `veyra-android` | Kotlin Android project |
| `veyra-cli`, `veyra-daemon` | Linux entry point `veyra` and Rust receiver binary |
| `veyra-ios` | Planned iOS application |

Default runtime locations are `~/.local/state/veyra` and `~/Veyra`. The state directory can be changed with `XDG_STATE_HOME`. No root privileges are needed to run the application.
