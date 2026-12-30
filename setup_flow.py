"""The step by step setup shown in the window: checks MT5 and connects Telegram.
What you type goes only to Telegram. Nothing is printed or logged."""
import asyncio
import base64
import configparser
import os
import re
import shutil
import subprocess
import sys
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
        "IncompleteReadError": "Cannot reach Telegram. Does your Wi-Fi need a login page? Check it and try again.",
        "ConnectionError": "Cannot reach Telegram. Check your internet and try again.",
    }.get(name, f"That did not work ({name}). Please try again.")


def safe_home():
    """Windows cleans its Temp folder, so a bot opened from a zip is copied somewhere permanent."""
    temp = os.environ.get("TEMP", "")
    if not temp or not str(HERE).lower().startswith(str(Path(temp).resolve()).lower()):
        return HERE
    new = Path(os.environ["LOCALAPPDATA"]) / "Dragora Signal Reader Bot"
    if not (new / "START HERE.bat").exists():
        shutil.copytree(HERE, new, dirs_exist_ok=True)
    return new


def desktop_icon(again=False):
    """Puts the robot on the desktop. With again=True also when it was made before (every app start)."""
    done = HERE / "icon_made_4.txt"
    if os.name != "nt" or (done.exists() and not again):
        return False
    script = ("$ErrorActionPreference='Stop';"
              "$w=New-Object -ComObject WScript.Shell;"
              "foreach($d in 'Desktop','Programs'){$p=[Environment]::GetFolderPath($d);"
              "$f=Join-Path $p 'Signal Reader Bot by Dragora.lnk';$o=Join-Path $p 'Dragora Signal Reader Bot.lnk';"
              "if($d -eq 'Programs' -and -not (Test-Path $o) -and -not (Test-Path $f)){continue};"   # Start menu: only if installed there
              "$s=$w.CreateShortcut($f);"
              "$s.TargetPath=$env:BOT_EXE;$s.Arguments=$env:BOT_ARGS;$s.WorkingDirectory=$env:BOT_HOME;"
              "$s.IconLocation=(Join-Path $env:BOT_HOME 'robot3d.ico');$s.Save();"
              "Remove-Item $o -ErrorAction SilentlyContinue};"        # the name used until version 1.18
              "$u='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\DragoraSignalReaderBot';"
              "if(Test-Path $u){Set-ItemProperty $u DisplayName 'Signal Reader Bot by Dragora'};"
              "$f=Join-Path ([Environment]::GetFolderPath('Desktop')) 'Signal Reader Bot by Dragora.lnk';"
              "if(-not (Test-Path $f)){exit 1}")
    try:
        home = safe_home()
        (home / "robot3d.ico").write_bytes(base64.b64decode(ICON))
        quiet = Path(sys.executable).with_name("pythonw.exe")       # opens without a black window
        exe, args = (quiet, f'"{home / "start.py"}"') if quiet.exists() else (home / "START HERE.bat", "")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", script], timeout=60,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env={**os.environ, "BOT_HOME": str(home), "BOT_EXE": str(exe), "BOT_ARGS": args},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            done.touch()
            print("The robot is on your desktop. Double-click it next time.", flush=True)
            return True
    except (OSError, KeyError, subprocess.SubprocessError, shutil.Error):
        pass
    return False


class Setup:
    def __init__(self):
        self.active, self.stage, self.mt5 = False, "key", {}
        self.client = self.keys = self.phone = self.hash = self.warm = self.loader = None
        self.found, self.all_found = [], False
        self.busy = threading.Lock()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    # ---- used by start.py
    def begin(self):
        self.stage, self.mt5 = "key", {}
        threading.Thread(target=lambda: __import__("telethon"), daemon=True).start()     # ready before it is needed
        d = read_login()
        if d.get("api_id"):
            self.keys = (int(d["api_id"]), d["api_hash"])
            try:
                if self.run(self.known()):
                    self.stage = "channel"
                    self.loop.call_soon_threadsafe(self.load_channels)
            except Exception:
                pass
        self.active = True
        threading.Thread(target=self.watch_mt5, daemon=True).start()

    def state(self):
        return dict(stage=self.stage, mt5=self.mt5) if self.active else None

    def do(self, action, data):
        if not self.active or action not in ("keys", "phone", "code", "password", "channels", "choose", "back"):
            raise Problem("The setup is already finished.")
        if action == "channels":                # only looks, so it never blocks the other buttons
            try:
                return self.run(self.channels(data))
            except Exception as e:
                raise Problem(friendly(e)) from None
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

    async def connect_early(self):
        """While the person still types the phone number: connect, and move to the nearest Telegram center."""
        await self.connect()
        try:
            from telethon.tl.functions.help import GetNearestDcRequest
            near = (await self.client(GetNearestDcRequest())).nearest_dc
            if near != self.client.session.dc_id:
                await self.client._switch_dc(near)
        except Exception:
            pass                                # only a head start, Telegram moves us later if needed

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
        if self.warm:
            self.warm.cancel()
        self.warm = asyncio.ensure_future(self.connect_early())

    async def set_phone(self, d):
        self.phone = phone_number(str(d.get("phone", "")))
        if self.warm:
            await asyncio.wait([self.warm], timeout=20)
        if not self.client or not self.client.is_connected():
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
        self.load_channels()

    def load_channels(self):
        self.found, self.all_found = [], False
        self.loader = asyncio.ensure_future(self.read_channels())

    async def read_channels(self):
        async for x in self.client.iter_dialogs():
            if x.is_channel or x.is_group:
                self.found.append({"id": str(x.id), "name": x.name or "No name"})
        self.all_found = True

    async def channels(self, d):
        """The channels found so far. The window asks again while there are more."""
        if self.loader is None or (self.loader.done() and not self.all_found and d.get("again")):
            self.load_channels()
        while not self.found and not self.loader.done():
            await asyncio.sleep(0.05)
        if self.loader.done() and not self.loader.cancelled() and self.loader.exception() and not self.found:
            e, self.loader = self.loader.exception(), None
            raise e
        return {"list": self.found, "more": not self.loader.done()}

    async def choose(self, d):
        chat = int(d.get("id") or 0)
        if str(chat) not in [x["id"] for x in self.found]:
            raise Problem("Pick a channel from the list.")
        self.loader.cancel()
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
            time.sleep(1)
        m.shutdown()


