# Development and verification

The source layout has two frontends under `apps/`, a Rust workspace under `crates/`, protocol JSON schemas under `protocol/`, and test suites under `tests/`. Review wire changes in both the Kotlin and Rust code.

```sh
cargo fmt --all --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo build --release --locked
python3 tests/end_to_end/lan.py target/release/veyra-daemon
xvfb-run -a python3 tests/end_to_end/desktop.py
python3 scripts/check-secrets.py
cargo audit --deny warnings
```

The Rust integration suite exercises genuine TLS using a byte pipe and a real filesystem and can run on hosts that limit network access. The Python loopback suite requires local TCP sockets and is a reference interoperable client for the actual receiver binary. It reports exit 77 when the environment blocks TCP. The GUI smoke test needs a graphical session or Xvfb and a receiver that can listen on loopback.

## Throughput

Reproduce a local transfer of 64 MiB (including connection, interruption, resume and verification):

```sh
python3 tests/end_to_end/lan.py target/release/veyra-daemon --mib 64 --benchmark
```

Record the hardware, filesystem, network, runtime, sample size and release commit. Use physical Android hardware for real LAN and battery measurements. Loopback measures receiver and client throughput independent of wireless performance.

## Distribution

CI checks Rust formatting and static analysis, scans the staged tree for common secret formats, runs RustSec audits and Linux tests, builds a DEB, runs Android lint/build, and collects a debug APK, unsigned AAB, dependency inventory and checksums. The CycloneDX file covers the resolved Rust graph for the Linux target. Android Maven dependencies and Windows Python and Rust components have separate inventories. OS components require separate review. Review CI logs and inspect the actual artifacts. The alpha workflow requires the tag, passing jobs and a maintainer's explicit physical test confirmation. It creates a prerelease.

The Rust lockfile captures the selected registry checksums. CI pins the Gradle archive and GitHub Actions commits. Android build dependency verification and dependency updates need review when preparing distribution. Keep keystores and signing credentials outside the repository.
