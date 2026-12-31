"""All MetaTrader 5 work. Every order passes the safety checks here."""
import subprocess
import time
from datetime import datetime, timedelta, timezone

MAGIC = 20261230


def mt5_time(t=None):
    """XM's own clock: UTC + 2 hours, + 3 from the last Sunday of March to the last Sunday of October."""
    d = datetime.fromtimestamp(time.time() if t is None else t, timezone.utc)

    def last_sunday(month):
        x = datetime(d.year, month, 31, 1, tzinfo=timezone.utc)
        return x - timedelta(days=(x.weekday() + 1) % 7)
    return d.timestamp() + (10800 if last_sunday(3) <= d < last_sunday(10) else 7200)


SRI_LANKA = timezone(timedelta(hours=5, minutes=30))


def real_time(t):
    """XM's clock back to real time."""
    return t - (mt5_time(t - 7200) - (t - 7200))


def day_of(t):
    """The day in Sri Lanka of a time on XM's clock. Days in the app start at midnight in Sri Lanka."""
    return datetime.fromtimestamp(real_time(t), SRI_LANKA).strftime("%Y-%m-%d")


class Refused(Exception):
    pass


class Unsure(Refused):
    """MT5 gave no clear answer: the order may or may not be there."""


def mt5_is_open():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/NH"], capture_output=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return b"terminal64" in out.lower()
    except (OSError, subprocess.SubprocessError):
        return False


class Moved(Refused):
    """The price changed before the order arrived."""


