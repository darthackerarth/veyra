"""Exercise the Win32 tray window and messages before freezing the desktop."""
from pathlib import Path
import sys
import tkinter as tk
from unittest.mock import patch

import win32con as wc
import win32gui as gui

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "apps/desktop"))
from windows_platform import Tray

app = tk.Tk()
app.withdraw()
commands = ["show", "pause", "settings", "stop"]
tray = Tray(root / "assets/veyra.ico", [(cmd.title(), cmd) for cmd in commands], lambda: "Ready")
try:
    tray.update()
    gui.PostMessage(tray.hwnd, tray.callback, 1, wc.WM_LBUTTONUP)
    app.update()
    assert tray.events.get_nowait() == "show"
    with patch.object(gui, "TrackPopupMenu", side_effect=[1, 2, 3, 4, 0]), \
            patch.object(gui, "SetForegroundWindow"):
        for _ in range(5):
            gui.SendMessage(tray.hwnd, tray.callback, 1, wc.WM_RBUTTONUP)
    assert [tray.events.get_nowait() for _ in commands] == commands
    assert tray.events.empty()
finally:
    tray.close()
    app.destroy()
