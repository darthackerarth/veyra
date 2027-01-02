# Architecture

```mermaid
flowchart LR
    Source[Share Sheet or authorized media session] --> Android[Android UI and Global Gesture Engine]
    Overlay[Optional purple overlay and Quick Settings tile] --> Android
    Android --> Service[Foreground service and transfer outbox]
    Service --> KeyStore[(Android Keystore)]
    Discovery[DNS-SD on physical LAN] -. addresses .-> Service
    Service == Pinned TLS 1.3 ==> Core[Rust receiver]
    Core --> Inbox[(Verified media and receipt state)]
    Core <-->|Inherited stdio pipes| GUI[Tk session agent]
    GUI --> Browser[Default browser or Windows media player]
    GUI --> Tray[Windows tray and startup]
```

The Windows Tk agent runs in the signed-in user's session and owns the native tray menu, settings, authorizations and browser/player requests. Closing the window withdraws it. A session-scoped mutex prevents duplicate agents, and small named events signal show or quit. The Rust child uses a scoped filesystem lock for state and the inbox. The agent and child exchange JSON on inherited pipes. No network-accessible management endpoint is exposed. Windows starts from the current user's Run entry when authorized and the receiver runs with the user's privileges.

On Windows the Rust process generates a P-256 identity with rcgen and uses Windows DPAPI to store the private key for the current user. The stable certificate and the verifier directory stay in the user's profile. On Linux the identity uses an OpenSSL-generated P-256 key and private Unix permissions. Publication uses verified same-volume hard links. On Windows, filesystem recovery relies on file flush and NTFS behavior because the Unix directory sync does not carry over. Both use rustls TLS 1.3 and the AWS-LC provider, with existing full-certificate pinning and device verifier formats.

Windows advertisement uses DNS-SD on addresses reported for active physical adapters and periodically rechecks them after network changes. Linux keeps its Avahi publisher. Android uses NSD candidates and the stored numeric IP as fallback. The suffix in the advertised instance is a discovery hint. Authentication and receipts stay scoped to the pinned endpoint and paired sender.

The Android Global Gesture Engine has explicit states from `IDLE` through activation, resolution, `ARMED`, directional selection and `TRANSFERRING`. `DELIVERED` follows the authenticated receipt and `OPENED` follows an accepted OS launch request. Timeout and errors go to `CANCELLED` and `FAILED` and return to idle after feedback. The foreground service owns the floating window, listens for Wi-Fi/Ethernet changes and holds a separate resumable outbox. The media resolver checks only a uniquely playing session, prefers an explicit usable identifier and falls back to the existing Share Sheet flow. Current URLs live in the desktop session’s memory. The disk history stores file paths and transfer types.

See [protocol semantics](PROTOCOL.md), [application compatibility](COMPATIBILITY.md) and [physical acceptance](ACCEPTANCE_03.md).

Direction assignments are user preferences. Wi-Fi addresses, signal strength and handset orientation do not supply a physical target position. UWB would require supported ranging hardware, permission and a product-specific calibration step on both sides. For large files, resumption preserves verified progress. Starting playback while a file is still arriving would need a separately authorized player integration that consumes integrity-checked segments. The alpha opens a file once it has completed verification.

The listener polls in nonblocking mode. Each accepted socket explicitly switches to blocking I/O before rustls starts. The worker sets read and write timeouts against its existing deadlines. This separation matters on Winsock, where accepted sockets inherit listener mode.

Android quick handoff stages a file once and preserves its offer ID during bounded transport retries. Each attempt reads a fresh immutable discovery snapshot and authenticates against the stored pin. A matching DNS-SD name alone grants no trust. Delivery ends retries. The optional opening query uses a separate connection and cannot undo a successful receipt.
