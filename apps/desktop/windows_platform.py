"""Windows interactive session, tray, and DNS-SD integration for the Tk desktop."""
import base64
import ctypes as ct
from ctypes import wintypes as wt
from hashlib import sha256
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import socket
import subprocess
import sys
import threading
import winreg

import win32con as wc
import win32gui as gui
from zeroconf import IPVersion, ServiceInfo, Zeroconf

APP = "Veyra"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
STATE = Path(os.environ["LOCALAPPDATA"]) / APP
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
POWERSHELL = SYSTEM / "WindowsPowerShell" / "v1.0" / "powershell.exe"
HIDDEN = subprocess.CREATE_NO_WINDOW
RULE = "org.veyraapp.Veyra"
BIN = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None

NET_ADDRESSES = """
$ErrorActionPreference = 'Stop'
$indices = @(Get-NetAdapter -Physical | Where-Object Status -eq Up | ForEach-Object ifIndex)
$rows = @(Get-NetIPAddress | Where-Object {
    $_.InterfaceIndex -in $indices -and $_.AddressState -eq 'Preferred' -and !$_.SkipAsSource
} | Select-Object IPAddress, InterfaceIndex, AddressFamily)
ConvertTo-Json -InputObject $rows -Compress
"""

kernel = ct.WinDLL("kernel32", use_last_error=True)
shell = ct.WinDLL("shell32", use_last_error=True)
for name, returns, args in (
    ("CreateMutexW", wt.HANDLE, (wt.LPVOID, wt.BOOL, wt.LPCWSTR)),
    ("CreateEventW", wt.HANDLE, (wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR)),
    ("SetEvent", wt.BOOL, (wt.HANDLE,)),
    ("WaitForSingleObject", wt.DWORD, (wt.HANDLE, wt.DWORD)),
    ("CloseHandle", wt.BOOL, (wt.HANDLE,)),
):
    method = getattr(kernel, name)
    method.restype, method.argtypes = returns, args
shell.ShellExecuteW.restype = ct.c_ssize_t
shell.ShellExecuteW.argtypes = (wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ct.c_int)


class Session:
    """A mutex and auto-reset events scoped to the signed-in Windows session."""
    def __init__(self):
        self.mutex = kernel.CreateMutexW(None, False, r"Local\org.veyraapp.desktop")
        self.primary = ct.get_last_error() != 183  # ERROR_ALREADY_EXISTS
        if not self.mutex:
            raise ct.WinError(ct.get_last_error())
        self.show = kernel.CreateEventW(None, False, False, r"Local\org.veyraapp.show")
        self.stop = kernel.CreateEventW(None, False, False, r"Local\org.veyraapp.stop")
        self.closed = kernel.CreateEventW(None, True, False, r"Local\org.veyraapp.closed")
        if not self.show or not self.stop or not self.closed:
            error = ct.get_last_error()
            self.close()
            raise ct.WinError(error)

    def signal(self, action):
        if not self.primary:
            kernel.SetEvent(self.stop if action == "stop" else self.show)
            if action == "stop":
                kernel.WaitForSingleObject(self.closed, 5000)

    def poll(self):
        if kernel.WaitForSingleObject(self.stop, 0) == 0:
            return "stop"
        if kernel.WaitForSingleObject(self.show, 0) == 0:
            return "show"
        return None

    def close(self):
        if self.primary and self.closed:
            kernel.SetEvent(self.closed)
        for handle in (self.show, self.stop, self.closed, self.mutex):
            if handle:
                kernel.CloseHandle(handle)


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, APP)[0])
    except FileNotFoundError:
        return False


def set_startup(enabled):
    if not BIN:
        raise OSError("Use the packaged application to configure startup.")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, APP, 0, winreg.REG_SZ, f'"{BIN}" --background')
        else:
            try:
                winreg.DeleteValue(key, APP)
            except FileNotFoundError:
                pass


