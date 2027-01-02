"""Install the Android artifact and verify the opt-in service survives HOME."""
from pathlib import Path
import re
import subprocess
import sys
import time
from xml.etree import ElementTree

PACKAGE = "org.veyraapp"


def adb(*args):
    return subprocess.check_output(["adb", *args], timeout=45, text=True)


def main(apk):
    adb("install", "-r", apk)
    adb("shell", "pm", "grant", PACKAGE, "android.permission.POST_NOTIFICATIONS")
    started = adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity")
    assert "Status: ok" in started, started

    for step in range(12):
        adb("shell", "uiautomator", "dump", "/sdcard/veyra-test.xml")
        xml = ElementTree.fromstring(adb("shell", "cat", "/sdcard/veyra-test.xml"))
        packages = sorted({node.get("package", "") for node in xml.iter("node")})
        print("Foreground packages", packages, flush=True)
        if PACKAGE not in packages:
            if step % 3 == 2:
                adb("shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity")
            time.sleep(.5)
            continue
        if "--screenshot" in sys.argv and not Path("android-15.png").exists():
            # Capture only the fresh CI emulator, before pairing or displaying any invitation.
            png = subprocess.check_output(["adb", "exec-out", "screencap", "-p"], timeout=20)
            assert png.startswith(b"\x89PNG\r\n\x1a\n")
            Path("android-15.png").write_bytes(png)
        service = xml.find(f".//node[@resource-id='{PACKAGE}:id/quick_service_switch']")
        if service is not None:
            x1, y1, x2, y2 = map(int, re.findall(r"\d+", service.attrib["bounds"]))
            adb("shell", "input", "tap", str((x1 + x2) // 2), str((y1 + y2) // 2))
            break
        # A tall test viewport avoids sending gestures to the in-app swipe pad.
        adb("shell", "wm", "size", "1080x6000")
        time.sleep(1)
    else:
        raise RuntimeError("Quick handoff setting was not visible")
    adb("shell", "input", "keyevent", "KEYCODE_HOME")
    for _ in range(12):
        services = adb("shell", "dumpsys", "activity", "services", PACKAGE)
        if "HandoffService" in services and "isForeground=true" in services:
            print("PASS: APK installed and foreground handoff service remained active after HOME")
            return
        time.sleep(.5)
    raise RuntimeError(f"Android foreground handoff service was not active after HOME: {services}")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    finally:
        adb("shell", "wm", "size", "reset")
