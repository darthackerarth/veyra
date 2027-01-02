# Changelog

## 0.3.0-alpha

- Use the native Windows notification area and update zeroconf to 0.154.1. Remove Pillow and pystray from the desktop runtime.

- Restore blocking I/O on accepted Windows sockets before the timed TLS handshake.
- Recheck Android discovery results during bounded retries with exponential backoff and jitter.
- Measure loopback URL receipt percentiles before and after connection setup.

- Windows x64 desktop agent, tray and optional login startup.
- Android foreground service, authorized floating control, directional selection and media-session resolver.
- Local opening receipts for previously authorized Windows senders, with file integrity verification.
- Windows installers and CI, cross-platform SHA-256 manifests, dependency inventories and audit gates.
- Physical Android and Windows 11 validation remains a release criterion.

## Unreleased — 0.1.0-alpha candidate

- Adopt the Veyra product identity across the CLI, packages, app identifiers, DNS-SD service and pairing invitations.
- Add the Linux receiver in Rust and desktop management in Tk.
- Add the Kotlin Android client for LAN discovery, pairing, Share Sheet input and in-app directional gestures.
- Define Veyra Protocol v1, certificate pinning, device revocation and resumable file transfers.
- Add Debian packaging, CI definitions, interoperability tests and the protocol and security documentation.
