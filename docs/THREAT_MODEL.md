# Threat model

Scope includes a hostile device on the same LAN, a rogue DNS-SD announcement, an unauthenticated remote TCP peer, and a trusted phone offering hostile inputs. The user transferring an invite, Android's private app sandbox, and the Linux user session are trust boundaries. The recipient's browser, media player and filesystem are external dependencies.

| STRIDE | Scenario | Control and residual exposure |
| --- | --- | --- |
| Spoofing | Fake discovery or receiver | Out-of-band full certificate pin and TLS proof of possession. A stolen invitation can be raced during its short lifetime. |
| Tampering | Modified TLS traffic, file, URL, or paths | TLS 1.3, exact SHA-256 and length, restricted path names, fixed schema, bounded frames and no-overwrite publication. A trusted peer can legitimately submit malicious content. |
| Repudiation | Recipient disputes an event | Local receipts and bounded history support diagnosis. Receipts are authenticated on the transport, without transferable signatures. |
| Information disclosure | LAN observation or local credential access | TLS, no telemetry, Android Keystore AES-GCM, Linux key file and state permissions, receiver stores token verifiers. LAN discovery reveals the service and port. Launching a URL contacts its destination. |
| Denial of service | Connection flood, huge offers or partials | Connection and per-IP limits, deadlines, single-use invite, chunk and pending storage bounds. Distributed clients can occupy all slots and completed files can exhaust disk. |
| Elevation of privilege | Command execution through an offered URL or file | Application runs unprivileged, offers allow only web URLs, subprocesses use argument arrays, and files never auto-open. Explicit confirmed playback uses mpv for allowlisted audio/video file extensions. Decoders remain exposed to malicious media. |

## Key and privacy details

- Linux stores its private identity as a mode-0600 PEM within an owned mode-0700 directory. This is a fallback, with no Linux Secret Service integration or independent at-rest encryption. Same-account compromise can read the desktop private key. Re-pair when rotating a desktop identity. Revoke a phone if its credentials may have been copied.
- Android Keystore protects the peer store key. Hardware backing depends on the device. The app excludes data from backup and never imports browser or app credentials.
- Network/application errors omit URLs, names, credentials and upload bytes from diagnostic logs. File names and local paths are saved in local receiver history. URLs remain in the desktop UI process memory, and are sent from receiver to UI on private subprocess stdout. A headless receiver emits the same events and should keep stdout local and private.
- TLS disables early data. An authenticated peer can repeat a request with a new transfer ID. Duplicate suppression for URLs is bounded and process-local. File receipts persist until maintenance expires them. Key compromise, peer compromise, DNS privacy, antivirus scanning and browser session integrity are outside these mechanisms.
- Directory writes assume the inbox and its parent path are under the local user's control. Do not configure a receiving directory whose parent can be modified by an untrusted user.

See [test evidence](TEST_REPORT.md) for review coverage and [reporting](../SECURITY.md) for private disclosure.
