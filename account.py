"""The login of the app. Logins are made by the admin and checked online every 2 minutes, at the bot's own server.

Sent: username and password (only when logging in), a random number for this computer, the app's version,
if the bot is trading and how many trades are open, the bot's profit and loss of each day (so the admin can
help), and the MT5 account number (kept there only in scrambled form, so two bots can never trade the same
account). Never sent: the balance, Telegram messages, the Telegram login or the XM password.

Without internet the bot goes on for three days after the last good check. Open trades always keep their stop in MT5."""
import hashlib
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILE = HERE / "account.json"
SERVER = "https://hdwwoidswttoaiokkuvu.supabase.co/functions/v1/logins"
EVERY = 120
GRACE = 3 * 86400
ADMIN = ("list", "days", "add", "active", "reset", "remove")


class NoServer(Exception):
    """No answer: no internet, or the server is busy."""


class Denied(Exception):
    def __init__(self, text, why=""):
        super().__init__(text)
        self.why = why


def ask(action, **data):
    body = json.dumps({"action": action, **data}).encode()
    r = urllib.request.Request(SERVER, body, {"Content-Type": "application/json", "User-Agent": "SignalReaderBot"})
    try:
        with urllib.request.urlopen(r, timeout=20) as a:
            return json.loads(a.read(1_000_000))
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read(100_000))
            text, why = str(j["error"])[:300], str(j.get("why", ""))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise NoServer() from None
        if e.code >= 500:
            raise NoServer(text) from None
        raise Denied(text, why) from None
    except (OSError, ValueError) as e:
        raise NoServer() from e


class Account:
    def __init__(self):
        self.lock = threading.Lock()
        self.reason, self.changed = "", threading.Event()
        try:
            self.d = json.loads(FILE.read_text(encoding="utf-8"))
            if not isinstance(self.d, dict):
                raise ValueError
        except (OSError, ValueError):
            self.d = {}
        if not self.d.get("device"):
            self.d["device"] = secrets.token_hex(24)

    def save(self):
        part = FILE.with_suffix(".part")
        part.write_text(json.dumps(self.d), encoding="utf-8")
        os.replace(part, FILE)

    @property
    def ok(self):
        return bool(self.d.get("token")) and time.time() - self.d.get("checked", 0) < GRACE

    def version(self):
        try:
            return json.loads((HERE / "release.json").read_text(encoding="utf-8"))["label"]
        except (OSError, ValueError, KeyError):
            return ""

    def state(self):
        return {"ok": self.ok, "user": self.d.get("user") if self.ok else None, "reason": self.reason}

    def out(self, reason=""):
        with self.lock:
            for k in ("token", "user", "checked"):
                self.d.pop(k, None)
            self.reason = reason
            self.save()

    def login(self, username, password, again=""):
        """again: only for the very first login of the admin, which saves the password."""
        r = ask("login", username=username, password=password, again=again, device=self.d["device"], version=self.version())
        with self.lock:
            self.d.update(token=r["token"], user=r["user"], checked=time.time())
            self.reason = ""
            self.save()
        self.changed.set()

    def call(self, action, **data):
        return ask(action, token=self.d.get("token", ""), device=self.d["device"], version=self.version(), **data)

    def check(self, mt5=None, trading="", open_trades=0, history=None):
        """'' = fine, 'out' = must log in again, 'conflict' = another bot trades this MT5 account."""
        if not self.d.get("token"):
            return "out"
        used, data = self.d["token"], {"trading": trading, "open": open_trades}
        if mt5:
            data["mt5"] = mt5
        mark = hashlib.sha256(json.dumps([self.d.get("user", {}).get("username"), history]).encode()).hexdigest() if history else None
        if mark and mark != self.d.get("sent"):         # only when a day changed
            data["history"] = history
        try:
            r = self.call("check", **data)
        except NoServer:
            if self.ok:
                return ""
            self.out("I could not check your login for three days. Connect to the internet and log in again.")
            return "out"
        except Denied as e:
            if self.d.get("token") != used:         # logged in again in the meantime
                return ""
            if e.why not in ("login", "paused", "other"):
                return ""
            self.out(str(e))
            return "out"
        with self.lock:
            if self.d.get("token") == used:
                self.d.update(user=r["user"], checked=time.time())
                if mark:
                    self.d["sent"] = mark
                self.save()
        return "conflict" if r.get("conflict") else ""

    def logout(self):
        try:
            self.call("logout")
        except (NoServer, Denied):
            pass
        self.out()

    def password(self, old, new):
        r = self.call("password", old=old, password=new)
        with self.lock:
            self.d.update(token=r["token"], checked=time.time())
            self.save()


ACCOUNT = Account()
