# Veyra 0.3.0-alpha verification

[Run 53242298080](https://github.com/darthackerarth/veyra/actions/runs/53242298080) at `c3f657d` passed seven Rust integration tests per target, Clippy, Linux formatting, the Linux Tk smoke test, Android lint/build, Kotlin retry tests and an Android 15 emulator install with the opt-in service still in foreground after HOME. Windows packaged the app but the installed background agent did not start listening. The earlier three-argument callback raises ValueError in pystray 0.19.5. The replacement in `7808d7f` dispatched all four commands with the local dummy backend.

Cargo audit with warnings denied scanned 102 dependencies against 1,729 advisories. The lockfile pins rustls 0.23.49, rustls-webpki 0.103.17, serde_json 1.0.158, url 2.5.9 and serde, serde_core and serde_derive 1.0.230. Android OSV checked 149 Maven coordinates with zero findings. These checks supersede the dependency findings in the historical report below for this graph only.

## Loopback baseline at c3f657d

Each row uses the same 100 sequential URL offers per platform. Fresh includes TCP, TLS 1.3, pin verification, HELLO and authentication. Authenticated starts just before MEDIA_OFFER. Both stop at TRANSFER_COMPLETE. No browser or playback time is included.

| Runner and build | Start | p50 ms | p95 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| Windows Server 2025 debug | Fresh | 50.58 | 55.03 | 56.25 |
| Windows Server 2025 debug | Authenticated | 0.34 | 0.37 | 0.42 |
| Ubuntu 24.04 release | Fresh | 25.06 | 25.29 | 26.38 |
| Ubuntu 24.04 release | Authenticated | 0.16 | 0.19 | 0.20 |

One 1 MiB transfer including a deliberate 100 ms interruption, resume and SHA-256 verification took 250 ms on Windows and 156 ms on Linux. Build profiles differ. Do not extrapolate to physical LAN throughput. No physical acceptance or battery measurements were obtained. See [physical procedure](ACCEPTANCE_03.md).

## Historical local alpha candidate

Environment: Kali Linux Rolling amd64, Rust 1.99.0, OpenSSL 3.6.4, Python 3.14 and Tk 8.6. The workspace allowed a release build from the cached Rust dependency graph. TCP socket creation, outbound DNS, and graphical display access were restricted.

| Check | Result | Evidence |
| --- | --- | --- |
| Rust formatting | Passed | `cargo fmt --all --check` |
| Rust static analysis | Passed | `cargo clippy --locked --offline --all-targets -- -D warnings` |
| Integration over real rustls TLS 1.3 | 7 passed | `cargo test --locked --offline` |
| Build and DEB validation | Passed | Offline release build, package control and archive inspection, extraction, checksum, and Rust dependency inventory |
| Python and shell syntax | Passed | `python3 -m py_compile`, shell syntax validation |
| Protocol schemas, workflow YAML and Android resource identifiers | Passed | JSON Schema Draft 2020-12, YAML parsing, XML parsing and source resource reference check |
| Credential scan | Passed | Staged-tree scanner found no known credential patterns. Build output and private state are excluded from Git. |
| TCP loopback suite | Blocked | AF_INET socket creation raised `EPERM` |
| Desktop Tk smoke test | Blocked | Tk could not connect to the X server, including Xvfb |
| X.509 / TLS engine in the Android client | Pending | No Gradle, Android SDK, ADB, emulator or physical device |
| APK and AAB | Not generated locally | Build script stopped at the missing Gradle prerequisite |
| Physical Android–Linux test and mDNS | Pending | Requires a phone, reachable network and desktop |
| RustSec advisory audit | Not executed | `cargo-audit` and the advisory database unavailable in this workspace |
| Wi-Fi throughput, discovery latency and battery | Not measured | TCP and physical-device constraints |
| Release workflow | Configured | Release remains gated on physical Android–Linux tests |

## Hosted CI verification for Veyra

The [Veyra identity validation run](https://github.com/darthackerarth/veyra/actions/runs/53175727291) passed the Ubuntu Linux build, unit and integration tests, real TCP/TLS loopback, and Tk smoke test. The Android job passed lint, compiled the debug APK and unsigned release AAB, and uploaded both, with checksums, in the [Android CI artifact](https://github.com/darthackerarth/veyra/actions/runs/53175727291/artifacts/18414819114). These results cover the build and receiver tests. Testing on a physical Android phone remains pending.

The [RustSec audit](https://github.com/darthackerarth/veyra/actions/runs/53175727291/job/164667766318) exited with nine advisory findings in the locked `rustls`, `rustls-webpki`, `serde_json` and `url` dependencies, and three warnings for yanked Serde packages. No dependency versions were changed during the identity update. This run produced test builds and no alpha release.

## Integration coverage

1. Full certificate pin, TLS 1.3 negotiation, random device credential, token rejection, revocation, single-use invite and absence of the invite text from captured TLS records.
2. URL delivery, idempotent retry, conflict with a changed URL, scheme and embedded credential validation.
3. File resume after reopening receiver state, content hash verification, reset after corruption and completed receipt replay.
4. Version rejection, traversal rejection, bad offsets, conflicting metadata and explicit cancellation.
5. Frame limits, strict object shapes and deterministic malformed-input coverage. Dedicated coverage-guided fuzzing is pending.
6. Empty file transfer and rejection of an existing destination without overwrite.
7. Interruption inside a raw chunk and rejection of concurrent writes with the same transfer identity.

The first implementation's parser test exposed that Serde accepted extra fields on unit variants. Those variants were changed to empty structs, and the regression test passed on the final implementation. The package inspection also caught a restrictive staging root mode and missing minimum glibc version. The packaging script now sets the correct mode and derives the minimum version from the compiled binary.

## Security review and hardware acceptance

Internal review covered remote input bounds, credential lifetime, pinning before sending secrets, no-shell subprocess launch, connection quotas and file finalization. Revocation, traversal, bad credentials, wrong pins, duplicate requests and integrity are covered by tests. Linux identity storage uses access-controlled private files. No external audit, penetration test or RustSec scan has been completed. [STRIDE threat model](THREAT_MODEL.md)

Before marking the alpha release ready, build the APK from the release commit, install it on a physical phone, and check discovery appearance and disappearance, manual IP reconnect, paired and revoked states, URL open, video upload, post-upload playback, resuming after switching Wi-Fi off and on, cancellation, and manual IP binding with IPv4 and IPv6. Confirm the swipe calibration and feedback on an actual touch screen. Record device models and OS releases, the DEB and APK hashes, wire compatibility and remaining failures.

## Windows packaging after the tray migration

[Windows job 164883817896](https://github.com/darthackerarth/veyra/actions/runs/53243442686/job/164883817896) passed on Windows Server 2025 at `8d82603`. The Win32 test creates the hidden window and injects messages with mocked menu selections. The installed EXE test pairs, reloads the pinned identity, launches in background, brings the window forward through a second instance, closes the window and sends a URL. One sample reached delivery at 47 ms and returned the OS opening receipt at 235 ms from connection start. Uninstall preserved identity. The MSI installed and uninstalled silently. The portable ZIP was generated but not launched. pip-audit reported no known vulnerabilities for the pinned Windows runtime requirements. This does not cover the full packaging toolchain.

The Android emulator in that run could not find the switch by text. Commit `41be14a` uses a resource ID and expands the emulator viewport to avoid swipe interception. This test covers service activation and HOME only.

## Verified build 41be14a

[Run 53244116915](https://github.com/darthackerarth/veyra/actions/runs/53244116915) passed Linux, Windows, Android, RustSec, OSV and Android 15 emulator jobs. Publication was skipped. The emulator activated the foreground service through the UI and verified its state after HOME. The [emulator screenshot](https://github.com/darthackerarth/veyra/actions/runs/53244116915/artifacts/18444126411) predates viewport resizing. No Android-to-Windows physical transfer was tested.

| 100 URL receipts per runner, ms | p50 | p95 | p99 |
| --- | ---: | ---: | ---: |
| Windows debug, fresh | 51.74 | 69.03 | 70.86 |
| Windows debug, authenticated | 0.44 | 0.54 | 0.58 |
| Linux release, fresh | 25.10 | 25.40 | 25.49 |
| Linux release, authenticated | 0.10 | 0.15 | 0.19 |

One verified resumed MiB took 297 ms on Windows and 154 ms on Linux, including interruption. A separate installed EXE sample delivered at 47 ms and reported OS acceptance at 219 ms. The MSI installation and removal passed.

SHA-256 from CI manifests for extracted files of this run only. Later builds can differ, particularly APKs with ephemeral test keys.

```text
85281a38285c28d1fac89856bd1a08b73b562c8cf09fbd07a50162f81361b775  Veyra-Portable-x64.zip
85c3563038b02f865d0f3b607d7b416bda0080560ccd8b09cc603804a2677c87  Veyra-Setup-x64.exe
ec6defa673aa1e312d4f34e2f2eb9704630bf9e2c0b648c4a6385c41df59fa24  veyra-windows-desktop.cdx.json
6e8628b5867e419bbbe3186f8964a8f7c59b42bf0add8a370fae7caeff30384d  veyra-windows-rust.cdx.json
c0c17df24d9a8455a2382782d8a29296f501694705a69e3740f39c883ff4a8fd  Veyra-x64.msi
33f8e34e08274c28283e2d612319d52caf713e75a56cf8d198460bec317389bb  veyra-0.3.0-alpha-debug.apk
e192eb36597be09e460c97972b0b7051a6890a5f0036ce872dceb850ff4f0552  veyra-0.3.0-alpha-unsigned.aab
49c09cfb0aebe2a23132ca0e2eac5d24c4ea90129322891a8a952585bec4beb1  veyra_0.3.0~alpha_amd64.deb
```
