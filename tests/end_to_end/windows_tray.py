"""Construct the real pystray menu without creating a notification icon."""
from pathlib import Path
from queue import SimpleQueue
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop"))
from windows_platform import tray_menu

events = SimpleQueue()
commands = ["show", "pause", "settings", "stop"]
menu = tray_menu([(cmd.title(), cmd) for cmd in commands], lambda: "Ready", events)
assert menu.items[0].text == "Ready" and not menu.items[0].enabled
for item in menu.items[1:]:
    item(None)
assert [events.get_nowait() for _ in commands] == commands
assert events.empty()