def firewall(enable):
    # UAC executes only this fixed command. Escape the installation path as a
    # literal and bind the rules to both the expected executable and LAN scope.
    if not BIN:
        raise OSError("Use the packaged application to configure Windows Firewall.")
    rule_id = RULE + "-" + sha256(os.path.normcase(str(BIN)).encode()).hexdigest()[:12]
    script = f"""
$ErrorActionPreference = 'Stop'
$names = @('{rule_id}-TCP', '{rule_id}-mDNS')
$program = '{str(BIN).replace("'", "''")}'
if ({'$true' if enable else '$false'}) {{
    foreach ($name in $names) {{
        $existing = Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue
        if ($existing) {{ $existing | Remove-NetFirewallRule }}
    }}
    New-NetFirewallRule -Name $names[0] -DisplayName 'Veyra (LAN TCP)' -Program (Join-Path (Split-Path -LiteralPath $program) 'veyra-daemon.exe') -Protocol TCP -LocalPort 49735 -RemoteAddress LocalSubnet -Profile Private -Direction Inbound -Action Allow | Out-Null
    New-NetFirewallRule -Name $names[1] -DisplayName 'Veyra (LAN mDNS)' -Program $program -Protocol UDP -LocalPort 5353 -RemoteAddress LocalSubnet -Profile Private -Direction Inbound -Action Allow | Out-Null
}} else {{
    foreach ($name in $names) {{
        Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue | Where-Object {{
            $application = ($_ | Get-NetFirewallApplicationFilter).Program
            $application -eq $program -or $application -eq (Join-Path (Split-Path -LiteralPath $program) 'veyra-daemon.exe')
        }} | Remove-NetFirewallRule
    }}
}}
"""
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    result = shell.ShellExecuteW(None, "runas", str(POWERSHELL),
                                f"-NoProfile -NonInteractive -EncodedCommand {encoded}", None, 0)
    if result <= 32:
        raise OSError("Windows Firewall request was cancelled or could not start.")


class Tray:
    """Hidden top-level window on Tk's Win32 message loop."""
    callback = wc.WM_APP + 35

    def __init__(self, icon, actions, status):
        self.events = queue.SimpleQueue()
        self.status = status
        self.actions = actions
        self.instance = gui.GetModuleHandle(None)
        self.name = "Veyra.Tray"
        self.restart = gui.RegisterWindowMessage("TaskbarCreated")
        window = gui.WNDCLASS()
        window.hInstance = self.instance
        window.lpszClassName = self.name
        window.lpfnWndProc = {self.callback: self._click, self.restart: self._restore}
        gui.RegisterClass(window)
        self.hwnd = gui.CreateWindow(self.name, "", 0, 0, 0, 0, 0, 0, 0, self.instance, None)
        self.icon = gui.LoadImage(0, str(icon), wc.IMAGE_ICON, 0, 0,
                                  wc.LR_LOADFROMFILE | wc.LR_DEFAULTSIZE)
        self._restore()

    def _restore(self, *args):
        flags = gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP
        try:
            gui.Shell_NotifyIcon(gui.NIM_ADD, (self.hwnd, 1, flags, self.callback,
                                              self.icon, self.status()[:120]))
        except gui.error:
            # Explorer may not be running yet at login. TaskbarCreated retries.
            pass
        return 0

    def _click(self, hwnd, message, ident, event):
        if event == wc.WM_LBUTTONUP:
            self.events.put("show")
        elif event == wc.WM_RBUTTONUP:
            menu = gui.CreatePopupMenu()
            try:
                gui.AppendMenu(menu, wc.MF_GRAYED, 0, self.status())
                for index, (text, _) in enumerate(self.actions, 1):
                    gui.AppendMenu(menu, wc.MF_STRING, index, text)
                x, y = gui.GetCursorPos()
                gui.SetForegroundWindow(hwnd)
                choice = gui.TrackPopupMenu(menu, wc.TPM_RETURNCMD | wc.TPM_RIGHTBUTTON,
                                            x, y, 0, hwnd, None)
                if 1 <= choice <= len(self.actions):
                    self.events.put(self.actions[choice - 1][1])
                gui.PostMessage(hwnd, wc.WM_NULL, 0, 0)
            finally:
                gui.DestroyMenu(menu)
        return 0

    def notify(self, message):
        try:
            gui.Shell_NotifyIcon(gui.NIM_MODIFY, (self.hwnd, 1, gui.NIF_INFO, 0, 0, "",
                                                  message[:240], 4000, APP, gui.NIIF_INFO))
        except gui.error:
            pass

    def update(self):
        try:
            gui.Shell_NotifyIcon(gui.NIM_MODIFY, (self.hwnd, 1, gui.NIF_TIP, 0, 0, self.status()[:120]))
        except gui.error:
            self._restore()

    def close(self):
        try:
            gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
        except gui.error:
            pass
        gui.DestroyWindow(self.hwnd)
        gui.DestroyIcon(self.icon)
        gui.UnregisterClass(self.name, self.instance)


