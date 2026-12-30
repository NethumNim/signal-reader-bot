"""The step by step setup shown in the window: checks MT5 and connects Telegram.
What you type goes only to Telegram. Nothing is printed or logged."""
import asyncio
import configparser
import re
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGIN = HERE / "telegram.ini"


class Problem(Exception):
    """A message for the person, in simple English."""


def read_login():
    p = configparser.ConfigParser(interpolation=None)
    p.read(LOGIN, encoding="utf-8")
    return dict(p["telegram"]) if "telegram" in p else {}


def save_login(d):
    p = configparser.ConfigParser(interpolation=None)
    p["telegram"] = {k: str(v) for k, v in d.items()}
    with LOGIN.open("w", encoding="utf-8") as f:
        p.write(f)


def ready():
    return "chat" in read_login()


def forget_channel():
    d = read_login()
    d.pop("chat", None)
    if d:
        save_login(d)


def phone_number(text):
    n = re.sub(r"[^\d+]", "", text)
    if re.fullmatch(r"0\d{9}", n):          # 077 123 4567 in Sri Lanka
        n = "+94" + n[1:]
    if not re.fullmatch(r"\+\d{8,15}", n):
        raise Problem("That number does not look right. Write it like 077 123 4567, or +94 77 123 4567.")
    return n


def friendly(e):
    name = type(e).__name__
    if name == "FloodWaitError":
        return f"Telegram asks you to wait {max(1, e.seconds // 60)} minutes before you try again."
    return {
        "ApiIdInvalidError": "Telegram did not accept the two keys. Copy both again from my.telegram.org.",
        "PhoneNumberInvalidError": "Telegram does not know this number. Check it and try again.",
        "PhoneNumberUnoccupiedError": "There is no Telegram account with this number.",
        "PhoneCodeInvalidError": "That code is not right. Look at the newest message from Telegram.",
        "PhoneCodeEmptyError": "Type the code first.",
        "PhoneCodeExpiredError": "That code is too old. Go back and ask for a new one.",
        "PasswordHashInvalidError": "That password is not right. It is your Telegram two-step password.",
        "TimeoutError": "Telegram did not answer. Check your internet and try again.",
        "ConnectionError": "Cannot reach Telegram. Check your internet and try again.",
    }.get(name, f"That did not work ({name}). Please try again.")


class Setup:
    def __init__(self):
        self.active, self.stage, self.mt5 = False, "key", {}
        self.client = self.keys = self.phone = self.hash = None
        self.busy = threading.Lock()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    # ---- used by start.py
    def begin(self):
        self.stage, self.mt5 = "key", {}
        d = read_login()
        if d.get("api_id"):
            self.keys = (int(d["api_id"]), d["api_hash"])
            try:
                if self.run(self.known()):
                    self.stage = "channel"
            except Exception:
                pass
        self.active = True
        threading.Thread(target=self.watch_mt5, daemon=True).start()

    def state(self):
        return dict(stage=self.stage, mt5=self.mt5) if self.active else None

    def do(self, action, data):
        if not self.active or action not in ("keys", "phone", "code", "password", "channels", "choose", "back"):
            raise Problem("The setup is already finished.")
        if not self.busy.acquire(blocking=False):
            raise Problem("One moment, still working on the last step.")
        try:
            step = {"keys": self.set_keys, "phone": self.set_phone}.get(action) or getattr(self, action)
            return self.run(step(data)) or {}
        except Problem:
            raise
        except Exception as e:
            raise Problem(friendly(e)) from None
        finally:
            self.busy.release()

    def run(self, coro):
        f = asyncio.run_coroutine_threadsafe(asyncio.wait_for(coro, 60), self.loop)
        return f.result(70)

    # ---- Telegram
    async def connect(self):
        from telethon import TelegramClient
        if self.client:
            await self.client.disconnect()
        self.client = TelegramClient(str(HERE / "telegram"), *self.keys)
        await self.client.connect()

    async def known(self):
        await self.connect()
        return await self.client.is_user_authorized()

    async def back(self, d):
        self.stage = "phone" if self.stage in ("code", "password") else "key"

    async def set_keys(self, d):
        a, h = str(d.get("api_id", "")).strip(), str(d.get("api_hash", "")).strip()
        if not a.isdigit():
            raise Problem("The first key (api_id) has only numbers.")
        if not re.fullmatch(r"[0-9a-f]{32}", h):
            raise Problem("The second key (api_hash) has 32 letters and numbers. Copy all of it.")
        self.keys = (int(a), h)
        self.stage = "phone"

    async def set_phone(self, d):
        self.phone = phone_number(str(d.get("phone", "")))
        await self.connect()
        self.hash = (await self.client.send_code_request(self.phone)).phone_code_hash
        self.stage = "code"

    async def code(self, d):
        from telethon.errors import SessionPasswordNeededError
        try:
            await self.client.sign_in(self.phone, re.sub(r"\D", "", str(d.get("code", ""))),
                                      phone_code_hash=self.hash)
        except SessionPasswordNeededError:
            self.stage = "password"
            return
        self.signed_in()

    async def password(self, d):
        await self.client.sign_in(password=str(d.get("password", "")))
        self.signed_in()

    def signed_in(self):
        save_login(dict(api_id=self.keys[0], api_hash=self.keys[1]))
        self.stage = "channel"

    async def channels(self, d):
        return {"list": [{"id": str(x.id), "name": x.name or "No name"}
                         async for x in self.client.iter_dialogs() if x.is_channel or x.is_group]}

    async def choose(self, d):
        chat = int(d.get("id", 0))
        if chat not in [x.id async for x in self.client.iter_dialogs() if x.is_channel or x.is_group]:
            raise Problem("Pick a channel from the list.")
        await self.client.disconnect()
        self.client = None
        save_login(dict(api_id=self.keys[0], api_hash=self.keys[1], chat=chat))
        self.stage, self.active = "done", False

    # ---- MetaTrader 5: only looks, never trades
    def watch_mt5(self):
        try:
            import MetaTrader5 as m
        except ImportError:
            self.mt5 = {"missing": True}
            return
        while self.active:
            ok = m.terminal_info() is not None or m.initialize()
            t, a = (m.terminal_info(), m.account_info()) if ok else (None, None)
            self.mt5 = dict(open=bool(t), login=bool(a and a.login and t.connected),
                            demo=bool(a and a.trade_mode == m.ACCOUNT_TRADE_MODE_DEMO),
                            algo=bool(t and t.trade_allowed), balance=a.balance if a else None)
            time.sleep(2)
        m.shutdown()


SETUP = Setup()
