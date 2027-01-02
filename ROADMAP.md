# Roadmap

The [current alpha](PROJECT_STATE.md) targets Android and Windows 11 x64 on a private LAN. Linux remains an interoperability target.

1. Complete [physical acceptance](docs/ACCEPTANCE_03.md), including installer upgrades, private firewall scope, tray operation, revocation, DHCP changes and interrupted transfers.
2. Record foreground service behavior under Doze and OEM battery policies. Test the floating control, tile and share sheet by app version in the [compatibility matrix](docs/COMPATIBILITY.md).
3. Measure delivery, OS opening and playback separately over Wi-Fi and Ethernet. Evaluate authenticated progressive streaming and browser integration after LAN reliability is established.
4. Review signing, secure storage and release evidence before distributing an alpha. Additional desktop and mobile platforms follow later.

Bluetooth Classic and BLE are suspended. Gesture directions use explicit mappings.
