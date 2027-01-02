# Linux installation

## Kali Linux amd64

From the project root, install the package built on Kali:

```sh
(cd dist && sha256sum -c 'veyra_0.3.0~alpha_amd64.deb.sha256')
sudo apt install ./dist/veyra_0.3.0~alpha_amd64.deb
veyra
```

Optional audio and video player:

```sh
sudo apt install mpv
```

Use `veyra` as an ordinary user. Run `veyra --help` for CLI usage or `veyra daemon STATE_DIR RECEIVE_DIR BIND_ADDRESS MAX_FILE_MIB` to start the receiver without the desktop window. If automatic discovery is unavailable, enter the Linux IP address shown in the app and TCP port 49735 on Android. Using `sudo` for APT allows package installation. The application and build scripts run independently of root.

## Build the package on Kali

Install a Rust toolchain at least 1.91, then use the distribution's own repositories.

```sh
sudo apt update
sudo apt install build-essential dpkg-dev python3 python3-tk openssl xdg-utils iproute2 avahi-utils avahi-daemon
cargo test --locked
./scripts/package-linux.sh
sudo apt install ./dist/veyra_0.3.0~alpha_amd64.deb
```

Use the architecture in the package filename if building on a different CPU. The package links against the build host's runtime libraries. Kali was the local build environment. Debian and Ubuntu runners require verification against their own builds. Fedora and Arch packaging is planned.

To run from source:

```sh
cargo build --release --locked
VEYRA_DAEMON="$PWD/target/release/veyra-daemon" python3 apps/desktop/veyra_desktop.py
```

The current build requires no Node.js, Tauri or WebKitGTK. A future Tauri port needs Rust, Node.js and the distribution's WebKitGTK development package. BlueZ is relevant when a BLE transport is implemented. Veyra uses the system Avahi service for DNS-SD when available. The scripts do not change services or firewall settings.
