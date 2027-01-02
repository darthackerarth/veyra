#!/usr/bin/env python3
"""Veyra desktop application. The Rust receiver owns all network traffic."""
import ipaddress
import json
import locale
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import sys
import time
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

BG, SURFACE, TEXT, MUTED, ACCENT = "#0b1420", "#162536", "#eef7ff", "#a9bdd1", "#51e6f7"
VIDEO = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".mp3", ".ogg", ".flac", ".wav", ".m4a"}
PORT = 49735
WINDOWS = sys.platform == "win32"
if WINDOWS:
    import windows_platform as win

# Keep Linux colors and use the requested purple accent in the Windows UI.
if WINDOWS:
    ACCENT = "#bda3ff"
    SELECTION = "#40315e"
else:
    SELECTION = "#24506b"

PT = {
    "Connecting receiver…": "Iniciando receptor…", "Receiver is listening": "Receptor disponível",
    "Devices": "Dispositivos", "Activity": "Atividade", "Settings": "Configurações",
    "New pairing code": "Novo código de pareamento", "Copy code": "Copiar código",
    "Revoke": "Revogar", "Open selected": "Abrir selecionado", "Open folder": "Abrir pasta",
    "Received": "Recebido", "Transfer": "Transferência", "Receiving folder": "Pasta de recebimento",
    "Choose…": "Escolher…", "Listen address and port": "Endereço de escuta e porta",
    "File limit (MiB)": "Limite por arquivo (MiB)", "Open incoming web links automatically":
        "Abrir links da web automaticamente", "Apply and restart": "Aplicar e reiniciar",
    "Open this item?": "Abrir este item?", "Receiver unavailable": "Receptor indisponível",
    "Pairing code copied. It expires in two minutes.": "Código copiado. Ele expira em dois minutos.",
    "Pairing code expired.": "Código expirado.", "Revoke this device?": "Revogar este dispositivo?",
    "Local addresses": "Endereços locais", "Discovery unavailable. Use a local address manually.":
        "Descoberta indisponível. Informe um endereço local manualmente.",
    "Install mpv to play received audio and video. Other files can be found in the receiving folder.":
        "Instale o mpv para reproduzir áudios e vídeos recebidos. Outros arquivos estão na pasta de recebimento.",
    "Receiver operation failed.": "Falha na operação do receptor.",
    "No local addresses detected.": "Nenhum endereço local detectado.",
    "Dashboard": "Painel", "Offline": "Offline", "Online": "Online",
    "Open Veyra": "Abrir Veyra", "Quit Veyra": "Encerrar Veyra",
    "Pause / resume receiving": "Pausar ou retomar recebimento",
    "Receiving paused": "Recebimento pausado",
    "Authorize automatic opening for selected device": "Autorizar abertura automática para o dispositivo selecionado",
    "Saved automatic opening preferences": "Preferências de abertura salvas",
    "Start at Windows login": "Iniciar ao entrar no Windows",
    "Allow private LAN in Windows Firewall": "Permitir rede privada no Firewall do Windows",
    "Remove Veyra firewall rules": "Remover regras do Veyra no firewall",
    "Firewall request sent to Windows": "Solicitação enviada ao Firewall do Windows",
    "Open approved video files automatically": "Abrir vídeos autorizados automaticamente",
    "Open request accepted": "Solicitação de abertura aceita",
    "Paired devices": "Dispositivos pareados", "Seen recently": "Ativos recentemente",
    "Background receiver": "Receptor em segundo plano",
    "URL": "Link", "File": "Arquivo", "Waiting for a transfer": "Aguardando transferência",
}

def tr(value):
    return PT.get(value, value) if locale.getlocale()[0] == "pt_BR" else value


def addresses():
    if WINDOWS:
        return ""
    try:
        result = subprocess.run(["ip", "-j", "address", "show", "up"], capture_output=True,
                                text=True, check=True, timeout=3)
        return ", ".join(a["local"] for iface in json.loads(result.stdout)
                         for a in iface.get("addr_info", [])
                         if a["scope"] in {"global", "site"} and a["family"] in {"inet", "inet6"})
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


