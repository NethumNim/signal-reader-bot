"""Settings, memory of handled messages, and what to do with each message."""
import configparser
import csv
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from broker import Refused, Unsure
from signal_parser import Unclear, news, parse, parse_command

HERE = Path(__file__).resolve().parent
SAME_SIGNAL_HOURS = 12         # the same signal posted again within this time is not traded twice


def load_config(path=HERE / "settings.ini"):
    p = configparser.ConfigParser(inline_comment_prefixes=(";",))
    example = HERE / "settings.example.ini"
    if not Path(path).exists():
        Path(path).write_bytes(example.read_bytes())
    p.read([example, path], encoding="utf-8-sig")     # your settings win, new ones get a default
    s = p["bot"]
    own = configparser.ConfigParser(inline_comment_prefixes=(";",))
    own.read(path, encoding="utf-8-sig")
    if not own.has_option("bot", "limits_version") and s.getfloat("max_loss_per_signal") == 10:
        s["max_loss_per_signal"] = "20"         # the old standard limit was 10; the owner raised it on 31 Dec 2026
    c = SimpleNamespace(
        place_trades=s.getboolean("place_trades"), lot=s.getfloat("lot"),
        use_take_profits=s.getint("use_take_profits"),
        max_loss_per_signal=s.getfloat("max_loss_per_signal"),
        max_loss_per_day=s.getfloat("max_loss_per_day"),
        practice_loss_per_signal=s.getfloat("practice_loss_per_signal"),
        practice_loss_per_day=s.getfloat("practice_loss_per_day"),
        max_open_signals=s.getint("max_open_signals"),
        pending_hours=s.getfloat("pending_hours"),
        max_age_seconds=s.getint("max_age_seconds"), real_account=s.getint("real_account"))
    if min(c.lot, c.use_take_profits, c.max_loss_per_signal, c.max_loss_per_day,
           c.practice_loss_per_signal, c.practice_loss_per_day,
           c.max_open_signals, c.pending_hours, c.max_age_seconds) <= 0:
        raise ValueError("settings.ini: only real_account may be 0")
    return c


