"""Smoke test the EXE installation and background session on a Windows runner."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

from lan import connect, frame


def wait_ready(port, process, timeout=20):
    until = time.monotonic() + timeout
    while time.monotonic() < until and process.poll() is None:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=.3):
                return
        except OSError:
            time.sleep(.15)
    raise RuntimeError("The installed background receiver never opened its port")


@contextmanager
def clean_profile(root):
    # ShellExecute passes LOCALAPPDATA to the default browser too. Keep its
    # open profile outside the installation fixture, even after Veyra exits.
    state = Path(os.environ["LOCALAPPDATA"]) / "Veyra"
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Run this installation test on a clean Windows Actions runner")
    state.mkdir(exist_ok=False)
    try:
        yield state
    finally:
        state.rename(root / "test-state")


def main(installer):
    with tempfile.TemporaryDirectory(prefix="veyra-windows-test-") as folder, clean_profile(Path(folder)) as state:
        root = Path(folder)
        installed = root / "program"
        subprocess.run([installer, "/S", f"/D={installed}"], check=True, timeout=120)
        app = installed / "Veyra.exe"
        daemon = installed / "veyra-daemon.exe"
        inbox = root / "inbox"
        with subprocess.Popen([daemon, state, inbox, "127.0.0.1:0", "1"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as core:
            ready = json.loads(core.stdout.readline())
            fingerprint = ready["fingerprint"]
            port = int(ready["address"].rsplit(":", 1)[1])
            core.stdin.write('{"type":"invite"}\n')
            core.stdin.flush()
            code = json.loads(core.stdout.readline())["code"].rsplit(":", 1)[1]
            with connect(port, fingerprint) as channel:
                paired = frame(channel, "PAIR_REQUEST", code=code, label="Windows CI")
                assert paired["type"] == "PAIR_RESPONSE"
            core.communicate('{"type":"stop"}\n', timeout=10)
            assert core.returncode == 0

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        settings = {"bind": f"[::]:{port}", "inbox": str(inbox), "limit": "1",
                    "auto": True, "open_peers": [paired["device"]]}
        (state / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

        user = ctypes.WinDLL("user32")
        user.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        user.FindWindowW.restype = wintypes.HWND
        user.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        user.IsWindowVisible.argtypes = (wintypes.HWND,)
        user.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        with subprocess.Popen([app, "--background"]) as desktop:
            try:
                wait_ready(port, desktop)
                hwnd = user.FindWindowW(None, "Veyra")
                assert not hwnd or not user.IsWindowVisible(hwnd)
                subprocess.run([app], check=True, timeout=15)
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    hwnd = user.FindWindowW(None, "Veyra")
                    if hwnd and user.IsWindowVisible(hwnd):
                        break
                    time.sleep(.1)
                assert hwnd and user.IsWindowVisible(hwnd)
                assert user.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                end = time.monotonic() + 5
                while user.IsWindowVisible(hwnd) and time.monotonic() < end:
                    time.sleep(.1)
                assert not user.IsWindowVisible(hwnd)

                permissions = dict(device=paired["device"], token=paired["token"])
                ident = "a" * 32
                started = time.monotonic()
                with connect(port, fingerprint) as channel:
                    assert frame(channel, "AUTH_RESPONSE", **permissions)["open_status"] is True
                    assert frame(channel, "MEDIA_OFFER", id=ident, media={
                        "kind": "url", "url": "http://127.0.0.1:9/veyra-windows-test",
                    })["type"] == "TRANSFER_COMPLETE"
                delivered = time.monotonic()
                with connect(port, fingerprint) as channel:
                    frame(channel, "AUTH_RESPONSE", **permissions)
                    result = frame(channel, "OPEN_STATUS", id=ident)
                    assert result == {"type": "OPEN_RESULT", "status": "accepted"}, result
                print(f"Windows loopback URL delivery {(delivered - started) * 1000:.0f} ms, "
                      f"opening query confirmed {(time.monotonic() - started) * 1000:.0f} ms after connect")
                print("PASS: installed EXE, persistent pinned identity, opening in the interactive session")
            finally:
                if desktop.poll() is None:
                    subprocess.run([app, "--shutdown"], check=True, timeout=15)
                    try:
                        desktop.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        desktop.kill()
                        desktop.wait()

        subprocess.run([installed / "Uninstall.exe", "/S"], check=True, timeout=60)
        end = time.monotonic() + 10
        while app.exists() and time.monotonic() < end:
            time.sleep(.1)
        assert not app.exists()
        assert (state / "identity.dpapi").is_file()
        print("PASS: uninstall preserved pairing state")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
