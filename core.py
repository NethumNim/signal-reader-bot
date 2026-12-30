"""Settings, memory of handled messages, and what to do with each message."""
import configparser
import csv
import sqlite3
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from broker import Refused
from signal_parser import Unclear, parse, parse_command

HERE = Path(__file__).resolve().parent


def load_config(path=HERE / "settings.ini"):
    p = configparser.ConfigParser(inline_comment_prefixes=(";",))
    example = HERE / "settings.example.ini"
    if not Path(path).exists():
        Path(path).write_bytes(example.read_bytes())
    p.read([example, path], encoding="utf-8-sig")     # your settings win, new ones get a default
    s = p["bot"]
    c = SimpleNamespace(
        place_trades=s.getboolean("place_trades"), lot=s.getfloat("lot"),
        use_take_profits=s.getint("use_take_profits"),
        max_loss_per_signal=s.getfloat("max_loss_per_signal"),
        max_loss_per_day=s.getfloat("max_loss_per_day"),
        max_open_signals=s.getint("max_open_signals"),
        pending_hours=s.getfloat("pending_hours"),
        max_age_seconds=s.getint("max_age_seconds"), real_account=s.getint("real_account"))
    if min(c.lot, c.use_take_profits, c.max_loss_per_signal, c.max_loss_per_day,
           c.max_open_signals, c.pending_hours, c.max_age_seconds) <= 0:
        raise ValueError("settings.ini: only real_account may be 0")
    return c


class Handler:
    def __init__(self, broker, cfg, db=HERE / "bot.db", log=HERE / "messages.csv"):
        self.broker, self.cfg, self.log = broker, cfg, Path(log)
        self.db = sqlite3.connect(db)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS done(msg INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS tickets(msg INTEGER, ticket INTEGER, tp INTEGER);""")

    def write(self, msg_id, text, result):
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
        return note

    def _handle(self, msg_id, text, age, reply_to, edited):
        tickets = {t for t, in self.db.execute("SELECT ticket FROM tickets WHERE msg=?", (reply_to,))}
        if tickets and not edited:
            cmd = parse_command(text)
            if cmd and age <= self.cfg.max_age_seconds:
                return f"{cmd}: " + self.broker.manage(tickets, cmd)
        if self.db.execute("SELECT 1 FROM done WHERE msg=?", (msg_id,)).fetchone():
            return "CHECK: a signal already handled was edited. Trades were NOT changed" if edited else None
        s = parse(text)
        if s is None:
            if tickets:
                return "CHECK: a reply to your open signal. The bot did nothing"
            return None
        if age > self.cfg.max_age_seconds:
            raise Refused("the message is too old")
        what = f"{s.side} {s.symbol} entry {s.entry or 'now'} SL {s.sl} TP {s.tps[:self.cfg.use_take_profits]}"
        if not self.cfg.place_trades:
            return "READ OK (watch only, no trade): " + what
        # Saved BEFORE sending, so a crash can never send the same signal twice
        self.db.execute("INSERT INTO done VALUES(?)", (msg_id,))
        self.db.commit()

        def keep(ticket, n):
            self.db.execute("INSERT INTO tickets VALUES(?,?,?)", (msg_id, ticket, n))
            self.db.commit()
        return self.broker.trade(s, msg_id, keep)
