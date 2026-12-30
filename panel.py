"""The app window. A small page only this computer can open. Its only control is start / pause.
It can never choose a real account: that is locked in settings.ini."""
import csv
import json
import os
import re
import secrets
import subprocess
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from setup_flow import SETUP, Problem, forget_channel

HERE = Path(__file__).resolve().parent
PORT = 8765
NOTE = {"text": "", "update": "checking", "next": None, "checks": 0}     # update: checking, ok, new or error
TOKEN = secrets.token_urlsafe(24)       # only our own page knows it
RUN = secrets.token_hex(4)              # changes when the app restarts, so the window reloads itself
RESTART = threading.Event()
QUIT = threading.Event()
CHECK = threading.Event()               # "Check for updates" was pressed
SETTING = re.compile(r"^(place_trades\s*=\s*)(\w+)", re.M)


def settings_text():
    f = HERE / "settings.ini"
    if not f.exists():
        f.write_bytes((HERE / "settings.example.ini").read_bytes())
    return f.read_bytes().decode("utf-8-sig")


def set_trading(on):
    if (SETTING.search(settings_text())[2].lower() in ("yes", "true", "on", "1")) == on:
        return                          # pressed twice: nothing to do, no second restart
    new = SETTING.sub(lambda m: m[1] + ("yes" if on else "no"), settings_text(), count=1)
    (HERE / "settings.ini").write_bytes(new.encode("utf-8"))
    RESTART.set()


def state():
    try:
        s = json.loads((HERE / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    s["running"] = time.time() - s.get("time", 0) < 20
    rows = []
    try:
        with (HERE / "messages.csv").open(encoding="utf-8-sig", newline="") as f:
            for r in deque(csv.reader(f), 400):
                if len(r) == 4 and r[0] != "time" and r[3] != "not a signal":
                    rows.append({"time": r[0], "message": r[2][:400], "result": r[3]})
    except OSError:
        pass
    s["rows"] = rows[::-1][:40]
    s["build"] = (HERE / "BUILD").read_text().strip()
    s["note"], s["update"], s["run"], s["next"] = NOTE["text"], NOTE["update"], RUN, NOTE["next"]
    s["checks"] = NOTE["checks"]
    try:
        s["history"] = json.loads((HERE / "history.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s["history"] = None
    version = HERE / "version.txt"
    s["news"] = version.read_text(encoding="utf-8") if version.exists() else ""
    s["setup"] = SETUP.state()
    text = settings_text()
    s["on"] = SETTING.search(text)[2].lower() in ("yes", "true", "on", "1")
    s["real"] = not re.search(r"^real_account\s*=\s*0\s*$", text, re.M)
    s["logo"] = (HERE / "dragora-logo.png").exists()
    return s


class Page(BaseHTTPRequestHandler):
    def ours(self):
        return self.headers.get("Host") == f"127.0.0.1:{PORT}"

    def do_POST(self):
        if not self.ours() or not secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self.send_error(403)
        if self.path in ("/start", "/pause"):
            set_trading(self.path == "/start")
            return self.reply({})
        if self.path == "/check":
            self.reply({"checks": NOTE["checks"]})
            return CHECK.set()
        if self.path == "/quit":
            self.reply({})
            return QUIT.set()
        if self.path == "/channel":         # pick another channel
            if not SETUP.active:
                set_trading(False)
                forget_channel()
                RESTART.set()
            return self.reply({})
        if not self.path.startswith("/setup/"):
            return self.send_error(404)
        try:
            size = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(min(size, 4096)) or b"{}")
            self.reply(SETUP.do(self.path[7:], data))
        except Problem as e:
            self.reply({"error": str(e)})
        except (ValueError, AttributeError):
            self.reply({"error": "Please check what you typed."})

    def reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.ours():
            return self.send_error(403)
        if self.path == "/":
            body, kind = (HERE / "panel.html").read_bytes().replace(b"__TOKEN__", TOKEN.encode()), "text/html; charset=utf-8"
        elif self.path == "/state":
            body, kind = json.dumps(state()).encode(), "application/json"
        elif self.path == "/dragora-logo.png" and (HERE / "dragora-logo.png").exists():
            body, kind = (HERE / "dragora-logo.png").read_bytes(), "image/png"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = False         # so a second copy of the bot cannot start
    daemon_threads = True


def serve():
    """Raises OSError if the bot is already running on this computer."""
    s = Server(("127.0.0.1", PORT), Page)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def open_window():
    url = f"http://127.0.0.1:{PORT}/"
    for root in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(root, "")) / "Microsoft/Edge/Application/msedge.exe"
        if os.environ.get(root) and edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", "--window-size=1180,900"])
            return
    webbrowser.open(url)
