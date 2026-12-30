"""Usage: python bot.py run | report"""
import asyncio
import ctypes
import json
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import MetaTrader5 as mt5
from telethon import TelegramClient, events

from broker import Broker, Refused
from core import HERE, Handler, load_config
from setup_flow import LOGIN, desktop_icon, forget_channel, read_login



def client():
    d = read_login()
    if "chat" not in d:
        raise Refused("the setup is not finished")
    return TelegramClient(str(HERE / "telegram"), int(d["api_id"]), d["api_hash"]), int(d["chat"])


async def run():
    desktop_icon()
    cfg = load_config()
    broker = Broker(mt5, cfg)
    if cfg.place_trades:
        broker.connect()
        a = mt5.account_info()
        kind = "DEMO" if a.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO else "*** REAL MONEY ***"
        print(f"MT5 account {a.login}: {kind}, balance ${a.balance:.2f}")
    else:
        print("WATCH ONLY: signals are read, no trades are placed.")
    h = Handler(broker, cfg)
    c, chat = client()
    await c.connect()
    if not await c.is_user_authorized():
        LOGIN.unlink(missing_ok=True)       # the window will ask again
        raise Refused("Telegram login is needed again")
    if chat not in [d.id async for d in c.iter_dialogs()]:
        forget_channel()
        raise Refused("the signal channel was not found, pick it again")
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)   # keep Windows awake

    async def on_message(e, edited=False):
        age = (datetime.now(timezone.utc) - e.message.date).total_seconds()
        try:
            note = h.handle(e.message.id, e.message.message or "", age, e.message.reply_to_msg_id, edited)
        except Exception as x:      # never let one message stop the bot
            note = f"ERROR, check MT5 yourself: {x!r}"
        if note:
            print(datetime.now().strftime("%d %b %H:%M:%S"), note, flush=True)
            try:
                await c.send_message("me", "Dragora Signal Reader Bot: " + note)
            except Exception as x:
                print("Could not send you a Telegram note:", x)

    async def on_edit(e):
        await on_message(e, True)

    c.add_event_handler(on_message, events.NewMessage(chats=chat))
    c.add_event_handler(on_edit, events.MessageEdited(chats=chat))
    # Signals posted in the last seconds, while the bot was restarting
    recent = [x async for x in c.iter_messages(chat, limit=10)]
    for x in reversed(recent):
        if (datetime.now(timezone.utc) - x.date).total_seconds() <= cfg.max_age_seconds:
            await on_message(SimpleNamespace(message=x))
    v = "version " + (HERE / "BUILD").read_text().strip()
    print(f"Running ({v}). Keep this window and MT5 open. Press Ctrl+C to stop.", flush=True)

    history = {"next": 0, "today": None}

    def save_history(login, mode, today):       # the profit chart; kept so it also shows while paused
        if time.time() < history["next"] and today == history["today"]:
            return
        history.update(next=time.time() + 60, today=today)
        data = dict(login=login, mode=mode, today=time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7200)),
                    days=broker.by_day())
        (HERE / "history.json").write_text(json.dumps(data), encoding="utf-8")

    def status():       # for the app window
        s = dict(time=time.time(), mode="WATCH", max_signal=cfg.max_loss_per_signal, max_day=cfg.max_loss_per_day)
        if cfg.place_trades:
            try:
                broker.check_account()
                s.update(broker.overview())
                save_history(s["login"], s["mode"], s["today"])
            except Refused as e:
                s.update(mode="PROBLEM", error=str(e))
        (HERE / "status.json").write_text(json.dumps(s), encoding="utf-8")

    async def wait_for_update():
        n = 0
        while not (HERE / "stop.flag").exists():
            if n % 3 == 0:
                try:
                    status()
                except Exception as e:       # the window must never stop the bot
                    print("Window not refreshed:", e)
            n += 1
            await asyncio.sleep(1)
        await c.disconnect()

    task = asyncio.create_task(wait_for_update())
    await c.run_until_disconnected()
    task.cancel()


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
        (HERE / "status.json").write_text(json.dumps(dict(time=time.time(), mode="PROBLEM", error=str(e))),
                                          encoding="utf-8")
        sys.exit(2)
