"""Usage: python bot.py run | report"""
import asyncio
import ctypes
import json
import os
import sys
import time
from datetime import datetime
from types import SimpleNamespace

import MetaTrader5 as mt5
from telethon import TelegramClient, events
from telethon.errors import AuthKeyError, ChannelInvalidError, ChannelPrivateError, UnauthorizedError

from broker import Broker, Refused, day_of, mt5_time
from core import HERE, Handler, load_config
from learn import Book
from signal_parser import Unclear, parse, parse_command
from setup_flow import LOGIN, forget_channel, read_login

AGAIN = HERE / "again.flag"                   # "Check again" was pressed in the window
LOGGED_OUT = (UnauthorizedError, AuthKeyError)      # for example when this login was removed on the phone
NO_NET = (OSError, EOFError, BufferError, asyncio.TimeoutError)



def save_file(name, data):
    """All or nothing, so the window never reads half a file."""
    part = HERE / (name + ".part")
    part.write_text(json.dumps(data), encoding="utf-8")
    for _ in range(5):
        try:
            return os.replace(part, HERE / name)
        except PermissionError:             # the window is reading it right now
            time.sleep(0.02)


def client():
    d = read_login()
    if "chat" not in d:
        raise Refused("the setup is not finished")
    return TelegramClient(str(HERE / "telegram"), int(d["api_id"]), d["api_hash"],
                          connection_retries=None), int(d["chat"])      # None = keep trying


