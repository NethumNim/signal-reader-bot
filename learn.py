"""The bot studies by itself. It checks what every signal of the channel really did, with XM's own prices,
and learns which kinds of signals lose. It can only make the bot trade LESS, never more or bigger."""
import bisect
import json
import re
import sqlite3
import statistics
import time
from pathlib import Path

from broker import mt5_time
from signal_parser import Unclear, parse, parse_command

HERE = Path(__file__).resolve().parent
NEED = 100              # signals of one kind before the bot may have an opinion
SURE = -2.8             # how clearly they must lose (about 1 in 400 by luck, for one kind)
RECENT = 30             # the newest ones must lose too
KEEP_DAYS = 10          # a trade still open after this is counted at the price of that moment
# Reasons that mean "this channel writes its signals in a way I do not know". Other reasons are normal chat.
NOT_READ = re.compile(r"no stop loss|no symbol|no take profit|not clear|not one clear|in pips|not in order|wrong side|"
                      r"without an entry|not between|more than one symbol")
RULE = 20               # the Channels page also shows the result with this limit per signal, in dollars
KINDS = {"side": "BUY SELL", "part": "Asia London New-York", "trend": "with against", "stop": "small big",
         "before": "loss win"}


def outcome(s, start, rates, point, orders=(), wait_hours=4, targets=2):
    """What the bot's trades on signal s would have done. rates: one-minute bars, oldest first. start: server time.
    Returns (state, result, end): state "open" = not finished yet, "none" = no trade, "done".
    result: 1 = won as much as was at risk, -1 = lost all that was at risk."""
    buy, sign = s.side == "BUY", 1 if s.side == "BUY" else -1
    bars = [b for b in rates if b["time"] >= start - start % 60 + 60]
    if not bars:
        return "open", None, None
    gap = lambda b: float(b["spread"]) * point
    now = float(bars[0]["open"]) + (gap(bars[0]) if buy else 0)
    near = s.entry[1 if buy else 0] if s.entry else now
    tps, sl = s.tps[:targets], s.sl
    if (now - sl) * sign <= 0 or (tps[0] - now) * sign <= 0:
        return "none", None, None
    past, slack = (now - near) * sign, abs(near - sl) * 0.10
    if s.kind == "STOP":
        if past > slack:
            return "none", None, None
        waiting = past < 0
    else:
        waiting = past > (0 if s.kind == "LIMIT" else slack)
    entry, left, total, risk = (None if waiting else now), list(tps), 0.0, None
    orders = sorted(orders)
    for b in bars:
        t, high, low, first, sp = int(b["time"]), float(b["high"]), float(b["low"]), float(b["open"]), gap(b)
        out_first, out_high, out_low = (first, high, low) if buy else (first + sp, high + sp, low + sp)    # to close
        while orders and orders[0][0] <= t:
            do = orders.pop(0)[1]
            if entry is None and do in ("CLOSE", "CANCEL"):
                return "none", None, None
            if entry is not None and do == "CLOSE":
                total += sum((out_first - entry) * sign for _ in left)
                return "done", total / (risk or abs(entry - s.sl)) / len(tps), t
            if entry is not None and do == "BREAKEVEN" and (out_first - entry) * sign > 0:
                sl = entry
        just = False
        if entry is None:
            if t > start + wait_hours * 3600:
                return "none", None, None
            in_high, in_low = (high + sp, low + sp) if buy else (high, low)
            down = buy != (s.kind == "STOP")            # the price has to come down to the entry
            if (in_low > near) if down else (in_high < near):
                continue
            entry, just = near, True
        risk = risk or abs(entry - s.sl)
        if (out_low <= sl) if buy else (out_high >= sl):            # both in one minute: count the loss
            price = sl if just else (min(sl, out_first) if buy else max(sl, out_first))
            total += sum((price - entry) * sign for _ in left)
            return "done", total / risk / len(tps), t
        while left and not just and ((out_high >= left[0]) if buy else (out_low <= left[0])):
            total += (left.pop(0) - entry) * sign
        if not left:
            return "done", total / risk / len(tps), t
        if t > start + KEEP_DAYS * 86400:
            total += sum((out_first - entry) * sign for _ in left)
            return "done", total / risk / len(tps), t
    return "open", None, None


def part_of_day(t):
    hour = time.gmtime(t).tm_hour
    return "London" if 7 <= hour < 13 else "New-York" if 13 <= hour < 21 else "Asia"


