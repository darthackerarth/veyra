# Troubleshooting

| Symptom | What to check |
| --- | --- |
| Android shows no receiver | Confirm both devices are on the same reachable LAN. On Windows, use the dashboard and [LAN diagnostics](WINDOWS_INSTALLATION.md#rede-e-diagnóstico). On Linux, check Avahi via `systemctl is-active avahi-daemon` and `avahi-browse -rt _veyra._tcp`. Enter the IP manually when multicast is unavailable. |
| Manual address times out | Check the address in the desktop Devices tab. On Linux, verify the listener with `ss -ltn '( sport = :49735 )'`. Guest Wi-Fi, VLANs, VPN routes and client isolation can block direct connections. Allow access through the local firewall only for the intended interface and network. |
| IPv6 disabled | Set the desktop bind to `0.0.0.0:49735` and use its IPv4 address manually. With a specific bind address, the desktop does not advertise across all interfaces. |
| Pairing rejected | Generate a new code, enter the entire invite, and verify that the address belongs to the same receiver. Check both device clocks. |
| Receiver refused a paired phone | Check the paired PC and the revocation state. Forget the device on the phone before pairing with a replacement desktop certificate. |
| Floating control shows no media | Confirm system overlay and notification listener access. Play one active media session. If the source only supplies a title or provides a protected window, use the share sheet. |
| Interrupted upload | Keep the receiver folder and settings unchanged. Return to the Android app and choose **Resume file**. If storage is full, free space before retrying. |
| A file does not open | Check the receiving folder. On Windows, check the selected receiver folder, the file extension, your default video player and the grant for the paired phone. On Linux, install mpv and confirm the selected file. |
| mpv or a website starts at the beginning | A timestamp in a shared URL is preserved. A YouTube session timestamp is applied only when an eligible session provides a supported URL and usable position. |

On the same machine, `hostname -I` lists addresses to help identify the intended interface. Veyra does not expose a local web console. Keep receiver output private if running the Rust binary directly.

### Windows disconnects before pairing

If the first TLS handshake aborts on Windows, confirm that the running daemon includes commit `6e01e64`. From a source checkout with Rust and Python 3.12, run the following in PowerShell.

```powershell
cargo build --locked --target x86_64-pc-windows-msvc
python tests/end_to_end/lan.py target/x86_64-pc-windows-msvc/debug/veyra-daemon.exe --benchmark
```

This test creates temporary state on loopback. It deliberately delays the first TLS handshake. A passing result isolates the local receiver from discovery and external firewall configuration. Keep certificate checks and firewall protection enabled.