class Desktop:
    def __init__(self, root, session=None, background=False):
        self.root = root
        self.state = (win.STATE if WINDOWS else
                      Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "veyra")
        self.session = session
        self.tray = None
        self.online = False
        self.paused = False
        self.closing = False
        self.seen = {}
        self.paired = set()
        self.retry_delay = 1
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        if self.state.is_symlink() or (not WINDOWS and (
                self.state.stat().st_mode & 0o077 or self.state.stat().st_uid != os.getuid())):
            raise PermissionError("Veyra state must be an owned private directory (0700)")
        self.log = logging.getLogger("veyra.receiver")
        if WINDOWS:
            handler = RotatingFileHandler(self.state / "receiver.log", maxBytes=131072,
                                          backupCount=2, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            self.log.addHandler(handler)
            self.log.setLevel(logging.INFO)
        self.settings_path = self.state / "settings.json"
        self.settings = json.loads(self.settings_path.read_text()) if self.settings_path.exists() else {}
        self.events = queue.Queue(maxsize=512)
        self.links = {}
        self.proc = self.discovery = None
        self.generation = 0
        self.invite_timer = None
        self.database = sqlite3.connect(self.state / "history.sqlite3")
        self.database.execute("CREATE TABLE IF NOT EXISTS history (id TEXT PRIMARY KEY, kind TEXT, name TEXT, path TEXT, received TEXT DEFAULT CURRENT_TIMESTAMP)")
        self.database.commit()
        self.status = tk.StringVar(value=tr("Connecting receiver…"))
        self.note = tk.StringVar(value=tr("Waiting for a transfer"))
        self.invite_code = tk.StringVar()
        self.inbox = tk.StringVar(value=self.settings.get("inbox", str(Path.home() / "Veyra")))
        self.bind = tk.StringVar(value=self.settings.get("bind", f"[::]:{PORT}"))
        self.limit = tk.StringVar(value=self.settings.get("limit", "1024"))
        self.auto = tk.BooleanVar(value=self.settings.get("auto", False))
        self.auto_video = tk.BooleanVar(value=self.settings.get("auto_video", False))
        self.network = tk.StringVar(value=addresses() or tr("No local addresses detected."))
        self.summary = tk.StringVar()
        self.tray_status = "Veyra"
        self.build()
        if WINDOWS:
            icon = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "assets/veyra.ico"
            root.iconbitmap(str(icon))
            self.tray = win.Tray(icon, [(tr(label), action) for label, action in (
                ("Open Veyra", "show"), ("Pause / resume receiving", "pause"),
                ("Settings", "settings"), ("Quit Veyra", "stop"))], lambda: self.tray_status)
            if background:
                root.withdraw()
        self.refresh_history()
        self.start()
        self.root.after(75, self.drain)

    def build(self):
        root = self.root
        root.title("Veyra")
        root.geometry("820x610")
        root.minsize(620, 500)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", root.withdraw if WINDOWS else self.close)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=SURFACE, foreground=TEXT, fieldbackground=BG,
                        bordercolor=SURFACE, font=("Sans", 11))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(16, 9))
        style.configure("TButton", padding=(10, 7))
        style.configure("Treeview", rowheight=30)
        style.map("Treeview", background=[("selected", SELECTION)], foreground=[("selected", TEXT)])
        style.map("TButton", background=[("active", SELECTION)])
        hero = tk.Frame(root, bg=BG)
        hero.pack(fill="x", padx=28, pady=(21, 16))
        tk.Label(hero, text="Veyra ↗", bg=BG, fg=ACCENT, font=("Sans", 30, "bold")).pack(anchor="w")
        tk.Label(hero, text="Swipe. Send. Continue.", bg=BG, fg=MUTED, font=("Sans", 12)).pack(anchor="w")
        tk.Label(hero, textvariable=self.status, bg=BG, fg=ACCENT, anchor="w",
                 wraplength=730).pack(fill="x", pady=(8, 0))
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=28)
        devices, activity, settings = [ttk.Frame(tabs, padding=14) for _ in range(3)]
        self.tabs, self.settings_tab = tabs, settings
        if WINDOWS:
            dashboard = ttk.Frame(tabs, padding=14)
            tabs.add(dashboard, text=tr("Dashboard"))
            for variable in (self.summary, self.network):
                ttk.Label(dashboard, textvariable=variable, wraplength=680).pack(anchor="w", pady=6)
            self.button(dashboard, "Pause / resume receiving", self.toggle_receiving).pack(anchor="w", pady=8)
        for panel, title in zip((devices, activity, settings), ("Devices", "Activity", "Settings")):
            tabs.add(panel, text=tr(title))
        actions = ttk.Frame(devices)
        actions.pack(fill="x")
        self.button(actions, "New pairing code", lambda: self.command("invite")).pack(side="left")
        self.button(actions, "Copy code", self.copy_code).pack(side="left", padx=8)
        self.button(actions, "Revoke", self.revoke).pack(side="right")
        ttk.Entry(devices, textvariable=self.invite_code, state="readonly").pack(fill="x", pady=9)
        self.peers = ttk.Treeview(devices, show="tree", selectmode="browse", height=5)
        self.peers.pack(fill="both", expand=True)
        ttk.Label(devices, textvariable=self.network, wraplength=680).pack(anchor="w", pady=(9, 0))
        if WINDOWS:
            self.button(devices, "Authorize automatic opening for selected device",
                        self.authorize).pack(anchor="w", pady=6)

        self.history = ttk.Treeview(activity, columns=("name", "date"), show="headings", selectmode="browse")
        self.history.heading("name", text=tr("Transfer"))
        self.history.heading("date", text=tr("Received"))
        self.history.column("date", width=190)
        self.history.pack(fill="both", expand=True)
        self.button(activity, "Open selected", self.open_selected).pack(side="left", pady=(8, 0))
        self.button(activity, "Open folder", lambda: self.open_system(self.inbox.get())).pack(side="right", pady=(8, 0))

        for label, variable in (("Receiving folder", self.inbox), ("Listen address and port", self.bind),
                                ("File limit (MiB)", self.limit)):
            ttk.Label(settings, text=tr(label)).pack(anchor="w")
            row = ttk.Frame(settings)
            row.pack(fill="x", pady=(3, 10))
            ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)
            if variable is self.inbox:
                self.button(row, "Choose…", self.choose_folder).pack(side="right", padx=(8, 0))
        ttk.Checkbutton(settings, text=tr("Open incoming web links automatically"), variable=self.auto).pack(anchor="w")
        if WINDOWS:
            ttk.Checkbutton(settings, text=tr("Open approved video files automatically"),
                            variable=self.auto_video).pack(anchor="w")
            self.startup = tk.BooleanVar(value=win.startup_enabled())
            ttk.Checkbutton(settings, text=tr("Start at Windows login"), variable=self.startup,
                            command=self.set_startup).pack(anchor="w")
            firewall_row = ttk.Frame(settings)
            firewall_row.pack(fill="x", pady=4)
            self.button(firewall_row, "Allow private LAN in Windows Firewall",
                        lambda: self.configure_firewall(True)).pack(side="left")
            self.button(firewall_row, "Remove Veyra firewall rules",
                        lambda: self.configure_firewall(False)).pack(side="left", padx=4)
        self.button(settings, "Apply and restart", self.apply).pack(anchor="w", pady=(8, 0))
        self.progress = ttk.Progressbar(root, maximum=100)
        self.progress.pack(fill="x", padx=28, pady=(9, 0))
        tk.Label(root, textvariable=self.note, bg=BG, fg=MUTED, anchor="w",
                 wraplength=730).pack(fill="x", padx=28, pady=(4, 10))

    @staticmethod
    def button(parent, text, callback):
        return ttk.Button(parent, text=tr(text), command=callback)

    def start(self):
        self.generation += 1
        generation = self.generation
        self.status.set(tr("Connecting receiver…"))
        if WINDOWS and getattr(sys, "frozen", False):
            daemon = Path(sys.executable).with_name("veyra-daemon.exe")
        else:
            name = "veyra-daemon.exe" if WINDOWS else "veyra-daemon"
            default_daemon = Path(__file__).resolve().parents[2] / "target/release" / name
            daemon = os.environ.get("VEYRA_DAEMON") or shutil.which(name) or str(default_daemon)
        try:
            self.proc = subprocess.Popen([daemon, str(self.state), self.inbox.get(), self.bind.get(), self.limit.get()],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         text=True, encoding="utf-8", bufsize=1,
                                         creationflags=win.HIDDEN if WINDOWS else 0)
        except OSError as error:
            self.status.set(f"{tr('Receiver unavailable')} · {error}")
            return
        threading.Thread(target=self.read_core, args=(self.proc, generation), daemon=True).start()

    def read_core(self, proc, generation):
        with proc.stdout, proc.stderr:
            for line in proc.stdout:
                try:
                    self.events.put((generation, json.loads(line)))
                except ValueError:
                    pass
            error = proc.stderr.read(1024).strip()
        self.events.put((generation, {"type": "exit", "reason": error}))

    def drain(self):
        try:
            for _ in range(100):
                generation, event = self.events.get_nowait()
                if generation == self.generation:
                    self.handle(event)
        except queue.Empty:
            pass
        if WINDOWS:
            action = self.session.poll()
            if action is None:
                try:
                    action = self.tray.events.get_nowait()
                except queue.Empty:
                    pass
            if action == "stop":
                self.close()
                return
            if action == "pause":
                self.toggle_receiving()
            if action in {"show", "settings"}:
                self.root.deiconify()
                self.root.lift()
                if action == "settings":
                    self.tabs.select(self.settings_tab)
            if self.discovery is not None:
                try:
                    while True:
                        ips, registered = self.discovery.updates.get_nowait()
                        self.network.set(f"{tr('Local addresses')}  {', '.join(ips)}" if ips else
                                         tr("No local addresses detected."))
                        if not registered:
                            self.note.set(tr("Discovery unavailable. Use a local address manually."))
                except queue.Empty:
                    pass
            self.update_tray()
        self.root.after(75, self.drain)

    def update_tray(self):
        recent = sum(time.monotonic() - self.seen.get(peer, -1000) < 70 for peer in self.paired)
        status = tr("Receiving paused" if self.paused else "Online" if self.online else "Offline")
        line = f"Veyra · {status} · {recent}/{len(self.paired)} {tr('Seen recently')}"
        if line != self.tray_status:
            self.tray_status = line
            self.summary.set(f"{tr('Background receiver')} · {status}\n"
                             f"{tr('Paired devices')} {len(self.paired)} · {tr('Seen recently')} {recent}")
            self.tray.update()

    def handle(self, event):
        kind = event["type"]
        if kind == "ready":
            self.online = True
            self.retry_delay = 1
            self.log.info("Receiver ready")
            self.status.set(f"{tr('Receiver is listening')} · {event['address']}")
            self.command("peers")
            host, port = event["address"].rsplit(":", 1)
            if WINDOWS:
                self.discovery = win.Discovery(event["address"], event["fingerprint"])
            elif host in ("0.0.0.0", "[::]"):
                try:
                    self.discovery = subprocess.Popen(
                        ["avahi-publish-service", f"Veyra {event['fingerprint'][:12]}",
                         "_veyra._tcp", port, "v=1", "caps=url,file"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                    process = self.discovery
                    self.root.after(1500, lambda: self.check_discovery(process))
                except OSError:
                    self.note.set(tr("Discovery unavailable. Use a local address manually."))
        elif kind == "exit":
            self.online = False
            self.stop_discovery()
            self.status.set(f"{tr('Receiver unavailable')} · {event['reason']}")
            if WINDOWS:
                self.log.warning("Receiver exited unexpectedly")
                if self.proc is not None:
                    self.proc.stdin.close()
                    self.proc = None
                generation = self.generation
                self.root.after(self.retry_delay * 1000, lambda: self.retry_receiver(generation))
                self.retry_delay = min(self.retry_delay * 2, 30)
        elif kind == "invite":
            self.invite_code.set(event["code"])
            if self.invite_timer:
                self.root.after_cancel(self.invite_timer)
            self.invite_timer = self.root.after(120_000, self.expire_code)
        elif kind == "peers_changed":
            self.invite_code.set("")
            self.command("peers")
        elif kind == "peers":
            self.paired = {peer["device"] for peer in event["peers"]}
            self.seen = {peer: stamp for peer, stamp in self.seen.items() if peer in self.paired}
            self.peers.delete(*self.peers.get_children())
            for peer in event["peers"]:
                allowed = WINDOWS and peer["device"] in self.settings.get("open_peers", [])
                self.peers.insert("", "end", iid=peer["device"],
                                  text=peer["label"] + (" · ▶" if allowed else ""))
        elif kind == "peer_seen":
            self.seen[event["device"]] = time.monotonic()
        elif kind == "progress":
            self.progress["value"] = 100 * event["offset"] / max(1, event["size"])
            self.note.set(f"{tr('Transfer')} · {event['offset']:,} / {event['size']:,} B")
        elif kind in {"url", "file"}:
            sender = event["id"].split("-", 1)[0]
            self.seen[sender] = time.monotonic()
            label = event.get("name", "")
            self.database.execute("INSERT OR IGNORE INTO history(id,kind,name,path) VALUES(?,?,?,?)",
                                  (event["id"], kind, label, event.get("path", "")))
            self.database.execute("DELETE FROM history WHERE id IN (SELECT id FROM history ORDER BY rowid DESC LIMIT -1 OFFSET 500)")
            self.database.commit()
            if kind == "url":
                self.links[event["id"]] = event["url"]
                if len(self.links) > 500:
                    del self.links[next(iter(self.links))]
            outcome = "skipped"
            permitted = not WINDOWS or sender in self.settings.get("open_peers", [])
            if permitted and kind == "url" and self.settings.get("auto", False):
                outcome = "accepted" if self.open_system(event["url"]) else "failed"
            if permitted and kind == "file" and WINDOWS and self.settings.get("auto_video", False):
                try:
                    if approved_video(Path(event["path"])):
                        outcome = "accepted" if self.open_system(event["path"]) else "failed"
                except OSError:
                    outcome = "failed"
            self.command("open_result", id=event["id"], status=outcome)
            self.log.info("Received %s; opening %s", kind, outcome)
            if WINDOWS and self.root.state() == "withdrawn":
                self.tray.notify(tr("Open request accepted" if outcome == "accepted" else "Received"))
            self.progress["value"] = 100
            self.note.set(tr("Received"))
            self.refresh_history()
        elif kind == "control_error":
            self.note.set(tr("Receiver operation failed."))

    def retry_receiver(self, generation):
        if not self.closing and not self.paused and generation == self.generation:
            self.start()

    def check_discovery(self, process):
        if process is self.discovery and process.poll() is not None:
            self.note.set(tr("Discovery unavailable. Use a local address manually."))

    def refresh_history(self):
        self.history.delete(*self.history.get_children())
        for item, kind, name, date in self.database.execute(
                "SELECT id,kind,name,received FROM history ORDER BY rowid DESC LIMIT 500"):
            self.history.insert("", "end", iid=item, values=(name or tr(kind.upper()), date + " UTC"))

    def command(self, kind, **fields):
        try:
            if self.proc is None or self.proc.poll() is not None:
                raise OSError()
            self.proc.stdin.write(json.dumps({"type": kind, **fields}) + "\n")
            self.proc.stdin.flush()
        except OSError:
            self.note.set(tr("Receiver unavailable"))

    def copy_code(self):
        if self.invite_code.get():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.invite_code.get())
            self.note.set(tr("Pairing code copied. It expires in two minutes."))

    def expire_code(self):
        self.invite_timer = None
        if self.invite_code.get():
            self.invite_code.set("")
            self.note.set(tr("Pairing code expired."))

    def revoke(self):
        selected = self.peers.selection()
        if selected and messagebox.askyesno("Veyra", tr("Revoke this device?")):
            self.command("revoke", device=selected[0])
            if WINDOWS and selected[0] in self.settings.get("open_peers", []):
                self.settings["open_peers"].remove(selected[0])
                self.save_settings()

    def open_selected(self):
        selected = self.history.selection()
        if not selected:
            return
        item = selected[0]
        kind, path = self.database.execute("SELECT kind,path FROM history WHERE id=?", (item,)).fetchone()
        if kind == "url" and item in self.links:
            url = self.links[item]
            if messagebox.askyesno("Veyra", f"{tr('Open this item?')}\n\n{url}"):
                self.open_system(url)
        elif kind == "file" and WINDOWS:
            try:
                if approved_video(Path(path)) and messagebox.askyesno(
                        "Veyra", f"{tr('Open this item?')}\n\n{Path(path).name}"):
                    self.open_system(path)
            except OSError:
                self.note.set(tr("Receiver operation failed."))
        elif kind == "file":
            if Path(path).suffix.lower() not in VIDEO or not shutil.which("mpv"):
                messagebox.showinfo("Veyra", tr("Install mpv to play received audio and video. Other files can be found in the receiving folder."))
            elif not Path(path).is_file():
                self.note.set(tr("Receiver operation failed."))
            elif messagebox.askyesno("Veyra", f"{tr('Open this item?')}\n\n{Path(path).name}"):
                self.launch(["mpv", "--no-config", "--load-scripts=no", "--ytdl=no", "--", path])

    def open_system(self, target):
        if not WINDOWS:
            return self.launch(["xdg-open", target])
        try:
            if target.startswith("\\\\?\\UNC\\"):
                target = "\\\\" + target[8:]
            elif target.startswith("\\\\?\\"):
                target = target[4:]
            os.startfile(target, "open")
            return True
        except OSError:
            self.note.set(tr("Receiver operation failed."))
            return False

    def launch(self, arguments):
        try:
            subprocess.Popen(arguments, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            self.note.set(tr("Receiver operation failed."))
            return False

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.inbox.get())
        if folder:
            self.inbox.set(folder)

    def apply(self):
        try:
            host, port = self.bind.get().rsplit(":", 1)
            ipaddress.ip_address(host.strip("[]"))
            if not 1 <= int(port) <= 65535 or not 1 <= int(self.limit.get()) <= 16_384:
                raise ValueError()
            if not Path(self.inbox.get()).is_absolute():
                raise ValueError()
        except ValueError:
            self.note.set(tr("Receiver operation failed."))
            return
        self.settings.update(inbox=self.inbox.get(), bind=self.bind.get(),
                             limit=self.limit.get(), auto=self.auto.get(), auto_video=self.auto_video.get())
        self.save_settings()
        self.stop()
        self.paused = False
        self.start()

    def save_settings(self):
        temp = self.settings_path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.settings), encoding="utf-8")
        temp.replace(self.settings_path)

    def authorize(self):
        selected = self.peers.selection()
        if not selected or selected[0] not in self.paired:
            return
        allowed = self.settings.setdefault("open_peers", [])
        peer = selected[0]
        if peer in allowed:
            allowed.remove(peer)
        elif messagebox.askyesno("Veyra", tr("Authorize automatic opening for selected device") + "?"):
            allowed.append(peer)
        else:
            return
        self.save_settings()
        self.note.set(tr("Saved automatic opening preferences"))
        self.command("peers")

    def set_startup(self):
        try:
            win.set_startup(self.startup.get())
        except OSError:
            self.startup.set(win.startup_enabled())
            self.note.set(tr("Receiver operation failed."))

    def configure_firewall(self, enabled):
        try:
            win.firewall(enabled)
            self.note.set(tr("Firewall request sent to Windows"))
        except OSError:
            self.note.set(tr("Receiver operation failed."))

    def toggle_receiving(self):
        self.paused = not self.paused
        if self.paused:
            self.stop()
            self.status.set(tr("Receiving paused"))
        else:
            self.start()

    def stop_discovery(self):
        if WINDOWS and self.discovery is not None:
            self.discovery.stop()
        elif self.discovery is not None and self.discovery.poll() is None:
            self.discovery.terminate()
            try:
                self.discovery.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.discovery.kill()
                self.discovery.wait()
        self.discovery = None

    def stop(self):
        self.online = False
        self.generation += 1
        self.stop_discovery()
        if self.proc is not None:
            if self.proc.poll() is None:
                self.command("stop")
                try:
                    self.proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.proc.terminate()
                    self.proc.wait()
            self.proc.stdin.close()
            self.proc = None
        if self.invite_timer is not None:
            self.root.after_cancel(self.invite_timer)
        self.expire_code()

    def close(self):
        self.closing = True
        self.stop()
        if self.tray is not None:
            self.tray.close()
        self.database.close()
        self.root.destroy()


def approved_video(path):
    signatures = {".mkv": b"\x1a\x45\xdf\xa3", ".webm": b"\x1a\x45\xdf\xa3"}
    suffix = path.suffix.lower()
    if suffix not in {".mp4", ".m4v", ".mov", *signatures} or not path.is_file() or path.is_symlink():
        return False
    with path.open("rb") as stream:
        header = stream.read(12)
    return header.startswith(signatures[suffix]) if suffix in signatures else header[4:8] == b"ftyp"


def main():
    session = win.Session() if WINDOWS else None
    try:
        if WINDOWS:
            if "--remove-firewall" in sys.argv or "--add-firewall" in sys.argv:
                try:
                    win.firewall("--add-firewall" in sys.argv)
                except OSError:
                    root = tk.Tk()
                    root.withdraw()
                    messagebox.showwarning("Veyra", tr("Receiver operation failed."))
                    root.destroy()
                return
            if "--shutdown" in sys.argv:
                session.signal("stop")
                return
            if not session.primary:
                if "--background" not in sys.argv:
                    session.signal("show")
                return
        Desktop(tk.Tk(), session, "--background" in sys.argv)
        tk.mainloop()
    finally:
        if session is not None:
            session.close()


if __name__ == "__main__":
    main()
