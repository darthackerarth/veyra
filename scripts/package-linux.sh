#!/bin/sh
set -eu
umask 022
cd "$(dirname "$(realpath "$0")")/.."

for tool in cargo dpkg-deb dpkg install python3 objdump rustc; do
    command -v "$tool" >/dev/null || { echo "Missing dependency: $tool" >&2; exit 1; }
done
cargo build --release --locked "$@"

version=$(sed -n 's/^version = "\([^"]*\)"/\1/p' crates/veyra-core/Cargo.toml)
deb_version=$(printf '%s' "$version" | tr - '~')
arch=$(dpkg --print-architecture)
core="${CARGO_TARGET_DIR:-target}/release/veyra-daemon"
objdump -T "$core" > /dev/null
libc_min=$(objdump -T "$core" | awk 'match($0, /GLIBC_[0-9.]+/) { print substr($0, RSTART+6, RLENGTH-6) }' | sort -V | tail -n 1)
if [ -z "$libc_min" ]; then
    echo "Could not determine the glibc dependency." >&2
    exit 1
fi
target=$(rustc -vV | sed -n 's/^host: //p')
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || echo 0)}
export SOURCE_DATE_EPOCH
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT HUP INT TERM
chmod 0755 "$stage"
install -d "$stage/DEBIAN"
cat > "$stage/DEBIAN/control" <<CONTROL
Package: veyra
Version: $deb_version
Section: net
Priority: optional
Architecture: $arch
Maintainer: Arthur Moreira da Silva <darthackerarth@users.noreply.github.com>
Depends: libc6 (>= $libc_min), libgcc-s1, python3 (>= 3.10), python3-tk, openssl (>= 3.0), xdg-utils, iproute2
Recommends: avahi-daemon, avahi-utils
Suggests: mpv
Homepage: https://github.com/darthackerarth/veyra
Description: Receive web links and files securely over a local network
 Desktop receiver for the Veyra media handoff protocol.
CONTROL
install -Dm755 "$core" "$stage/usr/lib/veyra/veyra-daemon"
install -Dm644 apps/desktop/veyra_desktop.py "$stage/usr/lib/veyra/veyra_desktop.py"
install -Dm755 packaging/linux/veyra "$stage/usr/bin/veyra"
install -Dm644 packaging/linux/org.veyraapp.Veyra.desktop "$stage/usr/share/applications/org.veyraapp.Veyra.desktop"
install -Dm644 assets/veyra.svg "$stage/usr/share/icons/hicolor/scalable/apps/org.veyraapp.Veyra.svg"
install -Dm644 LICENSE "$stage/usr/share/doc/veyra/copyright"
cargo metadata --locked --format-version 1 --filter-platform "$target" "$@" > "$stage/metadata.json"
python3 scripts/collect-notices.py "$stage/usr/share/doc/veyra/licenses" < "$stage/metadata.json"
mkdir -p dist
python3 scripts/linux-sbom.py < "$stage/metadata.json" > dist/veyra-linux.cdx.json
rm "$stage/metadata.json"
find "$stage" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
artifact="dist/veyra_${deb_version}_${arch}.deb"
dpkg-deb --root-owner-group --build "$stage" "$artifact"
(cd dist && sha256sum "$(basename "$artifact")" > "$(basename "$artifact").sha256")