class Handler:
    def __init__(self, broker, cfg, db=HERE / "bot.db", log=HERE / "messages.csv"):
        self.broker, self.cfg, self.log, self.book = broker, cfg, Path(log), None
        self.db = sqlite3.connect(db)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS done(msg INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS tickets(msg INTEGER, ticket INTEGER, tp INTEGER);
            CREATE TABLE IF NOT EXISTS traded(signal TEXT PRIMARY KEY, time REAL);
            CREATE TABLE IF NOT EXISTS seen(msg INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS channel(id INTEGER);""")

    def use_channel(self, chat):
        """Message numbers start again in every channel, so the memory of another channel must go."""
        old = self.db.execute("SELECT id FROM channel").fetchone()
        if old and old[0] != chat:
            for t in ("done", "tickets", "seen"):
                self.db.execute(f"DELETE FROM {t}")
        self.db.execute("DELETE FROM channel")
        self.db.execute("INSERT INTO channel VALUES(?)", (chat,))
        self.db.commit()

    def first_time(self):
        return self.db.execute("SELECT 1 FROM seen").fetchone() is None

    def new(self, msg_id):
        """True only once for each message, so it does not matter how often it is offered."""
        n = self.db.execute("INSERT OR IGNORE INTO seen VALUES(?)", (msg_id,)).rowcount
        self.db.execute("DELETE FROM seen WHERE msg <= (SELECT MAX(msg) FROM seen) - 5000")
        self.db.commit()
        return n == 1

    def write(self, msg_id, text, result):
        try:
            self._write(msg_id, text, result)
        except OSError as e:            # for example the file is open in Excel
            print("The list of messages could not be saved:", e, flush=True)

    def _write(self, msg_id, text, result):
        new = not self.log.exists()
        with self.log.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["time", "message id", "message", "result"])
            w.writerow([datetime.now().isoformat(" ", "seconds"), msg_id, text, result])

    def handle(self, msg_id, text, age, reply_to=None, edited=False):
        """Returns a note for the user, or None if the message was only chat."""
        try:
            note = self._handle(msg_id, text, age, reply_to, edited)
        except Unclear as e:
            note = f"SKIPPED, not clear: {e}"
        except Refused as e:
            note = f"NOT TRADED: {e}"
        self.write(msg_id, text, note or "not a signal")
        if self.book and not edited:
            try:
                self.book.see(msg_id, text, time.time() - max(0, age), reply_to)
            except Exception as e:
                print("Not noted for learning:", repr(e), flush=True)
        return note

    def usually_loses(self, s):
        """What the bot learned by itself (learn.py). For now only used with practice money."""
        try:
            return bool(self.book and self.broker.practice() and self.book.expects_loss(s))
        except Exception as e:                  # learning must never stop a trade by accident
            print("Learning was not used:", repr(e), flush=True)
            return False

    def key(self, s):
        return f"{s.side} {s.symbol} {s.sl} {s.tps[:self.cfg.use_take_profits]}"

    def changed(self, text):
        """Did an edit change the prices? Channels often edit only a word or an emoji."""
        try:
            s = parse(text)
        except Unclear:
            return True
        return s is None or self.db.execute("SELECT 1 FROM traded WHERE signal=?", (self.key(s),)).fetchone() is None

    def sent(self):
        return self.db.execute("SELECT msg, tp FROM tickets").fetchall()

    def _handle(self, msg_id, text, age, reply_to, edited):
        tickets = {t for t, in self.db.execute("SELECT ticket FROM tickets WHERE msg=?", (reply_to,))}
        if tickets and not edited:
            cmd = parse_command(text)
            if cmd and age <= self.cfg.max_age_seconds:
                did = self.broker.manage(tickets, cmd)
                if news(text) is not None and did == self.broker.NOTHING:
                    return None         # "TARGET 1 HIT" when nothing is waiting: no need to tell
                return f"{cmd}: {did}"
        if self.db.execute("SELECT 1 FROM done WHERE msg=?", (msg_id,)).fetchone():
            return "CHECK: the channel changed this signal later. The trade stayed as it was" if edited and self.changed(text) else None
        s = parse(text)
        if s is None:
            if tickets and news(text) is None:
                return "CHECK: a reply to your open signal. The bot did nothing"
            return None
        if age > self.cfg.max_age_seconds:
            if edited:
                return None             # an old message was touched up: nothing new
            raise Refused("the message is too old")
        what = f"{s.side} {s.symbol} entry {s.entry or 'now'} SL {s.sl} TP {s.tps[:self.cfg.use_take_profits]}"
        if not self.cfg.place_trades:
            return "READ OK (watch only, no trade): " + what
        if self.usually_loses(s):
            raise Refused("the bot has learned that signals like this usually lose")
        same = self.key(s)
        if self.db.execute("SELECT 1 FROM traded WHERE signal=? AND time>?",
                           (same, time.time() - SAME_SIGNAL_HOURS * 3600)).fetchone():
            raise Refused("the same signal was posted again, it was already traded")
        # Saved BEFORE sending, so a crash can never send the same signal twice
        self.db.execute("INSERT INTO done VALUES(?)", (msg_id,))
        self.db.execute("INSERT OR REPLACE INTO traded VALUES(?,?)", (same, time.time()))
        self.db.commit()

        def keep(ticket, n):
            self.db.execute("INSERT INTO tickets VALUES(?,?,?)", (msg_id, ticket, n))
            self.db.commit()
        try:
            return self.broker.trade(s, msg_id, keep)
        except Unsure:
            raise
        except Refused:             # nothing was opened, so the same signal may come again
            self.db.execute("DELETE FROM traded WHERE signal=?", (same,))
            self.db.commit()
            raise
