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
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from account import ACCOUNT, ADMIN, Denied, NoServer
from setup_flow import SETUP, Problem, forget_channel
from signal_parser import Unclear, parse

HERE = Path(__file__).resolve().parent
PORT = 8765
NOTE = {"text": "", "update": "checking", "next": None, "checks": 0}     # update: checking, ok, new or error
TOKEN = secrets.token_urlsafe(24)       # only our own page knows it
RUN = secrets.token_hex(4)              # changes when the app restarts, so the window reloads itself
RESTART = threading.Event()
QUIT = threading.Event()
STOPPED = {"text": ""}                  # why trading was paused by itself, shown in the window
NO_SERVER = "Cannot check your login. Check your internet and try again."
CHECK = threading.Event()               # "Check for updates" was pressed
SETTING = re.compile(r"^(place_trades\s*=\s*)(\w+)", re.M)


def settings_text():
    f = HERE / "settings.ini"
    if not f.exists():
        f.write_bytes((HERE / "settings.example.ini").read_bytes())
    return f.read_bytes().decode("utf-8-sig")


def set_trading(on):
    if trading_on() == on:
        return                          # pressed twice: nothing to do, no second restart
    new = SETTING.sub(lambda m: m[1] + ("yes" if on else "no"), settings_text(), count=1)
    (HERE / "settings.ini").write_bytes(new.encode("utf-8"))
    RESTART.set()


def trading_on():
    return SETTING.search(settings_text())[2].lower() in ("yes", "true", "on", "1")


def mt5_number():
    """The MT5 account the bot sees now, or None."""
    try:
        s = json.loads((HERE / "status.json").read_text(encoding="utf-8"))
        return s.get("login") if time.time() - s.get("time", 0) < 30 else None
    except (OSError, ValueError):
        return None


def activity():
    """What the login check tells the admin: trading or not, open trades, and the result of each day."""
    d = {}
    try:
        s = json.loads((HERE / "status.json").read_text(encoding="utf-8"))
        if trading_on() and time.time() - s.get("time", 0) < 30 and s.get("mode") in ("DEMO", "REAL") and not s.get("joining"):
            d = {"mt5": s.get("login"), "trading": s["mode"], "open_trades": sum(not t.get("waiting") for t in s.get("trades", []))}
    except (OSError, ValueError):
        pass
    try:
        h = json.loads((HERE / "history.json").read_text(encoding="utf-8"))
        d["history"] = {"login": h["login"], "mode": h["mode"], "days": h["days"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return d


SAME_ACCOUNT = "Another bot is trading this same XM account. Only one bot may use an account, so this one is paused."


def account_action(action, d):
    """Login, own password, and the admin's friends list. Returns the answer for the window."""
    def t(k, n=200):
        return str(d.get(k) or "")[:n]
    try:
        if action == "login":
            ACCOUNT.login(t("username").strip(), t("password"), t("again"))
            return {}
        if action == "logout":
            set_trading(False)
            ACCOUNT.logout()
            RESTART.set()
            return {}
        if action == "password":
            ACCOUNT.password(t("old"), t("password"))
            return {}
        if action in ADMIN:
            data = {"username": t("username").strip(), "name": t("name").strip(), "password": t("password"), "id": t("id"), "active": d.get("active") is True}
            return ACCOUNT.call(action, **data)
    except Denied as e:
        return {"error": str(e), "why": e.why}
    except NoServer:
        return {"error": NO_SERVER}
    return {"error": "Unknown button."}


LAST = {"status": {}, "rows": [], "size": None}


def signal_of(text):
    """The prices in a message, for the picture in the window."""
    try:
        s = parse(text)
    except Unclear:
        return None
    if not s:
        return None
    start = s.entry[1 if s.side == "BUY" else 0] if s.entry else None
    return dict(side=s.side, symbol=s.symbol, start=start, sl=s.sl, goals=s.tps[:2])


def saved(name, empty):
    """A small file the bot keeps for the window. Read again only when it changed."""
    f = HERE / name
    try:
        at = f.stat().st_mtime_ns
        if LAST.get(name, (0,))[0] != at:
            LAST[name] = (at, json.loads(f.read_text(encoding="utf-8")))
        return LAST[name][1]
    except (OSError, ValueError):
        return LAST[name][1] if name in LAST else empty


def when(text):
    """The clock of this computer as real time. The window shows everything in Sri Lanka time."""
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return 0


def message_rows():
    """The newest messages. Reads only the end of the file, and only when it changed."""
    f = HERE / "messages.csv"
    try:
        size = f.stat().st_size
        if size == LAST["size"]:
            return LAST["rows"]
        with f.open("rb") as h:
            h.seek(max(0, size - 600_000))
            text = h.read().decode("utf-8-sig" if size <= 600_000 else "utf-8", "replace")
        rows = [{"time": r[0], "id": r[1], "at": when(r[0]), "message": r[2][:400], "result": r[3], "sig": signal_of(r[2])} for r in csv.reader(text.splitlines(keepends=True))
                if len(r) == 4 and re.match(r"\d{4}-\d\d-\d\d ", r[0]) and r[3] != "not a signal"]
        LAST.update(size=size, rows=rows[::-1][:80])
    except (OSError, csv.Error):
        pass
    return LAST["rows"]


def state():
    try:
        s = json.loads((HERE / "status.json").read_text(encoding="utf-8"))
        LAST["status"] = dict(s)
    except (OSError, ValueError):
        s = dict(LAST["status"])
    s["running"] = time.time() - s.get("time", 0) < 20
    s["rows"] = message_rows()
    s["mine"] = dict(list(saved("trades.json", {}).items())[-100:])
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
    s["account"], s["stopped"] = ACCOUNT.state(), STOPPED["text"]
    text = settings_text()
    s["on"] = trading_on()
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
            if self.path == "/start":
                if not ACCOUNT.ok:
                    return self.reply({"error": "Log in first."})
                if ACCOUNT.check(mt5_number()) == "conflict":
                    return self.reply({"error": SAME_ACCOUNT})
                STOPPED["text"] = ""
            set_trading(self.path == "/start")
            return self.reply({})
        if self.path == "/check":
            self.reply({"checks": NOTE["checks"]})
            return CHECK.set()
        if self.path == "/again":           # something was fixed: look now
            (HERE / "again.flag").touch()
            return self.reply({"at": time.time()})
        if self.path == "/quit":
            self.reply({})
            return QUIT.set()
        if self.path == "/channel":         # pick another channel
            if not SETUP.active:
                set_trading(False)
                forget_channel()
                RESTART.set()
            return self.reply({})
        if self.path.startswith("/account/"):
            try:
                size = int(self.headers.get("Content-Length") or 0)
                return self.reply(account_action(self.path[9:], json.loads(self.rfile.read(min(size, 4096)) or b"{}")))
            except (ValueError, AttributeError):
                return self.reply({"error": "Please check what you typed."})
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
        elif self.path == "/market":
            body = json.dumps(dict(market=saved("market.json", None), learned=saved("learned.json", None),
                                   channels=saved("channels.json", []))).encode()
            kind = "application/json"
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