async def run():
    cfg = load_config()
    broker = Broker(mt5, cfg)

    def open_mt5():
        if not cfg.place_trades:        # watching: only to show the money, so problems do not matter
            try:
                broker.connect()
                return True
            except Exception:
                return False
        broker.connect()
        a = mt5.account_info()
        kind = "DEMO" if a.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO else "*** REAL MONEY ***"
        print(f"MT5 account {a.login}: {kind}, balance ${a.balance:.2f}")
        return True
    if not cfg.place_trades:
        print("WATCH ONLY: signals are read, no trades are placed.")
    ready = asyncio.create_task(asyncio.to_thread(open_mt5))        # at the same time as Telegram
    h = Handler(broker, cfg)
    h.book = Book(broker, cfg)
    c, chat = client()
    fresh = asyncio.Event()                     # something new for the pictures in the window
    fresh.set()
    again, looked, tried = asyncio.Event(), {"at": 0}, {"mt5": 0, "net": 0}
    net = {"ok": None}                          # None = still starting, False = no internet
    clock = {"at": time.time(), "tick": time.monotonic()}       # Telegram's time, and when we asked

    def age_of(m):
        return clock["at"] + time.monotonic() - clock["tick"] - m.date.timestamp()

    group = {"on": False, "admins": {}, "linked": None}

    async def group_rules():
        """A channel: only its owners can post. A group: everybody can, so only its admins are followed."""
        try:
            e = await c.get_entity(chat)
            group["on"] = not getattr(e, "broadcast", False)
            if not group["on"]:
                return
            if getattr(e, "megagroup", False):
                from telethon.tl.functions.channels import GetFullChannelRequest
                from telethon.tl.types import ChannelParticipantsAdmins
                linked = (await c(GetFullChannelRequest(e))).full_chat.linked_chat_id
                group["linked"] = int(f"-100{linked}") if linked else None
                async for a in c.iter_participants(e, filter=ChannelParticipantsAdmins()):
                    group["admins"][a.id] = (True, time.monotonic())
        except NO_NET:
            raise
        except Exception as x:              # asked again for each person who posts
            group["on"] = True              # not sure: then everybody is checked
            print("The group's admins could not be listed:", repr(x), flush=True)

    async def may_post(m):
        who = getattr(m, "sender_id", None)
        if not group["on"] or (who is not None and who in (chat, group["linked"])):    # the channel or an unnamed admin
            return True
        if who is None:
            return False
        known = group["admins"].get(who)
        if known and time.monotonic() - known[1] < 900:
            return known[0]
        try:
            yes = bool((await asyncio.wait_for(c.get_permissions(chat, who), 8)).is_admin)
        except Exception as x:
            print("Could not check who posted:", repr(x), flush=True)
            return bool(known and known[0])
        group["admins"][who] = (yes, time.monotonic())
        return yes

    def matters(text, reply_to):
        try:
            return parse(text) is not None or bool(reply_to and parse_command(text))
        except Unclear:
            return False

    async def on_message(e, edited=False, quiet=False):
        if not edited and not h.new(e.message.id):
            return None
        text = e.message.message or ""
        if group["on"] and not await may_post(e.message):
            if matters(text, e.message.reply_to_msg_id):
                h.write(e.message.id, text, "NOT TRADED: not posted by an admin of the group")
            return None
        age, began = age_of(e.message), time.perf_counter()
        try:
            note = h.handle(e.message.id, e.message.message or "", age, e.message.reply_to_msg_id, edited)
        except Exception as x:      # never let one message stop the bot
            note = f"ERROR, check MT5 yourself: {x!r}"
        if note:
            fresh.set()
            took = f"({max(0, age):.0f} s after the message, handled in {time.perf_counter() - began:.2f} s)"
            print(datetime.now().strftime("%d %b %H:%M:%S"), note, took, flush=True)
            if not (quiet and "too old" in note):
                await tell(note)
        return note

    async def tell(note):
        try:
            await asyncio.wait_for(c.send_message("me", "Signal Reader Bot by Dragora: " + note), 20)
        except Exception as x:
            print("Could not send you a Telegram note:", x)

    async def on_edit(e):
        await on_message(e, True)

    async def catch_up(limit):
        """Reads the newest messages again, so nothing is lost while the internet was away.
        Old signals are only reported, never traded late."""
        first = h.first_time()
        recent = [x async for x in c.iter_messages(chat, limit=limit)]
        late = 0
        for x in reversed(recent):
            age = age_of(x)
            if age > (cfg.max_age_seconds if first else 86400):
                h.new(x.id)                     # before the bot was here, or more than a day ago
                continue
            note = await on_message(SimpleNamespace(message=x), quiet=True)
            late += bool(note and "too old" in note)
        if late:
            await tell(f"{late} signal{'s' * (late > 1)} came while the bot was off or without internet. "
                       "Not traded, because it is too late.")
    history = {"next": 0, "today": None}

    def save_history(login, mode, today):       # the profit chart; kept so it also shows while paused
        if time.time() < history["next"] and today == history["today"]:
            return
        history.update(next=time.time() + 600, today=today)
        data = dict(login=login, mode=mode, today=day_of(mt5_time()),
                    days=broker.by_day())
        save_file("history.json", data)

    def save_trades():      # what each signal really made or lost, from MT5
        try:
            old = json.loads((HERE / "trades.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        new = json.loads(json.dumps(old))
        for msg, parts in broker.results(h.sent()).items():
            for n, x in parts.items():
                if x["state"] == "done" or new.get(msg, {}).get(n, {}).get("state") != "done":      # a finished trade stays known
                    new.setdefault(msg, {})[n] = x
        if new != old:
            save_file("trades.json", dict(sorted(new.items(), key=lambda kv: int(kv[0]))[-400:]))

    def status():       # for the app window
        s = dict(time=time.time(), looked=looked["at"], mode="WATCH", max_signal=cfg.max_loss_per_signal, max_day=cfg.max_loss_per_day)
        if cfg.place_trades:
            try:
                broker.check_account()
                s.update(broker.overview())
                save_history(s["login"], s["mode"], s["today"])
            except Refused as e:
                s.update(mode="PROBLEM", error=str(e))
        else:
            try:
                now = broker.overview()
                s.update({**now, "mode": "WATCH"})
                save_history(now["login"], now["mode"], now["today"])     # open trades can still finish while paused
            except Exception:                   # MT5 was closed; the bot is only watching
                pass
        if net["ok"] is None:
            s["joining"] = True                 # the money is shown already, Telegram is next
        if net["ok"] is False:
            s.update(mode="PROBLEM", error="no internet")
        try:
            tick = mt5.symbol_info_tick(broker.symbol(h.book.newest_symbol()).name) if ready.done() else None
            s["price"] = tick.bid if tick and tick.bid else None
        except Exception:
            pass
        save_file("status.json", s)
        if ready.done():
            try:
                save_trades()
            except Exception as e:
                print("Results not refreshed:", repr(e), flush=True)
            try:
                save_market()
            except Exception as e:          # only a picture
                print("Chart not refreshed:", repr(e), flush=True)

    async def wait_for_update():
        began, due, last = time.time(), 0, None
        while not (HERE / "stop.flag").exists():
            if net["ok"] is None and time.time() - began > 20:
                net["ok"] = False               # still no answer from Telegram
            if AGAIN.exists():
                AGAIN.unlink(missing_ok=True)
                tasks.append(asyncio.create_task(look_again()))
            state = ready.done() and not ready.cancelled() and not ready.exception(), net["ok"]
            if state[0] and (time.time() >= due or state != last):
                due, last = time.time() + 3, state
                try:
                    status()
                except Exception as e:       # the window must never stop the bot
                    print("Window not refreshed:", e)
            await asyncio.sleep(0.2 if net["ok"] is None else 1)
        await c.disconnect()

    async def pause(seconds):
        """Waits, or goes on at once when "Check again" is pressed."""
        try:
            await asyncio.wait_for(again.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    async def look_again():
        """The "Check again" button: tries MT5 and the internet now, then tells the window it is done."""
        until, before = time.time() + 15, dict(tried)
        again.set()
        again.clear()
        while time.time() < until and (tried["mt5"] == before["mt5"] or net["ok"] is not True and tried["net"] == before["net"]):
            await asyncio.sleep(0.2)
        looked["at"] = time.time()
        if ready.done() and not ready.exception():
            status()

    async def keep_mt5():
        """MT5 closed and opened again, or updated itself: connect again within seconds."""
        while True:
            tried["mt5"] += 1
            await pause(5)
            try:
                if ready.done() and mt5.terminal_info() is None and await asyncio.to_thread(broker.reconnect):
                    print("Connected to MT5 again", flush=True)
            except Exception as e:
                print("Could not connect to MT5 again:", repr(e), flush=True)

    async def keep_reading():       # also notices within a minute that the internet is gone
        checked = time.monotonic()
        while True:
            await pause(10)             # Telegram can be slow to announce a message, so look ourselves too
            try:
                if time.monotonic() - checked > 600:
                    checked = time.monotonic()
                    await asyncio.wait_for(set_clock(), 25)
                    await asyncio.wait_for(group_rules(), 25)
                await asyncio.wait_for(catch_up(10 if net["ok"] else 100), 25)
                net["ok"] = True
                tried["net"] += 1
            except LOGGED_OUT:
                net["logged_out"] = True
                return await c.disconnect()
            except NO_NET as e:
                if net["ok"]:
                    print("No internet:", repr(e), flush=True)
                net["ok"] = False
                tried["net"] += 1
            except Exception as e:
                tried["net"] += 1
                print("Could not read the channel again:", repr(e), flush=True)

    named = []

    async def keep_learning():
        """Quietly, next to the trading: reads older messages and looks up what each signal did."""
        await asyncio.sleep(1)
        while True:
            try:
                if not named:
                    named.append(getattr(await c.get_entity(chat), "title", None))
                    h.book.use_channel(chat, named[0])
                last = h.book.last()
                newest = 0
                async for m in c.iter_messages(chat, limit=5000, min_id=max(0, last - 20), wait_time=2):
                    newest = max(newest, m.id)
                    if m.id > last:
                        h.book.passed(m.date.timestamp(), bool(getattr(m, "photo", None) and not m.message))
                    if m.message and await may_post(m):
                        h.book.see(m.id, m.message, m.date.timestamp(), m.reply_to_msg_id)
                if newest:
                    h.book.read_until(max(newest, last))
                if mt5.terminal_info() is not None:
                    todo = h.book.unfinished()
                    for i, note in enumerate(todo):
                        h.book.progress = (i, len(todo)) if len(todo) > 10 else None
                        if i % 15 == 0:
                            fresh.set()
                        h.book.finish(*note)
                        await asyncio.sleep(0.02)       # new signals always go first
                    h.book.progress = None
                    known = h.book.study()
                    print(f"Learning: {known} signals studied, skipping {h.book.bad or 'nothing'}", flush=True)
            except Exception as e:
                print("Learning paused:", repr(e), flush=True)
            fresh.set()
            await asyncio.sleep(300)

    market = {"next": 0}

    def save_market():
        """The price chart in the window: one day of gold (or what the last signal was about), and what signals did."""
        if fresh.is_set():
            fresh.clear()
            save_file("learned.json", h.book.picture())
            save_file("channels.json", h.book.channels())
        if time.time() < market["next"] or mt5.terminal_info() is None:
            return
        market["next"] = time.time() + 20
        name = broker.symbol(h.book.newest_symbol()).name
        r, shift = mt5.copy_rates_from_pos(name, mt5.TIMEFRAME_M5, 0, 288), mt5_time() - time.time()
        if r is not None and len(r):
            save_file("market.json", dict(symbol=h.book.newest_symbol(), bars=[
                [int(b["time"] - shift)] + [round(float(b[k]), 5) for k in ("open", "high", "low", "close")] for b in r]))

    async def set_clock():
        """A wrong clock on this computer must not make new signals look old."""
        try:
            from telethon.tl.functions.updates import GetStateRequest
            clock.update(at=(await c(GetStateRequest())).date.timestamp(), tick=time.monotonic())
        except OSError:
            raise
        except Exception as e:
            print("Clock not checked:", repr(e))

    async def open_channel():
        await c.connect()
        if not await c.is_user_authorized():
            LOGIN.unlink(missing_ok=True)       # the window will ask again
            raise Refused("Telegram login is needed again")
        try:
            await c.get_input_entity(chat)              # known since the setup: no need to read every chat again
        except ValueError:
            async for d in c.iter_dialogs():
                if d.id == chat:
                    break
            else:
                forget_channel()
                raise Refused("the signal channel was not found, pick it again")
        await group_rules()
        await set_clock()
        await asyncio.shield(ready)
        c.add_event_handler(on_message, events.NewMessage(chats=chat))
        c.add_event_handler(on_edit, events.MessageEdited(chats=chat))
        try:
            await catch_up(100)
        except (ChannelPrivateError, ChannelInvalidError):
            forget_channel()
            raise Refused("the signal channel was not found, pick it again")

    h.use_channel(chat)
    h.book.use_channel(chat)
    try:
        save_file("channels.json", h.book.channels())      # what is known already shows at once
    except Exception as e:
        print("Channels not shown yet:", repr(e), flush=True)
    tasks = [asyncio.create_task(wait_for_update()), asyncio.create_task(keep_mt5())]
    while not (HERE / "stop.flag").exists():
        if ready.done():
            ready.result()                  # an MT5 problem is shown at once
        try:
            opening, until = asyncio.create_task(open_channel()), time.time() + 90
            while not opening.done() and time.time() < until and not (HERE / "stop.flag").exists():
                await asyncio.wait([opening], timeout=0.5)
            if not opening.done():
                opening.cancel()
                raise asyncio.TimeoutError
            opening.result()
            break
        except Refused:
            raise
        except LOGGED_OUT:
            LOGIN.unlink(missing_ok=True)
            raise Refused("Telegram login is needed again")
        except Exception as e:          # no internet yet, or a Wi-Fi with a login page: wait here, do not give up
            net["ok"] = False
            c.remove_event_handler(on_message)
            c.remove_event_handler(on_edit)
            print("Cannot reach Telegram, trying again:", repr(e), flush=True)
            tried["net"] += 1
            await pause(5)
    else:
        return
    net["ok"] = True
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)   # keep Windows awake
    v = "version " + (HERE / "BUILD").read_text().strip()
    print(f"Running ({v}). Keep this window and MT5 open. Press Ctrl+C to stop.", flush=True)
    tasks.append(asyncio.create_task(keep_reading()))
    tasks.append(asyncio.create_task(keep_learning()))
    await c.run_until_disconnected()
    for t in tasks:
        t.cancel()
    if net.get("logged_out"):
        LOGIN.unlink(missing_ok=True)
        raise Refused("Telegram login is needed again")
    if not (HERE / "stop.flag").exists():
        raise ConnectionError("Telegram closed the connection")     # start.py starts the bot again


def report():
    b = Broker(mt5, load_config())
    b.connect()
    pos, orders = b.ours()
    closed = b.closed()
    print("\nClosed trades by the bot, last 30 days\n")
    for name, v in [("TP1 trades", [c[2] for c in closed if c[1] == "1"]),
                    ("TP2 trades", [c[2] for c in closed if c[1] == "2"]), ("ALL", [c[2] for c in closed])]:
        print(f"{name:11} {len(v):3} trades  {sum(x > 0 for x in v):3} won  "
              f"{sum(x <= 0 for x in v):3} lost  net ${sum(v):.2f}")
    print(f"\nStill open: {len(pos)}, waiting: {len(orders)}, "
          f"open profit ${sum(p.profit for p in pos):.2f}")


if __name__ == "__main__":
    try:
        what = sys.argv[1] if len(sys.argv) > 1 else "run"
        if what == "report":
            report()
        else:
            asyncio.run(run())
    except KeyboardInterrupt:
        print("Stopped. Open trades stay open in MT5 with their stop loss.")
    except (Refused, ValueError, KeyError, IndexError) as e:
        print("STOPPED:", e)
        save_file("status.json", dict(time=time.time(), looked=time.time(), mode="PROBLEM", error=str(e)))
        sys.exit(2)
