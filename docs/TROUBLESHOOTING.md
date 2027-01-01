# Troubleshooting

| Symptom | What to check |
| --- | --- |
| Android shows no receiver | Confirm both devices are on the same reachable LAN. Check Avahi via `systemctl is-active avahi-daemon` and `avahi-browse -rt _veyra._tcp`. Enter the IP manually when multicast is unavailable. |
| Manual address times out | Check the address in the desktop Devices tab. Verify the listener with `ss -ltn '( sport = :49735 )'`. Guest Wi-Fi, VLANs, VPN routes and client isolation can block direct connections. Allow access through the local firewall only for the intended interface and network. |
| IPv6 disabled | Set the desktop bind to `0.0.0.0:49735` and use its IPv4 address manually. With a specific bind address, the desktop does not advertise across all interfaces. |
| Pairing rejected | Generate a new code, enter the entire invite, and verify that the address belongs to the same receiver. Check both device clocks. |
| Receiver refused a paired phone | Check the paired PC and the revocation state. Forget the device on the phone before pairing with a replacement desktop certificate. |
| Interrupted upload | Keep the receiver folder and settings unchanged. Return to the Android app and choose **Resume file**. If storage is full, free space before retrying. |
| A file does not open | Check the receiving folder. To play allowlisted audio and video from Veyra, install mpv and confirm the selected file. |
| mpv or a website starts at the beginning | A timestamp explicitly shared inside a URL is preserved. The source app's current time and playback state are not read. |

On the same machine, `hostname -I` lists addresses to help identify the intended interface. Veyra does not expose a local web console. Keep receiver output private if running the Rust binary directly.
