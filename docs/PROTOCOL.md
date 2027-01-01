# Veyra Protocol v1

Veyra v1 peers use a `veyra1:` invitation and need to pair with the Veyra receiver before sending. The versioned schemas define JSON shape, and the rules below define the byte limits and the connection state. Both endpoints use one request–response operation per TLS connection. The default TCP port is 49735.

- [Client request schema](../protocol/schemas/v1-request.json)
- [Receiver response schema](../protocol/schemas/v1-response.json)

## Discovery and transport

DNS-SD uses `_veyra._tcp.local.`. The instance name is `Veyra <12 hex digits>` using the first digits of the certificate SHA-256 fingerprint. Windows can append its sanitized host name. TXT fields are `v=1` and `caps=url,file`. Address, port, instance name and capabilities from DNS-SD are hints. Trust is established through a full certificate pin obtained from the owner. The advertised suffix helps identify a human-selected server. It is never treated as an authentication factor.

TCP is wrapped in TLS 1.3. The receiver presents a single, stable DER X.509 certificate. The sender checks its validity and SHA-256 DER fingerprint against the value in the invite or encrypted trust store. TLS verifies proof of possession of the certificate private key. TLS session early data is disabled. No plaintext or legacy TLS fallback is defined.

Each JSON frame is a 4-byte, unsigned, big-endian length followed by 1 to 16,384 bytes of UTF-8 JSON. The frame is a single object. The receiver rejects unknown fields and invalid shapes. A valid `FILE_CHUNK` request is immediately followed by exactly `length` raw bytes inside TLS. The sender may write the frame and chunk together, then waits for `TRANSFER_PROGRESS`.

## Session state

```mermaid
sequenceDiagram
    participant A as Android
    participant D as Desktop
    A->>D: TLS 1.3 with pinned certificate
    A->>D: HELLO v1
    D-->>A: HELLO v1
    alt Pairing
        A->>D: PAIR_REQUEST code + label
        D-->>A: PAIR_RESPONSE device + token
    else Authenticated operation
        A->>D: AUTH_RESPONSE device + token
        D-->>A: CAPABILITIES
        A->>D: MEDIA_OFFER
        alt URL or already completed file
            D-->>A: TRANSFER_COMPLETE
        else New or partial file
            D-->>A: MEDIA_ACCEPT offset
            loop Until declared size
                A->>D: FILE_CHUNK and raw bytes
                D-->>A: TRANSFER_PROGRESS offset
            end
            A->>D: TRANSFER_COMPLETE
            D-->>A: TRANSFER_COMPLETE or ERROR
        end
    end
```

1. `HELLO` carries integer `version`. Both sides require version 1. The receiver answers `VERSION_OR_HELLO` for a structurally valid request in the wrong state or with another representable version, then closes. Future versions require explicit negotiation.
2. Pairing invites use `veyra1:<64 lowercase hex fingerprint>:<32 lowercase hex code>`. The receiver binds the code to the pinned channel, expires it after 120 seconds, allows eight attempts per invite, and consumes it on success. The user transfers this string through a trusted channel. The Android label is UTF-8, 1–96 bytes, contains visible text and excludes control characters.
3. Pairing returns a random 128-bit device ID and 256-bit bearer token as lowercase hex. Device identity for the sender is the bearer credential inside pinned TLS. The receiver persists its SHA-256 verifier and checks it in constant time. `AUTH_RESPONSE` authenticates; an explicit application nonce or challenge is unnecessary for this bearer-over-TLS v1 design. Revocation removes the verifier and is checked before subsequent chunks and commit.
4. `CAPABILITIES` advertises the local receiver's `file_max` in bytes and `chunk_max` of 262,144 bytes. After authentication, a sender can issue one `MEDIA_OFFER`, `CANCEL` or `PING`. A valid ping yields `PONG`. An optional `open_status: true` advertises the additional status query.
5. `MEDIA_OFFER.id` is a sender-generated 128-bit identifier in 32 lowercase hex characters, scoped to an authenticated device. A URL offer has a web URL at most 4,096 UTF-8 bytes. HTTP and HTTPS are allowed. Userinfo, control characters and backslashes are rejected. The receiver hands a normalized URL to the desktop, then returns `TRANSFER_COMPLETE`. The last 1,024 URL IDs are remembered in memory and bound to their normalized URL hashes. A same-ID retry gets the previous receipt within that window.
6. File offers carry `name`, `size` and a 64-character lowercase hex SHA-256 of exactly the offered bytes. Names must be 1–140 UTF-8 bytes and may not begin with a dot, end with a dot or space, or include slashes, backslashes, colons, Windows-reserved punctuation, control characters or Unicode directional overrides/isolates. The Linux default per-file maximum is 1 GiB, adjustable from 1 MiB to 16 GiB. The Android staging cap is 1 GiB.
7. The receiver identifies pending state by device ID and transfer ID. A repeated file offer must match the original metadata. The cursor is the current staged file length. Chunks must start at that cursor, contain 1–262,144 bytes and fit in the offered total. Each acknowledgment follows a local chunk write and sync. An interrupted wire chunk does not advance the cursor. End-of-transfer requires exactly the advertised size, including for an empty file.
8. Receiver hashes the staged file before commit. A mismatch truncates staged bytes and returns `INTEGRITY`. A successful file is published via same-filesystem hard link without overwriting an existing path. A receipt is synced before acknowledgement. The file name is prefixed with device and transfer IDs. Repeated completed file offers give a receipt without writing another file while receipt state exists.
9. After `TRANSFER_COMPLETE`, a client can authenticate a new connection and send `OPEN_STATUS` with the original transfer ID if the receiver advertised the capability. `OPEN_RESULT` is scoped to the authenticated sender and contains `accepted`, `skipped`, `failed`, `pending` or `unknown`. The receiver waits up to two seconds for the desktop agent. `accepted` means an OS launch request was accepted. The status cache holds up to 1,024 entries in memory and is cleared when the receiver restarts.
10. `CANCEL` is sent over a fresh authenticated connection with the transfer ID. It deletes partial receiver state if no transfer currently owns it. A completed destination is kept. Dropping a connection preserves staged bytes for resume.

## Limits and errors

The receiver allows eight simultaneous TLS sockets and two per originating IP, 64 trusted peers, up to 4,096 staging and receipt entries and outstanding declared staging bytes up to twice the file limit. Finished files count against free disk space. The receiver prunes partials older than seven days and receipts older than 30 days when it reserves a new transfer. A completed file remains in the inbox when its receipt expires. Keep the same transfer ID only for a retry of the same content.

The Rust network process applies 15 seconds of idle timeout, 15 seconds for the TLS handshake, up to 40 seconds between application responses, and a two-hour absolute session limit. The Android client uses a six-second connection timeout, a 15-second read timeout, and a single automatic retry for socket or EOF failures. The client can reopen a paired address or update it after an authenticated ping.

An `ERROR` frame contains a machine-readable `code`. In particular, `BUSY` means the same transfer is in progress, `AUTH_DENIED` means credentials were refused, `BAD_CHUNK_OR_STATE` means an invalid frame for the active transfer, and `STAGING_LIMIT` means declared staging capacity or entry count was exceeded. Malformed frames, uncaught storage errors, inactive peers and exhausted socket slots can close the connection.

A delivery receipt confirms local handoff or completed file storage. A separate opening receipt reports whether the desktop agent accepted a launch request. A YouTube timestamp is encoded in the URL when available. Confirmed playback, pause and playback control require a dedicated player integration. Unsupported agents can continue using the original v1 request set.