def physical_addresses():
    result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", NET_ADDRESSES],
                            capture_output=True, check=True, timeout=5, creationflags=HIDDEN)
    addresses = set()
    for row in json.loads(result.stdout):
        ip = ipaddress.ip_address(row["IPAddress"].split("%")[0])
        if ip.is_loopback or ip.is_unspecified or (ip.version == 4 and ip.is_link_local):
            continue
        text = str(ip) + (f'%{row["InterfaceIndex"]}' if ip.version == 6 and ip.is_link_local else "")
        addresses.add((ip.version, text, row["InterfaceIndex"]))
    return sorted(addresses)


class Discovery:
    def __init__(self, address, fingerprint):
        self.cancel = threading.Event()
        self.updates = queue.SimpleQueue()
        self.thread = threading.Thread(target=self.run, args=(address, fingerprint), daemon=True)
        self.thread.start()

    def stop(self):
        self.cancel.set()

    def run(self, address, fingerprint):
        host, port = address.rsplit(":", 1)
        host = host.strip("[]")
        service = "_veyra._tcp.local."
        hostname = re.sub(r"[^a-zA-Z0-9-]", "-", socket.gethostname())[:25].strip("-")
        instance = f"Veyra {fingerprint[:12]}" + (f" {hostname}" if hostname else "")
        server = f"veyra-{fingerprint[:12]}.local."
        publisher = None
        previous = None
        try:
            while not self.cancel.is_set():
                try:
                    addresses = physical_addresses()
                    reachable = [(version, ip, index) for version, ip, index in addresses
                                 if host == ip or host == "::" or (host == "0.0.0.0" and version == 4)]
                    if reachable != previous:
                        if publisher is not None:
                            publisher.close()
                            publisher = None
                        if reachable and not self.cancel.is_set():
                            interfaces = list(dict.fromkeys(ip if version == 4 else index
                                                            for version, ip, index in reachable))
                            packed = list(dict.fromkeys(ipaddress.ip_address(ip.split("%")[0]).packed
                                                        for _, ip, _ in reachable))
                            families = {family for family, _, _ in reachable}
                            version = IPVersion.All if len(families) == 2 else (
                                IPVersion.V4Only if 4 in families else IPVersion.V6Only)
                            publisher = Zeroconf(interfaces=interfaces, ip_version=version)
                            publisher.register_service(ServiceInfo(
                                service, f"{instance}.{service}", addresses=packed,
                                port=int(port), properties={"v": "1", "caps": "url,file"}, server=server))
                        self.updates.put(([ip for _, ip, _ in addresses], publisher is not None))
                        previous = reachable
                except (OSError, ValueError, subprocess.SubprocessError):
                    if publisher is not None:
                        publisher.close()
                        publisher = None
                    previous = None
                    self.updates.put(([], False))
                self.cancel.wait(12)
        finally:
            if publisher is not None:
                publisher.close()