SETUP = Setup()
ICON = "AAABAAQAEBAAAAAAIABjAwAARgAAACAgAAAAACAAbQkAAKkDAAAwMAAAAAAgAEEQAAAWDQAAgIAAAAAAIAC0PAAAVx0AAIlQTkcNChoKAAAADUlIRFIAAAAQAAAAEAgGAAAAH/P/YQAAAypJREFUeF51k19oHUUUxn8zs/feTTa1iblJ01RIrS2karDFQsUkVLAPGhXEpxYbAiqpFQQTYhSpUStibc2DT4IPQsiToD5YVLSC0ipYCiXEaiv+aZLGJCS3mqT37t27uzMjs/HVAwMz53znnO/MzCcA7tvTPyClGjPWdmCNBCGkhPVyigA2NXgY45DWIqSRQswao0/8ODU5Ifbf8+QRKdSkxWKsdiikEFSjlL4Ht2ANfPntMnW+wlj7X1whEA7fL7VJ3tEmIUlr2lqNEBYpDYmGB/ZaDnQlJHrD52IO47Aux+V6xuh2Q4qUUqWpoVKpZkxrtYS3PvQz6pX1Emkt5yYjCOpQSqpUp4Bo94xJEVIQhhH19T4PPXI/jU23ZFS379oGVjD3x18Z/dV/bvLD+UuE1ZBCIY81Fs9iiKOE1i3NnH7vJfbt68qS/88uXJhmdOgUpeUb5PI5PDdTFFU5+vyhLHn6pyvMzM6glMo6OBNCEMcxxWILvT37OfZcP6+8/DZeTuLV4gi/Psfee7v4+NPPeHFklNm5WTyl8P26rIBrkGpNc3OR8fFxOnfuycaN4wiZxDUODzwOSnH81deZufYrr40dZ3j4BcKwnK3h4aHMV1qe59TJ00RxzBOHHiZJYmTBz3HnXTuphiGumKPb29tDd3c3Oq1htKG3Z+MMght/r7BSKnHHrg7yBQ9Pm5Qzn3/F4OAAvu9TKAQ89fQzaJ2yte12SquLDB4bJJ/LEzRsdk9IpXyT7859j9YJXlipsDC3iOcpPM9DG0Nx020UG9vZWtzOzOIVPJVjdb3E4sISLa2tFIvNXL82T7UaIpUnmL50mTROGBkZYnNjE/NLM1z+7SKffPMBedXAn9evMrf0O023NnP02UGiapWfp39BKoEnMAtJErdPTnyk33hzVLW0TDA1NbXx55UiqoUcUF1IqdjduZsdOzp49+T7WutEgVoQ29ruPiIQk+6d+x47SN+jBwmCAOuEJzJdZntna2trfHHmLGe/PkfOy2Gx/U6ttLV0DkgpxsrlckcQ1Eu/zhdOD+7WN8xmOqhFNVupVE0Q1M8aY08srVyd+BfVh4AmpnKwmgAAAABJRU5ErkJggolQTkcNChoKAAAADUlIRFIAAAAgAAAAIAgGAAAAc3p69AAACTRJREFUeF6VV2lsXcUV/mbuve++zVtJCMQJzmpjh2xQpUkcERoWFXBTWnAqdoqQEFtEQgGppCCVH6VpES2pqkpVC4gGRByCUMNWQUMUSOKsdjDOvtgoixNvz37Lve/emanOeX7GoSGhI1+9+/xm5pw53/m+c0YAQGNjo9XU1KR+MPPeCbZlP2agGow2EyHgAAaAoGnfGAZCFP5vzLfP4bUGgZDiqIC1PlThqubW144VbYriy9yZdy6R0nlZSDlGawVj9DmMfj3ItlJkGLAsAfbhPEMICSktGK27tA6Wbm1dvYZs8xHmzLrzNltGmrQOobVSgmaf+9g8yLjna5SXOQAk+lMeoq51ISeMMUZLaVlS2gh1vnFby+q14qq6xsss224VQpZpo7UArPOeRAp4nkbtlChe/G09EOaxfEUr9h1JFZzQ5w+FAZQUUhqjUyoMZ9rStpdJaZWHKlBk/AKRhIRA1gux4Kokxl50GBhMYX6txO69BjFXQ18IC8BSRivbcsqNjWW2NmoxFLmtpTHnSrazh1Ia8ZjABxvOYO6UDLQf4qMtWcRcC0pR7lx4DwgjlQqMhllsG62qdDGdOePPP+iAkYjA4a9yWLVhGkIvxNFTe5BMSGgO/4X3IAIZkLOmygaMVaDR2YP+I4WAlII3HjlHKQGV92DbCpAaeS8DFS05awM6U3EtwfItcbGkNoRb4SHqFT+lBDzPQ29vCrmcB6VCfsIggBAGs+fVYtTFpYiWCiz44RymWRgGQ/MUr6G1tAftNXLvkTbtkXwflhMhkOofwNTqKty0eCGumF6NRDJGu3AkbMfG90aXIcgHyOfzKC+vQNfJHoRhnk9OTzbjYU/rAbz37kYcOngMJSUJXv9NdREzLm8YEf9C2DLpLG6/uwGPLbsbFRWlCEPGi6WBNIDew0CBKEnGVKjgRGx+L6BZFCiJnu4B/PlPq7HmzfVIxONDLPnapD0SW1K0gdQg7rxvMZ59/lGkBzLo7UnBskjFSJtGKiFJYdGYgJfzz/qdGBGEIZyIg2eeewhaabz15r9QWpocVlAWtSuqb2R36OSel8eESePw6hsr4To2++lGIvyZzwfDEBX958QyQ+cdkWXkaiTiMO7ZrMeQZQY1Hrj3KXR2dsB13SHGYGQOWJwwP2q4mr2kSMRjUXSd6cXWrdtw/MRxZkWh/ozM6YIHBQIWXtKZDGKxBOrr56OuZhIGBgYw+qJK3HLLjfjdCy/BjbrDtWY4CZUmr23MmD0N+SCEFMCX+w5h1apV+PSTT5DjbC5gTMXqXHS3bFJxgTAMOR8ur5uOJ598CnO+fwW6e7pROW48nEiEmVKEnjSZPScKOY6FeCLOJ93Z0o4nf/k01q55C4PpNLTW6OvtQ39fP+kIDCXciIe41teX4jlESYrInpYd+P3KlWhrO4Ig9JHzfUSjEagwZJtkm6QdvuejauJYPLD0DsQTUWS9AH9/5XVs3bIJyWQJLMtiB1eseAbLn3gced8bxr9QHQV8L4flyx/HMyt+hSDI8++uG8Ounc1Ys+YdhAFQUhrHE79+EJOrq+DlcgwnKSGHZM78KzFhUhUnXU9PP9raWhGJuBBSIp1K4aabb8Tzzz/HBrdv34HNm7cgmUzy93Q6zXi/+IcX+HtrSwvef/8DlJWXczJu2rQBd9x+BzPCD0PUTJuC9i/2FyJgDHFJ47pr63H9onrmal9/PwYHBhgKGloHqKutY1r5+QDV1dVQLDqSHaT3mpoaBEHI+XN5bS2vKbDLQn+qG93dp5FMJHDtwnpcs3AuQ0CKaFPCRGMuWva04csD+7Fw4QJUlJeiJJlEX/cpThbLdtG8bRsc20Ym62H37ha40XiB98YgQqHetRuh0nDdCLZt3w7biQ7BU4BIWhLZXA7r39+E0A/gRhyOvE3J5Tg22tv3oaunG1deOQuTqsajsrISRw7t5wYjkUxi69Zm3HX3L5iq7e3tzOUgzMOxHcTjMbS1fYF77rmPYWtubkYymeDELTKWGET14dONn2FURQWrqFEaNkXZ931WroqKckQcGydPncbJkyfhOE6B9waIRqNYvfoNTkjHdfi760TRm+qGG4kiFotj3bp3OGJlZWVD4ReANrBtatcKFbGivIxl3Pc9jgonYRAEOHTgKGqmTya1Rz7Ic4KQBBdbBduyMH78eGilYNsOHv75C5Ba4jd/ux+en0UykeSoESQUpVAplm+aP3r0KJSVl8DPEkQO9h88xFoRkQ5BoLgGnOg8hcDPI317BjXVkzB33jy8/VUHLMtGzk9j+tSrccP8W5HJ5VBROgrrPvoHJlRWY8n1j2Bv5zbcuuhhnO49gWQ8jo8+fxutBz5DzEkwzjNnzUbl2EvQ1voV2nbuxZmubrZJtm3KRAozldXDBzrQ29vHgnTbz36KXTt3oPPoYcTcBPYd2419x1oghUQQBtDGR3vHZjx9718ws2YhVr7yKPwgU2i9oRGLJlgPqiZMwk8W/5h7AhKxIwc74EYjbJMaFVJCRckiLYFQ5XFg3yFkcx6mT6vBsuXLUFM7jSdTrQ9DH/kwBwEF23IZrr82PcvG+9MnoU2IIMzxXIK2uqYWDz/yCCZPrmKV7Og4yvQsdErcACkbRndAiImElSWl+PC9j9Gw+AaoII9rFszDuMqx2LBhIw4ePMjYFssQ8ZiiEaoC321rFvOaRtR1MWXqVCyon4+xl16MrtOnIUwUWzZ/BrpxaE03GvozHWLcJTNeklI+ThcSaVlWejCNh5Y+gHvuW4L+3j7EYlEOazab48T6n95uSKyKtxKqAZSwBGMmk0FfXz9KSpJ4952P8fqrbzJltdaKLiha6z+KSy+tu0xqwRcTAz6CFQYh7n/wLtzccB2fKO8XWDFs7EKDOqahikjj3x9uxD9fa2IKE34Cgi8mWpqZfKDK0XW3CctqGqqM1H9Jz/PF7Ktm4JpF83FZ1ThEIpGhVus79P0AgnwenZ3H8el/PseuHV9Q4hkhhBYQFldLpRqPn2lfK4BGC2hSY0fVLoGFlwXEGMKXG8tsjk9AISSJ/X8GRW1gMM1L4rEY5wwlrYHpgsLSE91715Dt4nGok1BjxtRMkBqPGaABMBOllHT7HNGUfvdBByAFLBQzqkx0Pcd6LbGqq2v/MYKabP4XdonVUvWsQE0AAAAASUVORK5CYIKJUE5HDQoaCgAAAA1JSERSAAAAMAAAADAIBgAAAFcC+YcAABAISURBVHhetVoJkJXVlf7uv7y1d/p103QjiGw2W4BRm00RnVFWZY0VRMIEg9ZUzMwk6oRhkpGkdGqqrHKSMjMZzUQZmcIwY1gmOjLRoVkUBDQBWhAbOrI0j97evv7LnTrnf+/166YJ2JrT9eq9fv9/7z33LN/5zv2fQJGsXLlS3b59u0VfzZ7+jVm2tB+CxF0SchQg/cX3/vFFJATEOQg0K0LZduDYzw/SmsU6koi8IvkLt01eM1bXtOeklEsURdWktCCl/cfXdwARQoEQKmzbMoUQuwzT/N6R4/9+pngTvIH8F3dMXb1EFa5XhVAqTCsDSFgQUETRRm9UhBBQaCQA25aQUt7o0IJI0kDChoCqqW4yZNiS2bWHP9q6K6+zyH/4k8kPL9ZV5Q0ppWZL2xSA9rlXzIlQBAzDRjJJ0Sjh82nQdQXS/vybyIsETEUomhDCNCx72dHjr+0m3clEYub0R0ZZlv0RgFJpWzb7bpBCRk9nJOpq3Fi59CZI6cL2HZ8i2JmGx6XBHoQnenchbaGopFtMVZWp7x3bco6sLA3DeF5TXaWGmTEVITQMdhEBmBbg90q88MwYjG2aDGQvY8ZEL9Y/fQJZIwVFUcgpgxXFskxT19ylhpF9HsCD4vZJq5sg7IOcqF/A8iSkWzxhoGnaULz8bBViSQFpROGzgA3PAYdPXkCJV8cXiCRHyBMUJFKZpUlprlEUTbGkZYnBWj4nti2gawraL0fQfdFGmSsCK2Ogq9vG5aAKXaMQsgft4KJ8kJpQVNs212g25FxIk3YlBu/ZvGEkdB04H0zjh/9sY90D5bAME1t+ncD5bgM+t4T95SCysKUJ0l2TUt5MMEf+GGxgFgsp6PMIvHUoCXX0bKRCKbz7wUGUlihflvIcrbbNnrxZA2zvF4ycq4Tm83sF3JoJUzHg9wjO28HUgmsLx4tXo0rxeUVQZRMC9DeQZLMGTJNBAYqiIZMxoFgSbreruPgXxbRT6AZjSA03TBN6K2s2a8IwDK6wtAUyQX4r9LmuIQBN16FpKhKpGOpHBmBbCs63XRiwplPF1nUNLpfOm6LwuFGhHLjuvVRZSc1oNMGL1Q6tRn1DDXx+L8WFM14AtiXhK/Xgrj+7DalUGrrmgkc3cee8SRgauBk7fvk2kskIVEVljsDDhEAykcHFC0FcCXZxoSspId4ob6hyiym3Lrn2DiSgqgoy2Sws08KcubdhydK7MXHSGFRWlbOFrxVCebdoigrTIkphw+V25/ea84TjN8u0EQpFcfx3n2DnG+9if/MRaJrjESIG14hUZ64p4xcPuAGykKqqSCXTqBpSjqc3fRP33jcTqqIgk8nCoonJ+qxD31wgq+a/pXnyuXI1jWC6xnslz7pcLliWxP++/R6e/4eX0dMdhtfrgWUTpxw438TkcYv6boCjRYIoRzqVRV19AC/8dBMaG29BOBzlieiaQknM2eyoWpi+OBn6761oJeejoz0VN4p7SnwifCWlJTj1cRue/PazCAY74HG7nbyg9fqZW0wat+AqD5Bi5DpNV/Hiy5sxbXoj4tEEhxNdkzwRLU4e6K9xkQzk22JD5q7nb3OQSMI0LPh8Phw7chp/9a1nYFkmFKEU8qZYlPyg4nfSKR5P4OF1SzF1WiPCoShbnS7QfZqiwKVrnAOqInIvhYkaLURhRp/pnTbd55X/nq+pjD5ul877IqNJ24bboyOdTmHq9An42uoVSMQTYOqT22Dxu9bfJ2ThTDqDhhF1WLLsXsRjjuXJ2vTOuJ7NoqOzB4lkiqHUaVxyYFqwqgOxuUAZUCgsaLzP60FtoAo+n5fRi3KMnJtKpbB8xWLs3vU/6OrqhK7rVxXDq2CUlKFJ7pjxFQQCVUjGE2xp0iuTNdDReQWtZ9tw6tQphHq6QTW2kLSFcLqGkAWLKnLWMBCNxqG5PKirq8ecWU2YPGkcMpkMTNOCaRgYMbIeM2fcjm2vb0dFRcVVNeKqSsx1QQATvzIeqqY7A6SKbCaDi8Eu7N+3Hzt/9QbOnm1FOp3mhQhdBsaIPyz5DVO41dTWouXjFixfuhSzZ0yDZVnc1fX0ZDB6zFiuRUT5+zMHrbhh5zi0JVRNQX1DHU9ssZst/K7lU+xrbsYrP38JPaEQNE0vUApVc7pPWvRqUL1aKPaL76dx5z/7DNFIGLqqwO3yYcrkW5Ax0ujq6YbL7WEqTnCa92Je+nRfeTTQNZV3nEpn4NJ1nP60Da9t3Ya3dv8X54fb4+mtwADCPT2c4GVlZU6IXMPwDuIKhMJhHl9WXu7kiJRc5MKRGA40vwPbVlEb+AuUlCpIpVOsOMU/hWv/WqKQS/J/ZO2598/AstXzUVLqYy5vSWDP/x3EO3ve5A0RxyGkoEUpvCzTxNqvP4JVq1Ygk0n3wmseZot2xHmUTmPVyhVYu/YRmKbpVFpGIIuRrau7G/ua38F77x+Fy+WBkTVQWVWGx/5yNR586H7eTLHOCi1ElqEYv2lEHeYvuhe3z5gOr8/LIRKNpfDB4cOIhp2wyRMtCoNEPI5NmzbilV+8jNe3bcXjjz+GeCxWCJFeDJIMqbFoBI8/tgGvb3sNr/ziJfzdpo1IJGJ8jTdh21BVDYl4GHv37kMknOE21e12Y9SYmzHrzjtw04h6TnLGCyq4Ti8smQJPmT4B8UQSFy8GYWRNViQciaKz84qT3DkUYajNZDB8+HCsW/d1xOIJpNMZPProepRXVLBlixGJPtN3FRWV2PDYowyTsVgca9euQUPD8JxCOfohBCzLwImTx3D27CW4PW6G6/cPHcOJllMY1ziaeRkXcWk7IcQJZVuYPGk8Ft53JxbPvxslJT5WuLsnhDDBZRFE0mei08Pqh8Ff4ucwMFjBCgSqA3ytv9B3NTUBVFZWFqi43+/HsGHD+P++ECyYtYYiXaxoaYkPixfci0Xz78HEiWM56aVwEInrALmO8L+8opST1uPxIG0kGJE8bp2TWvIJEjuLhb0TjrA1ubnh+pFCLBF3UKm4JgjB7JKsnkymmCYw9zEsRKKRAorlYK0wVlDXa0seWz8sgLLyElRVVUCQErnTPq7EBJPE+o6f/BjvHjiATDqL1atXYUhlGQJDqjBkSDXaL7QVmhdanDbZ2tqKvXubsXzZA7ypLVu24kowyJ4gKxVqA6GMy4VgMIg9b+/Bhg3r+f7t/7kDZ1vPsidozpyNnHfqL4i26BqCHR3YuvnfoLs01JRXw5NjqCS5SuzQgHgsjuCVILIZaglNVqKiohR1w4bh+IfF4OioRtD23e8+hWgsxmN/9KNnC9alGpLnLPkEJcv/4O83wzAt+Pw+bH7mh2zdgcWhJ1RHKURj0Shcbh0lLn8fOsGFjJPMMGAYJiorKpFKOidopADRZo/HXXBvgd/ksLujowPf+HPHomRJB6+phiThdnv6xDZdSyQSeOKJb7PBiPsQwtBcxXSkOB8c/cCbpw7Qqf4Ge4PDixsOPhI00d3VA3eZmxGJrO9xu/DBsRM4evQoNFV1bMLNfB4hJbxeLyuetzKBVTwRwYSxU/HZxbOwZG8zQkYhhWkMCSlA6/YHCPrf5XbxOWtejGwWtteFSHeUddOl05ZyHXAYpYLTLZ9y8cofi3OnBBs+j4fOt9kLhRMJotaQCEdD6Al3IRTpRjQeQU/3ZSy9bw22PnsAS+auRSwR5t6Y5o8noohEQ3wvvcKxHkcJxekznI0IBojq6moGFefMClA0heHzXOvvWT+uyJQjDKNMlQU6O7qRSqTg8boK2D28fihGjxmDK5cvMOLw4SwVHWmjxFuKeTMWcpNObslk02i8ZQqaxq/CNzd9FU+t/0ecaD2EU+c+gq67cM+shSjxlXE76uC9hQ+O70cyHe9t9CW4P6hvGI66ulrORQ5jXUcqnmQdVc0hdkVJ7GQ+xeKRA79lRFi+bDkvEKgegmnTpuFUy3Fcbr9UOA+ybAN+XznmTF4FVSFKZTOUWobE3/74YZxqO4iGN4fjb9b9FF99ajKeeGQzmhqX4JO2E3C7PLw4Kddy5jiS6SgUOhR32A4qq6oxdepUBKorkYjRc4YUmvcc4o30nqI4nimcC/G/uYpJ/UAsFss9WbFx99zZOHbsQyTjMURjce4PXIoHXeF2bPzxqiLcprMHG36vD3W1I7Fz388wZexs/OonR9DTLbH+B/cgmgzmNuzQdr+3BC6dEplywkZpqR9jxk/k3oBaScsWSCSSSCaSXJWd5OlFxL79AIeSyll+/vcXgDvv4MGjRg7HsqUPIBaLovX0CaYbFAIU25UVngLLLOQ2FxkbPq8fL+38Pp4u+xf80388CRMRBKrqYEuHdvcmPinkKD967AQsWjgfDfW16OzsgSLK0d5+iT0uhIdrVrEQjKYA4cCCc/TO7x8e/S1WPLSYwymeSGDunCZGjB07/Gg98zEioRAM08ixyYGfommqjliiC995YREjmkf3wzAzhfXz9Nqlq6ioDGDUmFuxcMF8NN0+las8Qaam+PDJ6ZMOD+Oj+eJ6JFPkgTYB0UgOpGSnuKeqfPTwh2g904YRI+qRpXMg08K8O2eiYdhQNO97Hy0tJ9HREUQqlezj0v7ioEueZfc7waHk9PpQUzMUtzY2YmbTbRh5Uz0i0SgXRkDFpYvtOHnyOPcLRdYnBko8ro0yZy8EGiU/gXOqH0FmqCeErVt+iY3f/2tGH01TmHSNHNGA4V9bjsvBOQhe6WAmWhh6Dcm3/H1EgpOSyGBtTTWqh1QysnWHQkin0myYsrIA3npzOyKREEpKCFIpfBy4ocevpLuor5nUJFRxMJcYDkbmrJZOZfDkxiewYPGfIhoKcyXNXeZcIQX6kLbBiJQcislkGulMBtlslnuTiopy7N97DC/+5F/5VJt91+tBLs/SkrM4DOuHTtyhKOoDtm2agGBykj/covdvfWcD5s2bjVQy6ZAuwnDbcs5xBjwwvzHJj6WwJUilFxmGKMZ7B4/iZy++6jBl1aE1uSw1FUXTbNvaeSl48kEufcMDE0bZqnAes0p60kXx5biYJqfXogfvx4KF85jOUiFisveFn9Y5Qo4kxQmeQz1hvPnfv8Gvd/8mdzCmFk496LxaCK6kMcWSUy90tpwTwEoV2G4Nq52wWAi8ASmJoRJB4Yaf75eS4XRoXS2aZkzDxEnjEaipZl4zqPOUfkI51tnRhZYTp3Ho/WO43H6F2SrTlUJqSvq5gQYhTCmxrP1Ky27SPUeXcpuoGbcEUF8ViqjIZTxljUI4QhSC4pMW0106/H4fH39f9zDrOkKRQfOSgYhEEtxS78DPwJygJ3RUFXqmYMswYK1t7/hkV97wRXwvt4nq8WOhiOck5BLasdMLOz9aIGWZSNlOF8cF63oaXkc4hhWal44tnbmZXudqC3uBrA+xC7b8XnvX6TN55Tn8+s1PJ058oS4wdpYU4iFIeRckRkGg389tHHz/MsTJz36mkEhA4ByEaBZSbrvceYZ/bsPFIacjyf8DgAeNKLDFbmwAAAAASUVORK5CYIKJUE5HDQoaCgAAAA1JSERSAAAAgAAAAIAIBgAAAMM+YcsAADx7SURBVHhe7X0HfFzVlff/vvematSbJcuyZBs33AtgwBgIvYQkxGTJks0ugSQLCaQQyG6+7wdsOrubfEs2WTZhQwqb5gSSAKaFYgw2xl3uXe62ujSa/sr3O+e+N/Mkz0gjycQgOGSi4tG89+4595T/KVdgZCSWLFmirlixQnc+5vwpHywUoTGzLTO1UAicCyjjTMusEwL1lmVaAMTILjnqyRJCEZaFQ4pQjgDmYcvCGqF41lq9Jzav2vXnsLMCS5Ys0VasWGEAoHUdFg2XGWLp0qXKsmXL6OKYNeuWggKP93IF4hrLNC+HELWKongtywIsC/TVgjmsG3yvkoACIQQgBH81TTMJyzomFOVFE9bySCr5YlPT4xFan6VLl6rLli2jBR6yIAxZAOyLMeMXz/90jQnjNgHrYxDK2QIChqnDsgziuwFh8SPYm37I13qPE+0e+/94IVUhVKiKZv/W3GZB/FaB+ujK9T8+7hIE5k2+NCSmLMVSdRmWGePHf9I/rkL5sgXlDiGUWtPSYRq6CQhTCEtlsX2f3gayLMsSBmApiqopitBgWeYxAfNHh9vMfz948Odxh0f5XjxPRt2vAA+SerHOn3/rFbDwkKIosw0jRapJF1JfKbTt36e/AtH+IofKgqkoiqaqHuLDZgjcu2r9T1+Qftb9AnhwULubhwAw8/mDzp936/2A9QB9bxgpXZBOet+pO9NEasFQVY8mb0Q8sGrDTx+U32d4l4sGEYClKrDMWDTrliqhaT9XhHqVbiToguSpKmf6yd+nDFmWaQohhKb6hGkZz1m6/snVTY+3wObhMATAxXxVeVpRtYWpVCIFITwkNe8r+3cWpXliWSmPx+cxDX2tZZjXDSYEOXYxqQ658y1VeRqKkmY+Pfb7zH/nUZonQnh4oyrKQuId8ZB4Kc3BqZTFBFgctp0742+qhOp5SlHVhbqeJHtv25jRQTLElo8v4YrRJdaWZema5tVMw1hrGanr12z9TYvcuqLPg/YXAHH//eQ9As//6cByVVWv1FPxFITCO380kKJIZZlImNApcoUFTVPg82m8PuRajxqyzJTm8XsMw3j+yhsar6HnevBBGc05z9hHAByQ59yZf/uA6vXer6cSKSHgebcviWMfVUUgljBh6hbGjwuhqsoPCA0nTybQfKgDHg/g92kwTCtjU9/FxM9tIaV5fB4jmXxwzZb/fcAN5BG5BECGDAvnfeJKxRTLTVMn9InsRh6h4jufiPnhiI4pjUHcedsULJxbhmBRJSAU9HZ1Y82Gbjzy2A7sOdCBUFBlIRglRNbNVBRNmIp1zdoNv3zeHR46zCVkAZMmXe0tD5WvE1BmGGbKFLQ6o4BUVaA3ouOcOaX4t2+ei5KyHphRAUOp4y2iGIeh+g10njDw5Qf3Yt22HhQEVJijRAgsWKaqeBQL5tb23vYFe/c+m7T3tcUMpsQOOQdlobIvqUKbYRi6PlqYT34e2fuaKg++8dVGlBQFEO/2wRQlEGYLhN4M04gh2qmjpHoWvvHFyagu05BKmWkn8d1OxEviKfGWeEy8ljyXkCHDvOT1m5rSJExUWmDRHx27XxHoDhu457ZK3Pp35Yj1FkILjAX8DbA8Y4HEPoiel2EZOpJoRMjjxyM/P4mHf/0WikNeGOagaOq7hUwBRVgKWhXdnCWjgvuFsnTpdukraMpnVeGpMi1+4lHBfCKy5aECBQtnlcGM6BBGOxDdAHQth9X9CqzIDlh6DGYqBtH9CpLhozj/Ax9iEzCKmE+kEG+Jx8Rr4jnxnpgv5s//dEBNhjcKRZxlmoa9+9/9vh89Aekyj6bj549+Do1FK5GKHoai+WTuykzK0M8UsFIxGLEeKEYAh3tuwqce+AMSqShUoY4S4IudWlNRVGGZ1h7DWzh3/fofxwjcsZDsvlwonsmGkSQ82d79o8YLZktn9jbD9HXC5NolymER+WAZBizKaiYBPaFBSfVAb/0zLNOwQ8HRtA4gX8BUVe9k4jmAPzG6J4RyLQT5w2JUqX9WZQrQGxNo3rEaE89ToScAVY9J/lOlkkG1DAbMRBLJmIGgx4tj7WFEkwq8ntGX4WYec5GRci0LwPTpS0OwjMtN0xKCXIRRRmTkyJYvXxnFJfOLoceTgGo7dhaBQjrMpAEzpUM3FCgeDc+vB5KGCb/XAhvEUUSE7VAJByzzcuK9UuTxzKaqHlqM0eT8OWSYQEFAwSsb4njq5SRKfBriPXEke+1XJIFUwoCuAxXFQbywwY+XtlgI+S2MngCgD5HzQ1q/lniv6Xpqkap5vCnDMKjubBQJex/yKMBD/9sF0yjGlfNDMBM9MEwDmqpCqAJCK8IfV6v43rIuKGQJLSGD4VFIpgXDoyle4r1mQVk4qhIgWYjyO4oKpEwL9z/WgVXbSrBg8UKUlJfj6P6DCOgBrNt8CC+81YqATzByOFqZ7xDxnHivCQXjCCwWwnSqd0clkRAQKBTwWXhtWxLGlGrMK6nGzo42xNvKsH7HHgR8pqy6HU0ZwSwkhCWY5wrGKYA1FrJm/90f+A9C3J9gkU8ABJQEPCIJn6rDI+Io8HEYNOqZb5OQPLfGapZlUccOB4OjvdaHCkC4OckSFA6xh2+SrSdQiONgafRHuwYgXlPvhhBKvWK3a71nCr2oQ0nVNAjFFgZmvYCieKiwcjAlMkrIEXST4/5Rr/r7kOPZszkgTATQdV1228j9P0qYnBdRnd976oFtDaCCqtpZ49vtqh7V7fy9d9ZEe+88qr2/KRrwalBVEgATBiz+3uPx2k2s760tQWKfl65415NdGMg1sSZlAKnFTto/g/IBbA5kLeB7wxGUNKpKvbORU/ptGCYXuKVSKWheLxRVtcNCC6rmgVfzIqXrUBTZRENgEInHaI8IRrUPQMyjpmWqbg0GfFBUBZomECoKwO/V2PkjJiuKDq9fQUFBAMFgCMlEArFYgtvcVVXj2oHRahjekT4A7Vp348aQAxVCNEwLHk1F7cQKXHnFEni8Grbv3IWioiKUlpbC41URjkTh8wXRq7TAVxHFBZPn4Lxzz0FdbTVeW7EVO5pOYP+ejYgn4lBZYwzVEDrhlsQW3ona5Mz5AFyMxDMQmOGK3WtKqdtkMgXToMYNGjYh0bshxaqEcxkWGs4ei9kLp+LsWZPxxqq3oJsGl8GaloF4wkA0FkMsGuevkWiUsbGOrk7MnjUNF1w0A9FoiAtI3lz9LFRVOolDIUeIVU1lAfJotvNJT26a8vP4wbjdeygffdrozPkAVI6tKGyXk0kd8XiUFyFQ4MeYmnIUFwXROLEemkYlWSaooSfvJSJP36OiorYEDfV1iPaGUV5aiIrSQvh8fni9XlkIVVKARFUZ4vExSCYTrOqLC3xoOXkCPp8HU6Z60Fg/C2dN8SKRiHPoOPhd2O1mdl2toVs40HwYXR1htLV2oqc7wtfx+72slYjv5hnMO4vZ0z6Y97qOhAhtkyE3JSEU/jkajfEur6ouw5z50zB7zhRMnT4BdXVjUBAKIBD0Q1FUfu9gKuAUDWHbf3LsaIE91D6fbv2Sj8ymhoum7Xk8IJ/BQMrQ+b0ej8q7mJxGd6Vcn2v1u3A6ipBX4F0ej8URDkdx+PAJ7Ni2DxvWbcfmjTtZICgEDQYDDETRffKzspj9Vdjy1xOA9IILgWgkxmHXnHlTcdU1F+LcRbNRN64GmkeFqZPqN3gxqDEj34Xoywf7J7sBlIXPpWKdATaZX7kXm4qnpcA5jSFDVf1pEoAiFGYymQE2AZqKeDyBw4dOYNXrm/DMU6+wUBCRE8rP/Fc0B2L21LdRA2SCaraByZSORCKBufOm4aa/vRqLL5qPUKgAyUQKqZSEY2nBCKd3wreh019n55xKWbwUzrnbySXbl+GNoAh4NA80TUM4HMGbqzbjFz97Els270LA72dtZRhGZtTS2/hIYvbU69/Gj5dEOyDSG0VpWRE+9Y9LccOHL0Mg4LNDLQsq+wKyHFH6RC6nKKv3l/WXZ5iyLWNfzeNEAo5jS44u+wMBHyK9MTyx7AU8/rM/oquzh00gYRdvN4lZb4MAON247N0LgZ6eMBacOwP3fu12TJ7cgGg0wVZOJfvO7dqSbM0r83Nu7/gUfr9LBMCVX7KEPS9RqgSpGajyjHwVm9H+QAB7dh/C9x56FOvWNKGoKCQrd6h4Iw/3czgkZk297m3RAI4K7+npxdKbr8QX7vkH+HxeVvek4px/d3Z8mqVp8+184wiDm7Ja/Nw0HHnJc1Uyb8vyB078T8bNTjzJyX8U15BHmqk9oECAHFYyDRQV/cf3f44/LnsOocICfq63yy94W8JAZ71jsTjuuOtmfOozN0FP6tBTBrxeT78ZFf0dfMcPlv/QBxBKBwMSpnUyeY7fLP/S/mnwwCFD2QTE5qedLOwX/dk7uM+8Dclhtxj0cTzpXykRwX8koHBdih0XUc2iYvHG0FMERwNfue92VJSX4bFHf4tAwD+czZ0XvS1AENnz3t4o7vjC3+JTn74J0UhUesKKfMnSK5ormbb6GRvgJtcOykku5vG3xPnMl7SQyF/m+JRcGsJ+f//bPCVIy/W5ziUH+HdHyC1LBso0rUQ3TMTjcdz66ZsYK/nJfz3OzvLbgRecdiiYvP3u7jBu/sR1+OStH0FvOMKSTQLgpREcsJBKkYfbj/ku6r9e6WAiG/9cv5TfurauQwMxYCDBsIn/fLDP6Edpm+2Umbk/w/YB5CJkPtgxh5yzsIBIbxgf/8QNaDnRjiefWI6iokIZHZxGOq3JIGJ+ONyL8xfPwZ1fuAWJRJKRPJrLQ/X3pBJ1foB+D92HU/23Y75IwDuL3AyX32eToIxzR7ufklb09GQeSItSmJhKJfGPn/87HD5yDBvWbWZNcDqF4LS1gpFTRxh+ZWUpvvzV26CpJFsE98qHIk+XY/28QQ7pLNmm9d35NS3qLt2U3v0uq+SYGkIdNWK8yg36lJKm33k8Cu76wm0oKy+zIev+m2T4ROWwI1tcW7op3EvEE/jk7TeioaEOqWSKUS9nEQj5G7IeHS1ky3EfcgmCg3fSGpLNJwiahYAFQoWup9DQWIe/+/ubOULgCMrZSCPknzZiBcserHT65i6Yjms+eAlj/ATrSqfMfuyM0575hZtsqc5YRXLjnfCpj3XPSadvX5weOgXNdJie/upaIGc4vP0rgo0pkUSVS+RDkVN45VWX4LVXVmPDhvUIBoOnxSk8LWEgqXXKbN1y64fh93q56sYJ02Q4lg6mJNkYOSEhafng99kePP2esmnUrKgqXL1Du8PN4IxIZGF7emH7OlkDUTYLPaDzmY1cfQU8msuUCR4eutLv/p17lLiARAx1nbsV2Amk56dwkGy0yesg4PF68ZGP3oCmpqYhmNKBacROIO1+CvMWnDcb8xbMZMePCjEyRI8oQGegOBAv1eWTU5hKSZSL/ATOAdhawKt5JCCSSrJT2ROOIBKJIp6giR6UTcy+152MIysP+wZcCugUSr+nP3P60ymXy/zCHczQ9Ull+/0+FAQCKCgIIuD38aeRf5TkjdFvQqm95R2AiNZENRUWHsPI6GdaD9ow554zF3PmzMG6dWsQDI48NDwNYaBk7FXXLYHP4+Fkj9zLNuMdB5g1uiME1LNvpKdykrQLKtUKSdRr/4FmNG3dhUOHjyIaT8Ln86GwsBChggIZSjrFJOk4u7+JcCWfT3XH01pIpmtdarjPty7j2E+RZLSFq4jULvKgTB8JLb08moKKilI0NtRj0oTxKC0tYZVO7yGI1zGRaXTQhgvNFGlG2hx0f7JUlf7zejQWrMsvvwzr1q9N32E27ZUvjQgIoh2biCdRM7YK8xbO5B3rVPbIYhdb9dvjaZ3l4lo8XlQpJsGAn7XCpqZtWP78K4wjNDaOx9x5c1FTXckaIhaNINIbYYdIDm/qH0NLVdpX89j2xvniXinHDvezKxlj5Waz239165S+75GlbAoURUMskURHZw8ONB/EmrWbub5w5vQpOGfhPEyeOJ7yxCwITuzvbktzkkUyEHJa2Sx4vRr8fmDB/DmorhqDtraTXM6ePcTMj0bkAxBjSOXPmX82yivKkIon2INlpIxXUnqrcsNKcXDquygoUFTBPsPefc148eU30BuJ4qLFizDz7Clob2vFmrfW4snf/wZHDx/l2Jccy4KCAk6ZOkpejrmSO0T+r796tn/ObjVODUz6CER/IZDikWaWHary7rcsJBNJdIfDMFIpBEMFGDeuHhMnTsLExgtxsqUdGzc3YeWqt7Bw/lxcfuli1NfXIJXU7dRvpm6QNCIXFJEvxFqArkoaE/D4LYyrr8CsmbPx3PNPw+v1s3ANl0boA3CLMWbNnQZNUaGT18KNlg7AYS8gTeFi5sgKXbJvZNPogKnn/7Iae/cfxvnnLcTcOdPx6quv4a67vojt27fTKUmoqa1BfX0dysvK2GyQQxVzds4QKKeazCUY0linr3DK29zRjQ1tBwNUVRxAd08Pjh47ji1NW9h3KSoqxsyZMzF3/kKkTKCpaRsOHTmOyy6+EHPnTEPA50U8SUcxONCHbFvjbCEP9KCBVTrisST8PhpsrWLOnNl4/oVnZJPDCIzAsH0Aulmq3CksCmHS5AZWy4QEup0vO9chTStj/wKWYXJyo72jE6+seBNlFeW4/dZbsLmpCTfd9HE0H2hGbU016utqkUwm0dragqYtTeju6paFm4wk5uBajl+7DMHpJVdw43xL6B2FaAEShkCAEb2OjnY89+xyrHj1FZx73vmYMWceWls78PKKNxDujWH+3GkoLy9GLJaUQmBXBUktQCewkVNoIIkUenpUqMJCQ8N4hAqLoKcSmTa3YdCwfQCydYlkErXjxqC6pop3PdlxGrtmzxuSJplVvxy7SmqcmH/g4GFs2Lwds2fPRFVVOb770L/hj08+gbraGowbNxZ79+5BS0sr20iSblpUepH6d8fWA23eM0UynNPR3d2Nrq4uvl+6d7/fD900sWLFK9i9ewfOu+AiQPFiY9Mm9pvOmjAOdeOqEI8npXfjCAFpAf6eKp0TsGiCs6WjpLQU5WWVOHKkGV6fL73mQ6UR+QCGrqO8sowZQw9JBR5JquVzqp3ZV5OFjqQhyNk7ePAIXnx1Fa69+gq0t7Xjnnvuw/atTSgvK8Xefftx9NhRBkHkTgrY2kOGi3L32/u5H/ffScJATGdtmD6QwmJToMRiLAgnTrTgpReexaLzL0S414+1G9aCzuMgvKO6ugSJBIWL9LymVPBkYkgIDILUBcwU5VY07m84eHAvBM07HCrnbRq+AFDRpGVibN0YeLweBNkxA8PBXOjAu15qAMMy4fN6cLKlFc+9uBIf+MDF2LFzD37/u18j1tvNi3PgwAEGTQqCwXTpVO70p+3xu7g+ULx/psid95AHVQCxWIyFg6KZrU2bcM2112PX/iPYoL2FosJiroIuLQ0gSaPraIwd734BamWkHkbaXSlWjD5UVVZJwGwENCIomOJW8gEIxCGS5UsyhnXif/7e9hf+8Kfn2CvetWsvnnziN9ATMax+cw0LAAEotDD557zdAHsG+RloOd4JWsI+Bpb9mz1792Hlyldx+RVXYfVbm1FcWAxhXcSOHuVRJIoo5xzSyzIUTqolU1Q8q8Fvl5PLXMLwBGH4GsAm5+IR2vm2N8xxrC0E9BCFhQX48zMvQjfAlcG//NmjSCWiaGrawsARYd0ja53qJww5vL7hLVFucju8QyWJgCp4c806FIVCOHvGHLy+ahUKCytQVHAuKmuon0FCyeQHmAb5UCaMlIKUTsOsKLOa2x/Ol4bkBDo9ezLEtzhM81JfPd2kIXe6DImkBiBdQCjegeYjWLNuC6ZPm4o///EP2LNzO3rCvbwLZM/d6WSN/Vl9PnIo9WH500jvmmy8z+vFipVvsCNXUliEFa+/iDFlDSguGQPhidnrKR0BWlVpFkwoMNlXIiGSfQz2M9o5iHwpbw1An08Mc5olKElD1b0UCtL6OrhPmmygjkazPfPCa9A0D3Zs34bNG9aiJxzmhBEPbRom891OltwlA5VQOxoiixHI8qt8iBfeLmWXlb2DgDE5pMW579ffWIUJE85CsKgML7+xHBMbPoNgSYLgnz63w7drI+qUWwh3h6VzaM87INNBJff5LmtePgAxihCr2QumY8LE8ZzYIAYk4nE0TKxDKqHL/LVT+mqHMT6/FwcOncDufQdRGvJj04a16O7uQkqnuRw5o/kBiRadFpzAFstI8qd4PD4UhEKDM+EULvRrOMxHGATNG1QRiUSQSsSZG0L1orAwlLbvTDnVQ/Z/oJD30MH9aJxQiH0HdmLT1q24eMlMJJIdPN1coqjyoykZRuHi2TMn40tfvR2K5oWpG9xfsGPLbrz0l1Xc25jPkTd5aQCyPcHCAGYtmIbiogJ2SAgHoHKlUKFsZ+r/0MQkTVWwYft+xGNRnAi34/ChA3zjw53GRcwnn4H696647DIsPGcBe9UrV67EW2vWorCoaIhapR8z+uQSXOSgybbG6urowNx58zgpQ1XOa9euw0svv8qbwOf1ubRR/kaC1jgai6C7sxPjihvxlxXLMX/OdKh+cvwy9yI1rcRUSssKUdM4mZrZZDu8V0NZZTHWvLkJ8RgBRINL9KA+AF+M4/0xPHu9tZ1m6Ur1F08kUJdMcdI6o8rlRSmnHYmnsGPvIejxKE4eP4je3nAflT8ULcDXi8dRXV2NH/3oB7j6yiv4GkRUfv697/0/fOOb3+GQdPimJQfDqGLXdnAI7//Wt7+Ju+/+HCN9RCSQy597HnfecRda21rZ78k/mnGIzAjQ2n4I06fPxrHjh7Bj5wEsPG88unvCrmEuEhSiwRUtbR04vms3t647ZjAQDKC8qgwH9x1m4RzMxA6qAWStXxIzZk7F4gsXIRKOQKFCT7sHn9QO1bJ7yZnjBZT/71WAY91xtLe2IBEL4+TJE/y+tG2yhTNfIeAOX82Dxx//GRZfeAE7kTLUlN701772VWb+fff9E0pKSvMwB0MhuoaKrs4OfOe738J9997DVU/U8eRo5uuvu4aBmauvvo6v7ZiqIZElEIl24+iRwwiWBPDGm2swb95ZEAqBQJlsJ8mikdJRO6Ya02eNkSeecGeziVBhEJ3Hu7Bnxz42wfx3AxB9dM7/aIXJ0ageU4EPfugKFAT8qCgvRXlpCcpKSzjXTd0+UsrcqAz9rKCnN46ejhb09vaip7u7L2iRv3aUTZQ9Xfj85+9g5nd2dnF/ASFn5PSwT9Adxt13fx4fuPRShMM97KOcLiJm0mcuvmgxvvTFuxHu7ZW5Dx74oPK9dHR04sILFuErX/kyesPhtIM4FJI1AgqaD+2GngR279uKo4d6ZZhsf5Dzld5Ls40ILSV4PeinApQAO92XXXUxyivK7cosuSVz/TdgVTBX+0SjWHThAtCZ4Rs2bcWuPfsZxduxax+2bt+Fzq4eviiDln06YBX09PQg3N2OuN0VnMvJGhC8oZqDRAJj6+pw+6dv4+8550D/MVBC4acMj2jww2c/+9kR5cezkVT/Ju76/J3weDwcvlHo5Uz5oPsnISVT9IlP3IKaWpnIGnqHs9w4vb1t6OhoRW+kE1u3HISmUs4/Uz7HJkBTeSM0bd2B7Tt2Y8v2ncyXtes2Q6jARUvOl/CzbSZzUUa0spKsRZk9dzoOHT7GGDbteJZUMg2JBJclOeouDYxw2ZaKky1tSMRi8Pr9SKUSrML7aIs89D/trnA0guuvuxYN4+tZ7Z4yr4c7jMkzj2LR+eehvqEBx48dZ4EYzAYORvScsXgMDY0TcNGSi9jppOftP2LfEdS6urFYfOGFWLZsGYpLSoZsijjpYxno6W6FN1CNHbv34pLkBHdmWibeVIUjqgPHd8FDUQA75rJAh/5++oxJEMvsWHyAHZYzDGQgxzDh9XkY76fTJKjShTxd8vrp3ynrRc2L9LPGCX95JXlZBW2tbbLUWZhs/zPVK3lw3iH2vE2ct+hce6fLxomM6+TERoCeSqGiohzTp01D8/4DnHgZND4fhIjZSQq5pk/jmoTeSESqd/sR3AIm6xxULFp0Hn73u98MQwNIj4L+i0V7YaECx1sOIho35PlFrnslQSG/hEbeUC0GHY/Hu52ytIkkJk5ohN/nSz9/LhnI7QTSghoGCkIFGDOmEqGiIsTican6HM8HFnqjceiG7vI4ZSqQfI+Ozi4+jYNy/0Ox+W4iyVY1L8bXj3eKiU4Nsu2no11JKrphfIOcA3waGihkRGGgobGBd51U//asoD4ckZJPhZxkruiehx4JpKWeJ5PRWoej7ax1/D6n9EtWP1FkVlZeiqpxsxgI4r4LOzyk+UMVVWUoKAwhEu3lAtxc6z9ARRBV7pgIBv2oqChDUXEh7/j0otr9AIeOnnABDlI4SG3T5K32jg7ela0tLVzO1ReecrZQn0bfU4mdHVkL4OQY+ktzOhFi+yBFxcWDbewhksUevqQsiRdXTT8xggpCKEzLG47rs7NtGN2QSKmux6CnyJ+gbKsEBDi5ZhioqijHWWeXQ6cyI7vGkbQQZR5VSzDvesM9FDPmRKZyagA2ASZpgCD8fg9XpBKw49TeOYxme8wz+O2dyQylraAjEYnCQ14yDVxU+mP+Droinz4nZGHP+E/psqQ6TbYUZJjvCLnF5sZh1ukhCs+i9kf1zUG7r88rYNnTx11l8EMmukQafKIH7WPz7OuYrP7Ly4r50CsH+6DrkqaioVSMR9gT0XOZAMXJwp3y1QY4iotptJqPMX8uVrRfXKDgykWTCyCLF2X6MlTgR1V1BSwhp2Bxl0Oa8mQ+y5LCZU+tra1yxr9dHNInBeqSP103cez4sYxaGZCclba/ppMq6cEEdl2gwMmTJ+1zduTFHG3kkIxKJCbR1tbK+X4eezPAZ8rVcr/6U/9t4dY+9lqky8cyK0J5AS4hDwXZZEnBdCaU9P06IBBENpU8aWJoby85P84N2WifIkEiykun1Z09XYucofKyEn5AgkfTGQwHbh1s5zv7za6W3by5SS58FlmW0i3HzxHmsHvPHmgUrdBFhugHnLLkBEB5vdixfScPdGKNl2VHyjuQd7J1y1YOEZ0EnZvSOzGrykvHUafsFd4M9m+dGgtqlGnr6IaeJPufmS5GpruoMMQNKlxTMMAmyOkDULqXSrBIiijWX7N2CyNLThJaFjYYCIVCmDCBHDQ+dEXy2carx1SWQ1GpcCFox9J907KDI9VyiKLH68Nrr61EVzdhDn1v2WE+Yenk9Tc1bcXuXbsR8PnTx7+OhIiRVOC5e9cubN++A3PnzkEsGs1kAh3W2145xeYrXnuN07tUADvYns5NmYmBGeNmp4VNiTucOHkcR9r22LmADKOpVvPC8+ahIBhwNeVmF4MBNQDHm4qCo0eO4c9PPYMQqRRb7TuO3kUXXYgpUyZJiXclH0hr1IypZAeOFoM8Wnk+RyZUzIekIxpkxv7lpZfxkQ/fwKgbefuO1pHmiiIRH3762M/Q3d2JsrJyexj0yIg+mxa7o70NTzzxJBadtxA9PSnWam7mU3q7uLgET/7xT9iyZStnB0cy5Ys3B6s/ef/SxSL8RZ5zQM9/9MhRbNrxOnxeYjRVD1O/ifRXJtbX2tXCA+1/gA6NyrpC0mZIvUOpz+PHjsiHsvPuJABkFqJRaRq4j81W7zKBZKCyvIwdlZTHy/UABCvns+v7kG1DSbi+/e3v4NJLL2GfhBJDPEbWookjKZSVlmPVqtX43W9/x3X4chL46SH6rMKiYvz0f36KGz96IxbMn4f2tjZmAgufofNzUtLmoYf+1QbGTs+1HcMifStH5GRGkMbXdnS2I+CTncL0Hu7UjkR4fRzesneQg8+DDIiQKp0AhkAwCH+A6t2DCNpfnWpg/nBZA562VeSIlJYU8lgTTfNmooUhkoxGTBSGQti0cSO+8IUv8WfxxG+Plxe+oqISe/btx113fwHxuETqTjfx9JPeXnz2M/+IPXv3oqq6El4fzfv1oKSkhGsc7rrrLmzeuInXZfgYAG995399FLezKXkT2VqgsCCEgmABXzNovwoKQtywk2b6AMKY2wTY6oQKFQhICBWEOP3pPJiEf2VaUl7IVhe26iL1FyoIctKo5dhhdqQQoVBqEB1gO23ud9H3tAuLS0rx61/9GgebmxnznzZ9GqdnV658HQ8//DB76rQQI0X/TiH2d0yEQoXYvmMHrrryGnzu85/DJRcv4YTUnj178f3vfR9r165FSWmJ3ft4miaAS27zsqXrLuyPpo1Jfo/H60/3BchwUI6oJS0wmA+c0wkktUG9e5TDp6lVpO7oYZ2JniQAfPyafUHHRjkyyxGER0V1ZTl2Cmpnoh428oyz1QBmJH4gIqeU5v2vXv0m3nhjFcrLyxkf6OrsYj+BmU9tVA5a6aIhm57+ZDu9pIna29tx71fuRVl5OeMbnZ0dvB6kCUj40mDZYKufg5zTzGxd0Id41oDjF5BPQNPXuK5SPiFdW/N6WCNRylpqw35YgotytoZJIIPsSYy9fQ4BT7Ej7g+W73ffHGmOMWOq+Pe+gD+LJsqP8W6iBaZWcXpQlnBFoKysLF0Q4fjOI2Z4DqLr02YoLy9j3yNlJfl+iE6b5mG/x3WiXx8cqK8+p+Ha8GaqoqXjLsf1dHf38IaV5wRnp5wVQfQHnInrDvOAx/41+8x62yG0s6V9mO/VNHR2h7FzTzMjiFQ/J0/qsk3FUAt1XZ2/jhninD/NGhisIPM0Ez0DAWOyFfz0z/uXwuvE05mbd6yBQ+wf2dNUqBGHibquhcJ1m3HKXLJrZg/cykIDhIEEKQqe80fDDigrSOfoOGBQpsAgQ46c0QJRUeLyZ1bixMk2dLWf4DYwUv/5Ml5qz4H3cS7PNheRupb2U9bbD/Tx+WkQ2+nN781ZKevO7HNCSq69myHnWaTDTGtPU8h7+ZwCmbnM/Rk508EOsEEhYFdXD0/miERIouxKG0f7u4pAWG4tOdmqpbMHr725CeHOEzh86CDvmAySeCrlw3C36PedGDQ4Ueo0Gu3lJArVNHg9Tl/9CLh3Gijr1RUhsRM+yMLWBjnSOVwMJs9+lgqAhkp5g+juCnM4yGcwDCAAA8ZLlMqlXvzDh45LWNFWtW5cWUprXxUjc4JUNJrkaZcUt9PgiGw7VjabMHaYeznt9zjvHSrzqZGys7sN1156E3763V9hasNcxBIRRinPNGV7avKdCMWjMJcScaqW/bwc9752Ru+SNiABb2vpZERwsJT4gFXBnFkSQNOm7Zg2Z1IOGZSUQaq4fxE+j4Kgj9qigwgWBBGN0HgXqXYHZWA+73FTH3/CsaCymomY397VgqXX3Ipv3vsDeEwPitQpuP3rlyOlk0kjwczsoDNB/YWAtC1hLoSfUChNtQBchJPV1tibh+28NG/0zDt27JHnLA1g/4kG1ACEZfsDfmxv2okDew7yTpaLldb/WYWCbpZuurAgAEXzMIrGI+IHOAlEAn5SG+QUEPd73FrBWQTXUmaY34qlV9+O7/zTD9F+DNi9JYrJE6fiMx/5GnqjPSwAg/kaf00ix5L8LQqbSQMUFxdxsafsxXDfScb/cBKOxBva/Yeaj2LXjj2stR1HPRcNXBVsx5UU7rS1dMiiDvt3bgY4JsZRSXwjXg/G1lRybWBJcSmnhHlSeL925gFNgIvhZA9JsrkK136RqnT/TKAUveh9tHjtXa246Zrb8O37HkbXCWDruhbsbt6DSMTCjVfdhiXzrkNvpIvfnxFAlyBSF5BKUzvlZ+b1svv1+n5e7qywO1tMRBuFXgUhQlA1VFdVsEBkNZ80Xs952dJB/tfJY61sfh2NMVBV8KDJIJvjfOQLedF0tKq8qAQgcnnAJKyTJtRjzZq18BYWMVDT0xuFEYvltktpVd5XKdKDEOATi0cHwVbk31EYlEjE8LHrPo1v3vcw2o+b2L8lgUeevhMdkQP4fu0rGN9Yhi998iHseHAjIvEerrztbwpIO0Rivek+xnwp6Cf13a8ANi8i8EzOSAwVlbDDXV9fK0vQsswYpqd1ehQJB6JaSdpkNE2NayeyVS/1o0GqgmUqghjd2dbF41+qq8phGjqjggUBn6w6SQ+Ac9QSMczAhIZ6Thcbeorn2QR6erifsD8NFAHIsqgUKsuqcN6cxZk+uRxEO4HG1dWNmYDP3HIPOk9Y2NcUx8NP3o6dR19mzOCxp76Oe//++xhfNwF33PQNfOPR2+EtoALKzHFF9MxkIuadfT4m1U/hzxzMoZLor4E3N7+O9s4WVxX0wORoULom7XbymwpCRTwDoLFhnGz87LfTSFip6JP6NKg3klQ9lYp3tHWhs607g7kMEkUOPiXMzgnQ8OfVr67nc2wI55ej4cOorWlgVUzhFTU1yJSlnBxeU1OFhvF1PAaurKISnR3tiEUTSCQlniAhoSx+sMup47oDC/iXu3+Cqy69AL2RfsVFA1DrURN7N0fxH0/chk0Hn0Khv5IZ9OK6xzB38iW45pIP4oOX3Iy1W1/Gc2/+CsWhchhGisusO3vacO3FH8e/fe0RLm4ZPBqXIXDQB/x5+Rv44r9+KG/fwil6IYbStcoqq6GqHobRa2ureS0dFU/Ejh7VAxxrwavPreLSfOIJ5QbCPb1ch5lv231eU8LogqRq6NTLzo4ee4avypO7qEqGmckzzTLMJISK8tQL58/G7r0HUFxaiVDhEQ4raTdlY312TUAHO5rYtf0QyrEQsQSZkIGzfU4dQ3t7J3789JfRdPBpFAYqmLn0t6Ri/+fpf8L0xvmYNLkWd978AJr2rkJnuAUBXwE6e9pxzswl+NZXHkZnq4Gje5MwLH1QxIDWgPCF7dsO8BEwPK/ULpXPSpnpucwwKrihfEZldS3nX+bNncEaNpmkJJrS56gd2a0UxcGDxzlJJdFR2R/B1cuD1AE4NLgGsImhYY0SQHLxWV15PaxSZajhfiftUjkJc8bZUzGmqgJd3WFU19QxQkUZLOqicYChnCbABkE8qgc//MM9+MNLj8jAJRuMnJY9xj6hQEVn5Ch6YicQClTANJ2KZhM+TxBt3Qfx06e/jq/d+ghqq8fizpv+BQ/8922IIYrxNWfh2/f9GGbKj+ZtEfznE3fjeNcueFSKgnLrAscEnOjcwzs4p4ZzKH3PFrd3EVZSXVsPVfOhpMiP2bNmcCcUN6LQ8DV3WRgPzaIiGI35QABQmgN5Mp9oSEiI+4OdokiKEEj9kMQpnECyu1fJdqd0lBQV4cJFC/DEn55DRdVYdHW0sTkhwelTZm5TxtRltAlN0KJpY0c6tsjfnmI1ssEptBs88Htod7hnC9LEMh2hYBle2/xrnLP6alz/gRtw5eKPYOWGZ/GXt/6A7//fx1FdVod9my384rkH8eaexxHwFQ0aUjnk0aiE28l7DED2TECaEkJRU2lpOSqr6ziLd9mSRYwBdHMTrBwezdNBqFyfmi5Mg5+DvTSeKJqPkTqVBm0Pz0VOyvLk8RPyfF4eXWIf+84jziWgTf0B5y6chw0bt+Do8RaMaziLGy1JYKjNi8edsAnJTNF2k2MfaRF8HjlMus+/n7KbXMSes5Oe7b9AFnweH37x3P/F2RMXYsqUWvzDh76CD175cUxunIYjO4BlL/wnXtryXygpqJG1dXn2mzpYSW6nUe5lYhqZI2rppnOSxzdOZl+qbmw15s+fjUhMDqAgRtMgFpoYapkqDJ5IorNPZSc3htWDQMRdVsN62Y0hrS3tnHSQJeOyWVMmW2RqiHa5z+/D9dddwcwMBIvQMGEyggEfigoLbW+1L/P7xsaZY2Tlwrpfrgg3W9kzP6IjIg7cLL/S+73eIFp7mvGTP/0fdHeYGFvTiAvmX4wT+wWeffXPeHLN11HgL7Hr7fpfO/fP8orZoW0HH3D8KpqQ7vOqmDBxKoKhEgjLxNVXXMopZ4p+eFagIVvreH1Z9Vs8S7CtvTVd+zAsHkqDOrw/lZ6oipaWFm7N5iIMrky16845XSwjAmptOmtiI668fAmXbVeNGYfGiZPhD3i4wMMpte4LCmXyAxmB6MvE/qrALTj5fE9+QWGgDKu3/R7PrPg1vMKL7pMKVq9Zj8de+pwNEMmumky+ov89ZPk5J/DjCB8BPh4u3fZ4BCZOmoLyMeQf9eDii85HY2M9Vx6TBqMQkLQChdUUDXFNpn2iWHdXu8vbHx4fyQdw+xZDIBOaR0N7SzuOHD6C6soy2QxhI2mydt2Zx0+VqjFcctH5aG1tx5tvbcKYugl86QN7d0OIQhYSamp0/j6HopeUzQm0nb+hwrqk2v3eEH710oOoqZgEoYfw389+BoYVh0ejYkun62YIS3MKkCX/VsLyFlcU02ANavicNHkqqmsbeRMtnDcLF5x/Dnc5M7N1ufvpK/lZlqnJRg/hQWvrSXR0tHE4mK4FGDpZ5F2J4czskfWAKsI9YezcvhvzF8y2J2PYuUDyU5xuYZZ8i2cE3viha9mz3di0HTXjJjGIsX/vTk5c0Mg5akB1CjykRshq8dM02L+73pljeUiTeRBPhvHNX36UwyjdJOYHGDNw7j0X4nkqnXodNoZ2mtzv83OdRTDgxYSzpqO8ug5d3d2YPWMarr3mcm604XmAvPN1NqE0oIvmBJLCpvBQgRfNzft401AB6HALYoRQhGZZ5iFA1Kc7PoZAsmxMYOO6zfjITdfbKosyiBZNiOfdyBVpNjhEtfuWquLmmz7MFbWr12xAWdVYRr2a9++0S63lMfNyIWStO3+Sa12zRwK57e7AJP0BmrMjPWoDmirrF/v6D0OlDCpK+QmCeAkw0zx0ikgFGidOg8dfiO6uLsZKrr36Mj5WjxhOWonQUxkppVj9w6S9KucFJ/QUdu3aamuVIakmh5hxxHvKghwVsOptqDnXNslK3DXj92HH1p04cugYxo8fyzUDVIfGpUgU5jifaAuLIwQ33nAtt469+NJKQPVi2oyFaDl5BMePNPNkEYqJqQ5eqj+DVXG6nKwf5b87B6OMwzkY2JSLpHDKJI0zPoYPztQoKVaMsfUTUFI+hp24RDyGq664GIvOXcA9E+z00TObOj83FdGQUKSrgcmnUsjvOoF9+/ZwI8xwtDdJuhAEUYmjGkzrsFDEIos7+ofEf5ZxyhB2dnRixSuv4+9vvVnacS+5FrKI1OkGY9vOP1ATiTwl4wMXL8a4urF49vmX+WTMkvIalFWMQU9nG1pbjvLu4LFwZP8ozByWsP/1iRPafFoqVUP7uFGFQLDiskoO56ihpq6uGpddchGfJ0RjeJwpX8R0EvaUobNQUIhNepQ4w3Cv4sP2bZvQ2dk5gv4DqiHmru7DhAOstSBuGs7acrxvD2V4+YVXcf2HrkYoGGDptbgxNnOUC+OHNDrezuPT9cK9EUxoHI/b/uHj2LhpC958ayNOtLQhWFiOSWVV3BUci/ZwjzudGSSFQYIf71SiPAL1QFBBR2FhMQIFhYzskRqPROJ8MMQli8/B3DkzOcqgZhN6HPLuSXuSFiA7T3g+gWwyvOUjhnhTEfz+xhsrpfNnq//hrAb/jWWt1SCs1YZpJskHG+rCcuBhWGzPm/cfxIvPvoSlf/NhxONRBjhoqIkTuXGoYUcIsuRZniNA0k9pz/POWYCZM6Zj2/ad2LJtJ44eO4GUacEbKEZlqNwGi3ha7qBZuTNFkiH2bqUQjlQ4Jc40Cw31NZg+dTKmTJ7IqXGCwhMJwvhJ5duxPmlGcvpsX0AOocoMhvR6Ali/bgUOHmzmbqARdB+phmUmFWGtFtMrp4fCmrZFCKXBkgZlyH1VnK9P6SgvL8W//+g7bNspFuDDHql2wOaIFAapFaTdzkSgZOcoiUEqkwtQ2trZLBw5epwnjdDJpJQV47Hpw3N83naidaB8PBV0UCNtRXkZamvHYNzYWj4Qg7J1ZCJ5Z9s4ifRvbK8/ZTPfkGcsS1yFVos2kw/hcBzf/da3cPJki+xLHN46mEIIxbLM5kJdn8lsGFc758eKUG4zTT7XfUj5AYeckPCGj16Hz3/xs4wOkiNHqisN6TgaIC0AUq05cb18aOmKyGNi5PQREi5KIVNk4AynficSsYrWgUa2+r1+xklIyOn+k3oKFplGV1k6x/iGIcM+Q+eiFzafVGHhrAWPgdUQKijBz3/2Syx/ejnXWAx/91u6onhU0zIfPXxs06cls3XjGdOD28nUDHdhKW6lo9Ke+dPzmDV3JhZftIhnBJOkyo0vZ9/0QfuyAjoSQSR7H4u5QymVVedgRRlnmhxImhw4qspNj2ixz1LgxBlPV3GYL5E+MhfkAzgzQBhS52NjLIQKCrF+3Xq88PyL3AA62NCHQUgxKUjXDTpyjJFAoaveF1VD3y2Echah+JxNHSLJ3IAMox75wU8wvmEcxlRXuY6SdQTAxv2d41rpq51NlnCRNA0ywyyTHBlNNxx350xQOvZNO3GM4VMkY2dOidkc53NEZJ8vbGMmMtNKCT9CDYMMt//ssV9kPpUdg2H4woI4rwjLsHYbqvdF4r0CLFWOH19PwPOvbOx22KtMkkklTe0tHfj+d3+AHppQRX3sBOq4JF6qPfulG3yalkS+MrtCqkXyil3v5d+9G17OPdvPQIgevWznjjx80hCOSZPpXLvNy94MlOunsnAyH4/88MdobWmTgy+dcxGGwyUHkYP1K8nzpRxcMFjXWDWjKqmIJkWg0nLc2SHiApLImaPWpDDmLZiNe/75bj7pk8IbQsLIFDgnXGScwQz+IC/dTwOciU18Gkg+ilT5zu53nD6pxp1afkfrOTvf4NNALEvDf/7Hj7F+7SYeyCkh36FhNQ5P5CHkQpgWWr2mNetAy9YWF8C6VAWWGWNrZvyTItRvmSYf7jssZzDjFFLJUgQz50zHF79yJ0qKi7hjlQ5UdpeUsx/gxIiS9az2ncOV8zn04J1KbMP5uDcCseyDn+wd7Ag1Czw/vzQXpCWoOogOkfzRDx7Dxg1N9riZ4R8PawuBriiaZlrGPx89vvXbsHnuiBN/nYRJ3tiYwDoBMYOiUztgHzZxZW24Fw0T6nHHXbdh4lmNiIR7uaOWwiWCNR1cPzMSyR5nYtt+ORblXasD5HlK3Lgrd7fs5ZMGXAo7w2npNC+Fj80HjuCRH/4CzQcOIsSzhkbMfJMCVAvW1sCJ2IK92EtFmXxTbn3C6Exd5awrLdVcnkY1hqdzXJpA5awVFT587JYbseQDF4D0kDNpi4dOuFrBHCfQqYMfvkfyTiIH77BVvv2V9bLd3k1FMyQIr/5lFX7/u6cY9yBNMHLmS3+S1K4wlGuOtDY9b5t9Fst+BkWagprKsx/QNPV+w9RTAsIznP2X8YNl8wIhXDTOZd7CWbjhxmsxecpE6MmE7GDh2RLSNMjQsH/q711KroXL7H5779uJDUJRCe/Yv/cA/rDsGaxf28QtXTR9xRn8JPXH0MnWMylV0Ty6bjx4vHXbA47qdz6tv0chgPsF8CBqq6cvVxT1StOkGa3CM/TL9yXH7lOxA/WvLb54ES66eBEmNtYzYEIoHyU+5Ja3s3L23Q3aTPoOpYw2ywxsonUghhM+QuBPc/NhvPTCCqxetZ7PU6IWOgdLGDlZKUXRPKZpPH/s5PZrgPsBPNjHpmZzKfl3FBUkhPmUoqgLT4dT6BCXOJsmopEYF0KePWMK5i+YxUfS0PRrmrrFyRE73JMRwXDk/8yT1GgSHiaYm34kQadhktu37cZbb27Eju3Uqxhlxjtrc3rIdvpMY63PUq63vf5TlEk2ASBif6C6elaVZulPC0UhITgtmsAhWhBy8Lig1LL4+Jm6+rE466xG1I6tQVl5CUpKihk/J2x9ZJTrMd9OkmNkyIbTEKvOzh4cPXwMe3fvx+HDlN+QI/RZ3avq6bD1LpI73zLNtbrQrjt5solCPpmB66+ZB1gCqoY0qqsnVKmW72nSBOQTkDkYDgjV3+Y4bhHbfoDVP/ULOCdf0MJQazrtHrKTZ4SHIyQq5aKwjoZZURJIlsArrOUo18Hb0R7x6vaZhkMuFJVtPu18QySuO3lyPzGfeZntcwfbGhkhgO/nQqhXmaZu2xDXSLBhU+a2+1YEO1PJZbvTuxULcJ5JdvA6KbEMPNy3HnckZo7XkWvYFEUTlmU8ZyDxycGYTzSYAKTNAX1TWzX9fgg8IO0ytaVwzXQ+nzEseqcnfvKlt9mHIRfTEIKmaPMomQeOtWx/0L63rGrfTfkyLz1tsKbm7Ctgmg8pELPtliQq0ZGH1YxUj/UXyUy5wLuX+j/DSDc62w1pPGx4V6P6RRPWZijKvcePb3vB3pQSYRqE8hUAh9gkjB8/3p+I+L8sFOUOIUStFATW14Qevq1a4T1OvNt5BoZQ6EXa5Zhlmj/yFcT//eDBg9RLltPeD8cHyEbpC1RUTK3xKrjNsvAxIcTZrIHsFi15o+lWnnzNzfuUoXS6QIIjQk37SRJX2CYEfps08Whb287j9p8NifkjYQppDjIL7FlWV88qUKz45ZYlrhEwL7cgaoVQqNBe6qsBRpW+T9lJ5kgcx5GWkOo2rWMWlBeFsJabwv/iyZNNERfjneldQ6KhmoD+JIAlKrAiPZy/vHxKoVdRZ1tCXwhLnCuEGGdZZh2A+n5u7/uUnRyv4ZAQyhHLsg5DWGuEpa1Nmsbm9vZd8sBipiUasII24bA9i/8PfuaurFGFsfcAAAAASUVORK5CYII="