def losing_kinds(rows):
    """rows, oldest first: ({"side": "BUY", ...}, result). Returns the kinds that clearly lose, like [("side", "BUY")]."""
    found = []
    for name, values in KINDS.items():
        for value in values.split():
            r = [x for kind, x in rows if kind.get(name) == value]
            if len(r) < NEED:
                continue
            spread, half = statistics.stdev(r), len(r) // 2
            if spread and statistics.mean(r) / (spread / len(r) ** 0.5) <= SURE and max(
                    statistics.mean(r[:half]), statistics.mean(r[half:]), statistics.mean(r[-RECENT:])) < 0:
                found.append((name, value))
    return found


class Book:
    def __init__(self, broker, cfg, path=HERE / "learn.db"):
        self.broker, self.cfg, self.chat, self.bad, self.middle = broker, cfg, 0, [], 0.0
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS notes(chat INTEGER, msg INTEGER, time REAL, signal TEXT, state TEXT, tries INTEGER,
                trend TEXT, size REAL, result REAL, ended REAL, PRIMARY KEY(chat, msg));
            CREATE TABLE IF NOT EXISTS orders(chat INTEGER, msg INTEGER, about INTEGER, time REAL, do TEXT, PRIMARY KEY(chat, msg));
            CREATE TABLE IF NOT EXISTS read(chat INTEGER PRIMARY KEY, last INTEGER);""")
        self.db.execute("CREATE TABLE IF NOT EXISTS facts(name TEXT PRIMARY KEY, value REAL)")
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        self.db.execute("INSERT OR IGNORE INTO facts VALUES('since', ?)", (midnight,))      # the window starts fresh here
        self.db.commit()
        if "usd" not in [c[1] for c in self.db.execute("PRAGMA table_info(notes)")]:        # new in build 24
            self.db.execute("ALTER TABLE notes ADD COLUMN usd REAL")
            self.db.execute("UPDATE notes SET state='open', tries=0 WHERE state='done'")    # look them up again
            self.db.commit()

        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS channels(chat INTEGER PRIMARY KEY, name TEXT, first REAL, seen INTEGER, pictures INTEGER);
            CREATE TABLE IF NOT EXISTS unread(chat INTEGER, msg INTEGER, text TEXT, why TEXT, PRIMARY KEY(chat, msg));""")
        if "risk" not in [c[1] for c in self.db.execute("PRAGMA table_info(notes)")]:       # new in build 26
            self.db.execute("ALTER TABLE notes ADD COLUMN risk REAL")
            self.db.execute("UPDATE notes SET risk=abs(usd/result) WHERE state='done' AND result<>0")
            self.db.execute("UPDATE notes SET state='open', tries=0 WHERE risk IS NULL")
        self.db.commit()
        self.progress = None                                # (done, all) while many signals are being checked

    def use_channel(self, chat, name=None):
        self.chat = chat
        self.db.execute("INSERT OR IGNORE INTO channels VALUES(?,?,(SELECT min(time) FROM notes WHERE chat=?),0,0)",
                        (chat, name or "Telegram channel", chat))
        if name:
            self.db.execute("UPDATE channels SET name=? WHERE chat=?", (name, chat))
        self.db.commit()
        self.study()

    def passed(self, when, picture=False):
        """One older or new message went by. Remembers how far back the bot has looked."""
        self.db.execute("UPDATE channels SET seen=seen+1, pictures=pictures+?, first=min(coalesce(first, ?), ?) WHERE chat=?",
                        (int(picture), when, when, self.chat))

    def newest_symbol(self):
        r = self.db.execute("SELECT signal FROM notes WHERE chat=? ORDER BY msg DESC LIMIT 1", (self.chat,)).fetchone()
        return json.loads(r[0])["symbol"] if r else "GOLD"

    def last(self):
        r = self.db.execute("SELECT last FROM read WHERE chat=?", (self.chat,)).fetchone()
        return r[0] if r else 0

    def read_until(self, msg):
        self.db.execute("INSERT OR REPLACE INTO read VALUES(?,?)", (self.chat, msg))
        self.db.commit()

    def see(self, msg, text, when, reply_to=None):
        """Every message once, old and new. when: normal (UTC) time."""
        do = parse_command(text) if reply_to else None
        if do:
            self.db.execute("INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?)", (self.chat, msg, reply_to, when, do))
            return self.db.commit()
        try:
            s = parse(text)
        except Unclear as e:
            words, numbers = text.upper(), re.findall(r"\d{2,}(?:[.,]\d+)?", text)
            if NOT_READ.search(str(e)) and len(text) < 500 and re.search(r"\b(BUY|SELL|LONG|SHORT)\b", words) and (
                    len(numbers) > 1 or len(text) < 60):
                self.db.execute("INSERT OR IGNORE INTO unread VALUES(?,?,?,?)", (self.chat, msg, text[:400], str(e)))
                self.db.commit()
            return
        if s:
            self.db.execute("INSERT OR IGNORE INTO notes(chat, msg, time, signal, state, tries) VALUES(?,?,?,?,'open',0)",
                            (self.chat, msg, when, json.dumps(vars(s))))
            self.db.commit()

    def unfinished(self):
        return self.db.execute("SELECT msg, time, signal, tries FROM notes WHERE chat=? AND state='open' ORDER BY msg DESC",
                               (self.chat,)).fetchall()

    def bars(self, name, start, end):
        r = self.broker.mt5.copy_rates_range(name, self.broker.mt5.TIMEFRAME_M1, int(start), int(end))
        return [] if r is None else r

    @staticmethod
    def direction(s, bars):
        """With or against the move of the last 4 hours."""
        if len(bars) < 60:
            return None
        moved = (float(bars[-1]["close"]) - float(bars[0]["open"])) * (1 if s.side == "BUY" else -1)
        return "with" if moved > 0 else "against"

    def finish(self, msg, when, signal, tries):
        """Looks up what the signal did. Called again later while it is still running."""
        s = read_signal(signal)
        info, start, now = self.broker.symbol(s.symbol), mt5_time(when), mt5_time()
        orders = [(mt5_time(t), do) for t, do in self.db.execute(
            "SELECT time, do FROM orders WHERE chat=? AND about=?", (self.chat, msg))]
        state, result, end, days, rates = "open", None, None, 0, []
        while state == "open" and days <= KEEP_DAYS + 4 and start + days * 86400 < now:
            more = self.bars(info.name, start + days * 86400 if days else start, min(now, start + (days + 1) * 86400 - 1))
            rates.extend(more)
            days += 1
            if len(more):
                state, result, end = outcome(s, start, rates, info.point, orders, self.cfg.pending_hours,
                                             self.cfg.use_take_profits)
        if rates and rates[0]["time"] > start + 4 * 86400:         # XM has no prices that old
            state, result = "none", None
        old = now - start > (KEEP_DAYS + 5) * 86400
        if state == "open" and old:
            tries += 1
            state = "none" if tries >= 3 else "open"
        trend = self.direction(s, self.bars(info.name, start - 4 * 3600, start - 60)) if state == "done" else None
        near = s.entry[1 if s.side == "BUY" else 0] if s.entry else (s.tps[0] + s.sl) / 2
        # in dollars, with the bot's own trade size
        risk = self.broker.mt5.order_calc_profit(self.broker.mt5.ORDER_TYPE_BUY, info.name, self.cfg.lot * len(
            s.tps[:self.cfg.use_take_profits]), near, s.sl)
        risk = None if risk is None else round(abs(risk), 2)
        usd = round(result * risk, 2) if state == "done" and risk is not None else None
        self.db.execute("UPDATE notes SET state=?, tries=?, trend=?, size=?, result=?, ended=?, usd=?, risk=? WHERE chat=? AND msg=?",
                        (state, tries, trend, abs(near - s.sl) / near, result, end, usd, risk, self.chat, msg))
        self.db.commit()

    def picture(self):
        """For the app window: the newest signals and what they did, and all of them together."""
        since, = self.db.execute("SELECT value FROM facts WHERE name='since'").fetchone()
        rows = self.db.execute("SELECT msg, time, state, usd, ended, signal FROM notes WHERE chat=? AND time>=? ORDER BY msg",
                               (self.chat, since)).fetchall()[-100:]      # the list and the box above it show the same ones
        done = [r for r in rows if r[2] == "done" and r[3] is not None]
        total, line = 0.0, []
        for r in done:
            total += r[3]
            line.append([int(r[1]), round(total, 2), r[3]])

        def prices(text):
            s = json.loads(text)
            start = s["entry"][1 if s["side"] == "BUY" else 0] if s.get("entry") else None
            return dict(side=s["side"], symbol=s["symbol"], start=start, sl=s["sl"], goals=s["tps"][:2])
        return dict(line=line, won=sum(r[3] > 0 for r in done), lost=sum(r[3] < 0 for r in done),
                    items={str(m): dict(at=int(t), state=st, usd=usd, end=end and int(end - (mt5_time(t) - t)), sig=prices(sig))
                           for m, t, st, usd, end, sig in rows})

    def report(self, chat):
        """What copying this channel would have made or lost, as far back as the bot could look."""
        name, first, seen, pictures = self.db.execute("SELECT name, first, seen, pictures FROM channels WHERE chat=?", (chat,)).fetchone()
        rows = self.db.execute("SELECT time, state, usd, risk, ended FROM notes WHERE chat=? ORDER BY msg", (chat,)).fetchall()
        done = sorted((r for r in rows if r[1] == "done" and r[2] is not None and r[3] is not None), key=lambda r: r[4] or 0)

        def sums(part):
            total = top = fall = 0.0
            line = []
            for r in part:
                total += r[2]
                top, fall = max(top, total), min(fall, total - max(top, total))
                line.append([int(r[0]), round(total, 2)])
            step = max(1, len(line) // 250)
            line = [x for i, x in enumerate(line) if i % step == 0 or i == len(line) - 1]
            return dict(total=round(total, 2), traded=len(part), won=sum(r[2] > 0 for r in part),
                        lost=sum(r[2] < 0 for r in part), fall=round(fall, 2), line=line)

        risks = [r[3] for r in rows if r[3]]
        unread = self.db.execute("SELECT text, why FROM unread WHERE chat=? ORDER BY msg DESC LIMIT 200", (chat,)).fetchall()
        trouble = None
        if self.db.execute("SELECT 1 FROM read WHERE chat=?", (chat,)).fetchone():          # looked at everything once
            tried = len(unread) + len(rows)
            if len(unread) >= 3 and len(unread) >= 0.2 * tried:
                why = [w for _, w in unread]
                trouble = dict(read=len(rows), of=tried, why=max(set(why), key=why.count), samples=[t for t, _ in unread[:5]])
            elif not rows and seen >= 30:
                trouble = dict(read=0, of=0, why="the signals may be pictures" if pictures > seen / 4 else "no signals found", samples=[])
        now = chat == self.chat
        return dict(id=str(chat), name=name, now=now, first=first and int(first), last=int(rows[-1][0]) if rows else None,
                    signals=len(rows), unopened=sum(r[1] == "none" for r in rows), limit=RULE, all=sums(done),
                    rule=sums([r for r in done if r[3] <= RULE]), high=max(risks, default=None), low=min(risks, default=None),
                    progress=self.progress if now else None, looking=now and not self.last(), trouble=trouble)

    def channels(self):
        ids = [c for c, in self.db.execute("SELECT chat FROM channels ORDER BY chat=? DESC, "
                                           "(SELECT max(time) FROM notes n WHERE n.chat=channels.chat) DESC", (self.chat,))]
        return [self.report(c) for c in ids]

    def study(self):
        """Decides again, from everything known today, which kinds lose. A kind that gets better is traded again."""
        rows = self.db.execute("SELECT time, signal, trend, size, result, ended FROM notes "
                               "WHERE chat=? AND state='done' ORDER BY msg", (self.chat,)).fetchall()
        self.middle = statistics.median(r[3] for r in rows) if rows else 0.0
        ended = sorted((r[5], r[4]) for r in rows if r[5])
        kinds = []
        for when, signal, trend, size, result, _ in rows:
            kinds.append((self.kind(json.loads(signal)["side"], when, trend, size, self.before(ended, mt5_time(when))), result))
        self.bad = losing_kinds(kinds)
        return len(rows)

    @staticmethod
    def before(ended, start):
        """How the last trade that had already ended went. ended: sorted (time, result)."""
        n = bisect.bisect_left(ended, (start,))
        return ("loss" if ended[n - 1][1] < 0 else "win") if n else None

    def kind(self, side, when, trend, size, before):
        return dict(side=side, part=part_of_day(when), trend=trend, before=before,
                    stop="small" if size < self.middle else "big")

    def expects_loss(self, s):
        """True if new signal s is of a kind that clearly loses."""
        if not self.bad:
            return False
        names, start = {n for n, _ in self.bad}, mt5_time()
        trend = before = None
        if "trend" in names:
            trend = self.direction(s, self.bars(self.broker.symbol(s.symbol).name, start - 4 * 3600, start))
        if "before" in names:
            before = self.before(self.db.execute("SELECT ended, result FROM notes WHERE chat=? AND state='done' AND ended IS NOT "
                                                 "NULL ORDER BY ended, result", (self.chat,)).fetchall(), start)
        near = s.entry[1 if s.side == "BUY" else 0] if s.entry else (s.tps[0] + s.sl) / 2
        k = self.kind(s.side, time.time(), trend, abs(near - s.sl) / near, before)
        return any(k[n] == v for n, v in self.bad)


def read_signal(text):
    from signal_parser import Signal
    d = json.loads(text)
    return Signal(d["symbol"], d["side"], d["kind"], tuple(d["entry"]), d["sl"], d["tps"])