class Broker:
    NOTHING = "nothing open for that signal"

    def __init__(self, mt5, cfg):
        self.mt5, self.cfg = mt5, cfg

    def connect(self):
        if self.mt5.terminal_info() is None and not self.mt5.initialize():
            raise Refused(f"cannot connect to MT5 {self.mt5.last_error()}. Is it open and logged in?")
        self.check_account()
        try:
            self.symbol("GOLD")                 # price already there when the first signal comes
        except Refused:
            pass

    def reconnect(self):
        """MT5 was closed and opened again: the old line to it is dead, so make a new one. Never opens MT5 itself."""
        if self.mt5.terminal_info() is not None or not mt5_is_open():
            return False
        self.mt5.shutdown()
        return bool(self.mt5.initialize(timeout=20000))

    def check_account(self):
        """Run before every order: the account in MT5 may have been switched."""
        m = self.mt5
        a, t = m.account_info(), m.terminal_info()
        if t is None:
            raise Refused("MT5 is not open")
        if a is None or not t.connected:
            raise Refused("MT5 is not connected")
        if a.trade_mode != m.ACCOUNT_TRADE_MODE_DEMO and a.login != self.cfg.real_account:
            raise Refused("this is a REAL account and the bot is locked to demo")
        if a.margin_mode != m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING:
            raise Refused("this account type (netting) is not supported")
        if a.currency != "USD":
            raise Refused("the account must be in USD")
        if not t.trade_allowed or not a.trade_allowed or not a.trade_expert:
            raise Refused("trading is off. Press the 'Algo Trading' button in MT5 so it is green")
        return a

    def symbol(self, name):
        m = self.mt5
        bases = {"GOLD": ["GOLD", "XAUUSD"], "SILVER": ["SILVER", "XAGUSD"]}.get(name, [name])
        ok = []
        for s in [b + x for b in bases for x in ("", "#", "micro", "m#")]:
            i = m.symbol_info(s)
            if i and i.trade_mode == m.SYMBOL_TRADE_MODE_FULL:
                ok.append(i)
        if not ok:
            raise Refused(f"{name} was not found on this account")
        if not m.symbol_select(ok[0].name, True):
            raise Refused(f"cannot open {ok[0].name}")
        return ok[0]

    def ours(self):
        m = self.mt5
        pos, orders = m.positions_get(), m.orders_get()
        if pos is None or orders is None:
            raise Refused("cannot read open trades from MT5")
        return [p for p in pos if p.magic == MAGIC], [o for o in orders if o.magic == MAGIC]

    def deals(self, days=30):
        now = datetime.now(timezone.utc)
        d = self.mt5.history_deals_get(now - timedelta(days=days), now + timedelta(days=1))
        if d is None:
            raise Refused("cannot read trade history from MT5")
        ids = {x.position_id for x in d if x.magic == MAGIC}
        return [x for x in d if x.position_id in ids]

    @staticmethod
    def net(d):
        return d.profit + d.commission + d.swap + getattr(d, "fee", 0)

    def today_net(self, server_time):
        today = day_of(server_time)
        return sum(self.net(d) for d in self.deals(3) if day_of(d.time) == today)

    def today_loss(self, server_time):
        return max(0.0, -self.today_net(server_time))

    def closed(self, days=30):
        """Finished trades, oldest first: (time, "1" or "2" for the take profit, result in dollars)."""
        still_open, out = {p.ticket for p in self.ours()[0]}, {}
        for d in self.deals(days):
            if d.position_id in still_open:
                continue
            t = out.setdefault(d.position_id, [0, "", 0.0])
            t[0], t[2] = max(t[0], d.time), t[2] + self.net(d)
            if d.entry == self.mt5.DEAL_ENTRY_IN:
                t[1] = d.comment.rsplit("t", 1)[-1]
        return sorted(map(tuple, out.values()))

    def results(self, sent=()):
        """What became of every part of every signal: {message: {"1": {...}, "2": {...}}}, dollars from MT5 itself.
        sent: (message, take profit number) of every order the bot placed."""
        m, out = self.mt5, {}

        def put(comment, x):
            msg, _, n = comment.partition("t")
            if msg[:1] == "s" and msg[1:].isdigit() and n in ("1", "2", "3"):
                out.setdefault(msg[1:], {})[n] = x
        pos, orders = self.ours()
        still_open, deals = {p.ticket for p in pos}, {}
        for d in self.deals():
            deals.setdefault(d.position_id, []).append(d)
        for ticket, ds in deals.items():
            first = next((d for d in ds if d.entry == m.DEAL_ENTRY_IN), None)
            if first and ticket not in still_open:
                last = max(ds, key=lambda d: d.time)
                how = {4: "stop", 5: "goal"}.get(getattr(last, "reason", None), "closed")
                put(first.comment, dict(state="done", how=how, usd=round(sum(map(self.net, ds)), 2), side="SELL" if first.type % 2 else "BUY",
                                        symbol=first.symbol, start=int(real_time(first.time)), end=int(real_time(last.time)),
                                        opened=first.price, closed=last.price))
        for p in pos:
            put(p.comment, dict(state="open", usd=round(p.profit, 2)))
        for o in orders:
            put(o.comment, dict(state="waiting"))
        for msg, n in sent:
            out.setdefault(str(msg), {}).setdefault(str(n), dict(state="none"))
        return out

    def by_day(self, days=400):
        """Each day: [["2026-12-31", total dollars, trades won, trades lost, dollars made, dollars lost], ...]."""
        out, trades = {}, {}

        def day(t):
            return out.setdefault(day_of(t), [0.0, 0, 0, 0.0, 0.0])
        for d in self.deals(days):
            day(d.time)[0] += self.net(d)
            t = trades.setdefault(d.position_id, [0, 0.0])
            t[0], t[1] = max(t[0], d.time), t[1] + self.net(d)
        still_open = {p.ticket for p in self.ours()[0]}
        for ticket, (when, net) in trades.items():
            if ticket not in still_open:
                won = net > 0
                day(when)[1 if won else 2] += 1
                day(when)[3 if won else 4] += abs(net)
        return [[k, round(v[0], 2), v[1], v[2], round(v[3], 2), round(v[4], 2)] for k, v in sorted(out.items())]

    def split_today(self):
        """[trades won, trades lost, dollars made, dollars lost] for trades that finished today."""
        today = day_of(mt5_time())
        return next((d[2:] for d in self.by_day(30) if d[0] == today), [0, 0, 0.0, 0.0])

    def open_risk(self, pos, orders):
        total = 0.0
        for x in pos + orders:
            if not x.sl:
                raise Refused("an open trade has no stop loss")
            vol = x.volume if hasattr(x, "volume") else x.volume_current
            r = self.mt5.order_calc_profit(x.type % 2, x.symbol, vol, x.price_open, x.sl)
            if r is None:
                raise Refused("cannot work out the risk of open trades")
            total += max(0.0, -r)
        return total

    def overview(self):
        """Everything the app window shows."""
        m = self.mt5
        a = m.account_info()
        pos, orders = self.ours()
        trades = {}
        for x, waiting in [(p, False) for p in pos] + [(o, True) for o in orders]:
            key, tp = x.comment.rsplit("t", 1) if "t" in x.comment else (str(x.ticket), "1")
            t = trades.setdefault(key + str(waiting), dict(
                symbol=x.symbol, side="SELL" if x.type % 2 else "BUY", waiting=waiting, entry=x.price_open,
                sl=x.sl, now=x.price_current, profit=0.0, goals=[]))
            t["goals"].append([tp, x.tp])
            t["profit"] += 0 if waiting else x.profit
        try:
            risk = self.open_risk(pos, orders)
        except Refused:
            risk = None
        one, day = self.limits()
        return dict(max_signal=one, max_day=day, mode="DEMO" if a.trade_mode == m.ACCOUNT_TRADE_MODE_DEMO else "REAL", login=a.login,
                    balance=a.balance, today=self.today_net(int(mt5_time())), risk=risk, split=self.split_today(),
                    trades=list(trades.values()), closed=[round(c[2], 2) for c in self.closed()][-12:])

    def plan(self, s):
        """Decide what to send. Returns (symbol info, order type, price, tps, risk)."""
        m, c = self.mt5, self.cfg
        info = self.symbol(s.symbol)
        tick = m.symbol_info_tick(info.name)
        for _ in range(20):                     # a symbol opened just now needs a moment
            if tick and tick.ask and tick.bid:
                break
            time.sleep(0.1)
            tick = m.symbol_info_tick(info.name)
        if not tick or not tick.ask or not tick.bid:
            raise Refused("no live price")
        buy, sign = s.side == "BUY", 1 if s.side == "BUY" else -1
        now = tick.ask if buy else tick.bid
        if abs(s.sl - now) / now > 0.10 or (s.entry and abs(s.entry[0] - now) / now > 0.05):
            raise Refused(f"prices are too far from the market ({now})")
        if (now - s.sl) * sign <= 0:
            raise Refused("price has already passed the stop loss")
        near = s.entry[1 if buy else 0] if s.entry else now     # first price reached
        slack = abs(near - s.sl) * 0.10
        kind = s.kind
        if kind == "AUTO":      # in the zone (or slightly past it): now. Else wait for it.
            kind = "MARKET" if (now - near) * sign <= slack else "LIMIT"
        if kind == "LIMIT" and (now - near) * sign <= 0:
            kind = "MARKET"     # already at the limit price or better
        if kind == "STOP" and (near - now) * sign <= 0:
            if (now - near) * sign > slack:
                raise Refused("price has already run past the entry")
            kind = "MARKET"
        if (s.tps[0] - now) * sign <= 0:
            raise Refused("price has already reached take profit 1")
        price = now if kind == "MARKET" else near
        otype = getattr(m, "ORDER_TYPE_" + s.side + ("" if kind == "MARKET" else "_" + kind))

        tps, lot = s.tps[:c.use_take_profits], c.lot
        steps = lot / info.volume_step
        if lot < info.volume_min or abs(steps - round(steps)) > 1e-6:
            raise Refused(f"lot {lot} is not allowed for {info.name} (smallest is {info.volume_min})")
        one = m.order_calc_profit(m.ORDER_TYPE_BUY if buy else m.ORDER_TYPE_SELL,
                                  info.name, lot, price, s.sl)
        if one is None or one >= 0:
            raise Refused("cannot work out the risk")
        return info, otype, price, tps, -one * len(tps), tick

    def practice(self):
        a = self.mt5.account_info()
        return a is not None and a.trade_mode == self.mt5.ACCOUNT_TRADE_MODE_DEMO

    def limits(self):
        """Most dollars to lose on (one signal, one day). Practice money has its own, wider limits."""
        c = self.cfg
        if self.practice():
            return (getattr(c, "practice_loss_per_signal", c.max_loss_per_signal),
                    getattr(c, "practice_loss_per_day", c.max_loss_per_day))
        return c.max_loss_per_signal, c.max_loss_per_day

    def check_limits(self, risk, tick, msg_id=None):
        c, (one, day) = self.cfg, self.limits()
        if risk > one:
            raise Refused(f"too risky: could lose ${risk:.2f}, your limit is ${one:.2f}")
        pos, orders = self.ours()
        if len({x.comment.split("t")[0] for x in pos + orders} - {f"s{msg_id}"}) >= c.max_open_signals:
            raise Refused(f"already {c.max_open_signals} signals open")
        lost = self.today_loss(tick.time)
        open_risk = self.open_risk(pos, orders)
        if lost + open_risk + risk > day:
            raise Refused(f"daily limit: lost ${lost:.2f} today, ${open_risk:.2f} at risk in open "
                          f"trades, this one adds ${risk:.2f}. Your limit is ${day:.2f}")

    def send(self, req):
        m = self.mt5
        r = None
        for fill in (m.ORDER_FILLING_IOC, m.ORDER_FILLING_FOK, m.ORDER_FILLING_RETURN):
            r = m.order_send({**req, "type_filling": fill})
            if r is None or r.retcode != m.TRADE_RETCODE_INVALID_FILL:
                break
        if r is None or r.retcode in (10012, 10031):       # time out, or connection lost
            raise Unsure("MT5 did not answer. Look in MT5 if the trade is there")
        good = (m.TRADE_RETCODE_DONE, m.TRADE_RETCODE_PLACED, m.TRADE_RETCODE_DONE_PARTIAL)
        if r.retcode in (10004, 10020, 10021):
            raise Moved("the price moved too fast")
        if r.retcode not in good:
            raise Refused(f"MT5 said no: {r.comment} ({r.retcode})")
        return r

    def already_there(self, msg_id, server_time):
        """Another computer with the same MT5 account may have traded this message a moment ago."""
        start = f"s{msg_id}t"
        pos, orders = self.ours()
        return (any(p.comment.startswith(start) and p.time > server_time - 900 for p in pos)
                or any(o.comment.startswith(start) and o.time_setup > server_time - 900 for o in orders)
                or any(d.comment.startswith(start) and d.time > server_time - 900 for d in self.deals(1)))

    def find(self, comment):
        """After an unclear answer: the ticket if the order did arrive."""
        time.sleep(2)
        pos, orders = self.ours()
        return next((x.ticket for x in pos + orders if x.comment == comment), None)

    def trade(self, s, msg_id, on_ticket):
        """on_ticket(ticket, tp number) is called as each order is accepted."""
        m = self.mt5
        self.check_account()
        info, otype, price, tps, risk, tick = self.plan(s)
        if self.already_there(msg_id, tick.time):
            raise Refused("already traded on this account, maybe by the bot on another computer")
        self.check_limits(risk, tick)
        market = otype in (m.ORDER_TYPE_BUY, m.ORDER_TYPE_SELL)
        done, errors, unsure = 0, [], False
        for n, tp in enumerate(tps, 1):
            req = dict(symbol=info.name, volume=self.cfg.lot, type=otype,
                       price=round(price, info.digits), sl=round(s.sl, info.digits),
                       tp=round(tp, info.digits), magic=MAGIC, comment=f"s{msg_id}t{n}")
            if market:
                req.update(action=m.TRADE_ACTION_DEAL, deviation=30, type_time=m.ORDER_TIME_GTC)
            else:
                req.update(action=m.TRADE_ACTION_PENDING, type_time=m.ORDER_TIME_SPECIFIED,
                           expiration=int(tick.time + self.cfg.pending_hours * 3600))
            try:
                try:
                    r = self.send(req)
                except Moved:
                    fresh = self.plan(s)
                    if not market or fresh[1] != otype:
                        raise
                    self.check_limits(fresh[4] / len(tps) * (len(tps) - n + 1), fresh[5], msg_id)
                    r = self.send({**req, "price": round(fresh[2], info.digits)})
                on_ticket(r.order, n)
                done += 1
            except Unsure as e:
                try:
                    ticket = self.find(req["comment"])
                except Refused:
                    ticket = None
                if ticket:
                    on_ticket(ticket, n)
                    done += 1
                else:
                    unsure = True
                    errors.append(f"TP{n}: {e}")
            except Refused as e:
                errors.append(f"TP{n}: {e}")
        if not done:
            raise (Unsure if unsure else Refused)("; ".join(errors))
        text = (f"{'OPENED' if market else 'WAITING at ' + format(price, '.' + str(info.digits) + 'f')}: "
                f"{s.side} {info.name}, {done} x {self.cfg.lot} lot, SL {s.sl}, "
                f"TP {' and '.join(map(str, tps))}, about ${risk:.2f} at risk")
        return text + (" | PROBLEM: " + "; ".join(errors) if errors else "")

    def manage(self, tickets, cmd):
        m = self.mt5
        self.check_account()
        pos, orders = self.ours()
        out = []
        for o in orders:
            if o.ticket in tickets and cmd in ("CLOSE", "CANCEL"):
                self.send(dict(action=m.TRADE_ACTION_REMOVE, order=o.ticket))
                out.append(f"cancelled {o.ticket}")
        for p in pos:
            if p.ticket not in tickets:
                continue
            buy = p.type == m.POSITION_TYPE_BUY
            tick = m.symbol_info_tick(p.symbol)
            now = tick.bid if buy else tick.ask
            if cmd == "CLOSE":
                self.send(dict(action=m.TRADE_ACTION_DEAL, position=p.ticket, symbol=p.symbol,
                               volume=p.volume, type=m.ORDER_TYPE_SELL if buy else m.ORDER_TYPE_BUY,
                               price=now, deviation=50, magic=MAGIC))
                out.append(f"closed {p.ticket}")
            elif cmd == "BREAKEVEN":
                if (now - p.price_open) * (1 if buy else -1) <= 0:
                    out.append(f"{p.ticket} is not in profit, stop loss not moved")
                    continue
                self.send(dict(action=m.TRADE_ACTION_SLTP, position=p.ticket, symbol=p.symbol,
                               sl=p.price_open, tp=p.tp))
                out.append(f"stop loss moved to entry on {p.ticket}")
        return "; ".join(out) or self.NOTHING
