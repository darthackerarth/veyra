#!/usr/bin/env python3
"""Veyra desktop application. The Rust receiver owns all network traffic."""
import ipaddress
import json
import locale
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

BG, SURFACE, TEXT, MUTED, ACCENT = "#0b1420", "#162536", "#eef7ff", "#a9bdd1", "#51e6f7"
VIDEO = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".mp3", ".ogg", ".flac", ".wav", ".m4a"}
PORT = 49735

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
    "URL": "Link", "File": "Arquivo", "Waiting for a transfer": "Aguardando transferência",
}

def tr(value):
    return PT.get(value, value) if locale.getlocale()[0] == "pt_BR" else value


def addresses():
    try:
        result = subprocess.run(["ip", "-j", "address", "show", "up"], capture_output=True,
                                text=True, check=True, timeout=3)
        return ", ".join(a["local"] for iface in json.loads(result.stdout)
                         for a in iface.get("addr_info", [])
                         if a["scope"] in {"global", "site"} and a["family"] in {"inet", "inet6"})
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


class Desktop:
    def __init__(self, root):
        self.root = root
        self.state = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "veyra"
        self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
        if self.state.is_symlink() or self.state.stat().st_mode & 0o077 or self.state.stat().st_uid != os.getuid():
            raise PermissionError("Veyra state must be an owned private directory (0700)")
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
        self.build()
        self.refresh_history()
        self.start()
        self.root.after(75, self.drain)

    def build(self):
        root = self.root
        root.title("Veyra")
        root.geometry("820x610")
        root.minsize(620, 500)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=SURFACE, foreground=TEXT, fieldbackground=BG,
                        bordercolor=SURFACE, font=("Sans", 11))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(16, 9))
        style.configure("TButton", padding=(10, 7))
        style.configure("Treeview", rowheight=30)
        style.map("Treeview", background=[("selected", "#24506b")], foreground=[("selected", TEXT)])
        style.map("TButton", background=[("active", "#24506b")])
        hero = tk.Frame(root, bg=BG)
        hero.pack(fill="x", padx=28, pady=(21, 16))
        tk.Label(hero, text="Veyra ↗", bg=BG, fg=ACCENT, font=("Sans", 30, "bold")).pack(anchor="w")
        tk.Label(hero, text="Swipe. Send. Continue.", bg=BG, fg=MUTED, font=("Sans", 12)).pack(anchor="w")
        tk.Label(hero, textvariable=self.status, bg=BG, fg=ACCENT, anchor="w",
                 wraplength=730).pack(fill="x", pady=(8, 0))
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=28)
        devices, activity, settings = [ttk.Frame(tabs, padding=14) for _ in range(3)]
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
        ttk.Label(devices, text=f"{tr('Local addresses')}  {addresses() or tr('No local addresses detected.')}",
                  wraplength=680).pack(anchor="w", pady=(9, 0))

        self.history = ttk.Treeview(activity, columns=("name", "date"), show="headings", selectmode="browse")
        self.history.heading("name", text=tr("Transfer"))
        self.history.heading("date", text=tr("Received"))
        self.history.column("date", width=190)
        self.history.pack(fill="both", expand=True)
        self.button(activity, "Open selected", self.open_selected).pack(side="left", pady=(8, 0))
        self.button(activity, "Open folder", lambda: self.launch(["xdg-open", self.inbox.get()])).pack(side="right", pady=(8, 0))

        for label, variable in (("Receiving folder", self.inbox), ("Listen address and port", self.bind),
                                ("File limit (MiB)", self.limit)):
            ttk.Label(settings, text=tr(label)).pack(anchor="w")
            row = ttk.Frame(settings)
            row.pack(fill="x", pady=(3, 10))
            ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)
            if variable is self.inbox:
                self.button(row, "Choose…", self.choose_folder).pack(side="right", padx=(8, 0))
        ttk.Checkbutton(settings, text=tr("Open incoming web links automatically"), variable=self.auto).pack(anchor="w")
        self.button(settings, "Apply and restart", self.apply).pack(anchor="w", pady=(12, 0))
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
        default_daemon = Path(__file__).resolve().parents[2] / "target/release/veyra-daemon"
        daemon = os.environ.get("VEYRA_DAEMON") or shutil.which("veyra-daemon") or str(default_daemon)
        try:
            self.proc = subprocess.Popen([daemon, str(self.state), self.inbox.get(), self.bind.get(), self.limit.get()],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         text=True, encoding="utf-8", bufsize=1)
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
        self.root.after(75, self.drain)

    def handle(self, event):
        kind = event["type"]
        if kind == "ready":
            self.status.set(f"{tr('Receiver is listening')} · {event['address']}")
            self.command("peers")
            host, port = event["address"].rsplit(":", 1)
            if host in ("0.0.0.0", "[::]"):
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
            self.stop_discovery()
            self.status.set(f"{tr('Receiver unavailable')} · {event['reason']}")
        elif kind == "invite":
            self.invite_code.set(event["code"])
            if self.invite_timer:
                self.root.after_cancel(self.invite_timer)
            self.invite_timer = self.root.after(120_000, self.expire_code)
        elif kind == "peers_changed":
            self.invite_code.set("")
            self.command("peers")
        elif kind == "peers":
            self.peers.delete(*self.peers.get_children())
            for peer in event["peers"]:
                self.peers.insert("", "end", iid=peer["device"], text=peer["label"])
        elif kind == "progress":
            self.progress["value"] = 100 * event["offset"] / max(1, event["size"])
            self.note.set(f"{tr('Transfer')} · {event['offset']:,} / {event['size']:,} B")
        elif kind in {"url", "file"}:
            label = event.get("name", "")
            self.database.execute("INSERT OR IGNORE INTO history(id,kind,name,path) VALUES(?,?,?,?)",
                                  (event["id"], kind, label, event.get("path", "")))
            self.database.execute("DELETE FROM history WHERE id IN (SELECT id FROM history ORDER BY rowid DESC LIMIT -1 OFFSET 500)")
            self.database.commit()
            if kind == "url":
                self.links[event["id"]] = event["url"]
                if len(self.links) > 500:
                    del self.links[next(iter(self.links))]
                if self.settings.get("auto", False):
                    self.launch(["xdg-open", event["url"]])
            self.progress["value"] = 100
            self.note.set(tr("Received"))
            self.refresh_history()
        elif kind == "control_error":
            self.note.set(tr("Receiver operation failed."))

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

    def open_selected(self):
        selected = self.history.selection()
        if not selected:
            return
        item = selected[0]
        kind, path = self.database.execute("SELECT kind,path FROM history WHERE id=?", (item,)).fetchone()
        if kind == "url" and item in self.links:
            url = self.links[item]
            if messagebox.askyesno("Veyra", f"{tr('Open this item?')}\n\n{url}"):
                self.launch(["xdg-open", url])
        elif kind == "file":
            if Path(path).suffix.lower() not in VIDEO or not shutil.which("mpv"):
                messagebox.showinfo("Veyra", tr("Install mpv to play received audio and video. Other files can be found in the receiving folder."))
            elif not Path(path).is_file():
                self.note.set(tr("Receiver operation failed."))
            elif messagebox.askyesno("Veyra", f"{tr('Open this item?')}\n\n{Path(path).name}"):
                self.launch(["mpv", "--no-config", "--load-scripts=no", "--ytdl=no", "--", path])

    def launch(self, arguments):
        try:
            subprocess.Popen(arguments, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.note.set(tr("Receiver operation failed."))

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
        self.settings = {"inbox": self.inbox.get(), "bind": self.bind.get(),
                         "limit": self.limit.get(), "auto": self.auto.get()}
        temp = self.settings_path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.settings), encoding="utf-8")
        temp.replace(self.settings_path)
        self.stop()
        self.start()

    def stop_discovery(self):
        if self.discovery is not None and self.discovery.poll() is None:
            self.discovery.terminate()
            try:
                self.discovery.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.discovery.kill()
                self.discovery.wait()
        self.discovery = None

    def stop(self):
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
        self.stop()
        self.database.close()
        self.root.destroy()


if __name__ == "__main__":
    Desktop(tk.Tk())
    tk.mainloop()
