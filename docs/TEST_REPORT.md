# Test report — local alpha candidate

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
