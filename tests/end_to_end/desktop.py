#!/usr/bin/env python3
"""Run the actual desktop UI and its actual receiver under a graphical session."""
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk

root_dir = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("veyra_desktop", root_dir / "apps/desktop/veyra_desktop.py")
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def wait(root, condition):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        root.update()
        if condition():
            return
        time.sleep(0.03)
    raise RuntimeError("Desktop did not reach the expected state")


with tempfile.TemporaryDirectory(prefix="veyra-gui-") as folder:
    os.environ["XDG_STATE_HOME"] = folder
    (Path(folder) / "veyra").mkdir(mode=0o700)
    (Path(folder) / "veyra/settings.json").write_text(
        '{"inbox": "' + folder + '/inbox", "bind": "127.0.0.1:0", "limit": "8"}')
    root = tk.Tk()
    app = module.Desktop(root)
    try:
        wait(root, lambda: app.status.get().startswith(module.tr("Receiver is listening")))
        app.command("invite")
        wait(root, lambda: app.invite_code.get().startswith("veyra1:"))
        app.copy_code()
        assert root.clipboard_get() == app.invite_code.get()
        print("PASS: desktop launched receiver and generated a working pairing invite")
    finally:
        app.close()
