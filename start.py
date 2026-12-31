"""Runs the bot and its window, and installs updates. Updates come from the GitHub repository
in updates.ini, or from files Claude puts in the 'incoming' folder.

An update is installed only if every file matches its list and the self test passes.
The bot finishes the message it is on, restarts, and goes back to the old version if
the new one fails. settings.ini and the Telegram login can never be part of an update."""
import configparser
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import panel
import setup_flow
from account import ACCOUNT, EVERY as LOGIN_EVERY

HERE = Path(__file__).resolve().parent
INCOMING, BACKUP, FLAG = HERE / "incoming", HERE / "backup", HERE / "stop.flag"
READY = INCOMING / "READY.json"         # written last: {"build": 3, "version": "..", "files": {name: sha256}}
BAD = HERE / "bad_builds.txt"           # builds that failed here, never tried again
ALLOWED = {"bot.py", "broker.py", "core.py", "signal_parser.py", "selftest.py", "start.py",
           "requirements.txt", "settings.example.ini", "README.txt", "BUILD", "panel.py", "panel.html", "setup_flow.py",
           "account.py", "learn.py", "dragora-logo.png"}
NEW = re.compile(r"[A-Za-z0-9_-]+\.(py|html|png|ico)")      # new parts a later version may add
EVERY = 20                              # look on GitHub every 20 seconds
SEEN = {"commit": ""}
TRIAL = 45                              # seconds a new version must stay up


def say(x):
    print(time.strftime("%d %b %H:%M:%S"), x, flush=True)


def not_allowed(files):
    return [n for n in files if n not in ALLOWED and not NEW.fullmatch(n)]


def download():
    """Copies a newer version from GitHub to 'incoming'. Returns True if there was one."""
    p = configparser.ConfigParser(inline_comment_prefixes=(";",))
    p.read(HERE / "updates.ini", encoding="utf-8-sig")
    repo = p.get("updates", "repository", fallback="").strip()
    if not repo or READY.exists():
        return False

    def fetch(url):
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.read(5_000_000)
    # A tiny question: what is the newest commit? Files are then read from that exact commit,
    # so nothing is old or mixed.
    refs = fetch(f"https://github.com/{repo}.git/info/refs?service=git-upload-pack").decode("utf-8", "replace")
    m = re.search(r"([0-9a-f]{40}) refs/heads/main\b", refs)
    if not m:
        raise ValueError("the online copy was not found")
    commit = m[1]
    if commit == SEEN["commit"]:
        return False

    def get(name):
        return fetch(f"https://raw.githubusercontent.com/{repo}/{commit}/{name}")
    raw = get("release.json")
    info = json.loads(raw)
    bad = BAD.read_text().split() if BAD.exists() else []
    if info["build"] <= int((HERE / "BUILD").read_text()) or str(info["build"]) in bad:
        SEEN["commit"] = commit
        return False
    if not_allowed(info["files"]):
        raise ValueError("the online version has files that are not allowed")
    shutil.rmtree(INCOMING, ignore_errors=True)
    INCOMING.mkdir()
    for name in info["files"]:
        data = get(name)
        if hashlib.sha256(data).hexdigest() != info["files"][name]:
            raise ValueError("the new version is still being published, trying again later")
        (INCOMING / name).write_bytes(data)
    READY.write_bytes(raw)
    return True


def watch_github():
    while True:
        try:
            if download():
                info = json.loads(READY.read_text(encoding="utf-8"))
                panel.NOTE.update(update="new", next={"build": info["build"], "label": info.get("label", "")})
            elif not READY.exists():
                panel.NOTE.update(update="ok", next=None)
            panel.NOTE["text"] = ""
        except Exception as e:
            if not panel.NOTE["text"]:      # say it once, not every 20 seconds
                say(f"Could not check for updates: {e}")
            panel.NOTE.update(text="Could not check for updates", update="error")
        panel.NOTE["checks"] += 1
        panel.CHECK.wait(EVERY)
        panel.CHECK.clear()


def watch_login():
    """Every 2 minutes: is this login still allowed, and is no other bot trading the same MT5 account?"""
    while True:
        ACCOUNT.changed.wait(LOGIN_EVERY)
        ACCOUNT.changed.clear()
        try:
            if not ACCOUNT.d.get("token"):
                continue
            r = ACCOUNT.check(**panel.activity())
            if r == "conflict" and panel.trading_on():
                panel.STOPPED["text"] = panel.SAME_ACCOUNT
                say("Trading paused: another bot uses this MT5 account.")
                panel.set_trading(False)
            elif r == "out":
                say("Logged out: " + (ACCOUNT.reason or "login needed"))
                panel.RESTART.set()
        except Exception as e:                  # a problem here must never stop the bot
            say(f"Login not checked: {e!r}")


def mark_bad(build):
    with BAD.open("a") as f:
        f.write(f"{build}\n")


def parts(files):
    return ALLOWED | set(files) | {p.name for p in HERE.iterdir() if NEW.fullmatch(p.name)}


def check():
    """Returns the update's details, or raises ValueError."""
    info = json.loads(READY.read_text(encoding="utf-8"))
    files = info["files"]
    if not_allowed(files):
        raise ValueError(f"files not allowed: {not_allowed(files)}")
    for name, digest in files.items():
        if hashlib.sha256((INCOMING / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} is damaged or incomplete")
    trial = HERE / "trial"
    shutil.rmtree(trial, ignore_errors=True)
    trial.mkdir()
    try:
        for name in parts(files):
            src = INCOMING / name if name in files else HERE / name
            if src.exists():
                shutil.copy2(src, trial / name)
        r = subprocess.run([sys.executable, "selftest.py"], cwd=trial, capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise ValueError("self test failed: " + (r.stderr or r.stdout)[-300:])
    finally:
        shutil.rmtree(trial, ignore_errors=True)
    return info


def install(info):
    shutil.rmtree(BACKUP, ignore_errors=True)
    BACKUP.mkdir()
    for name in parts(info["files"]):
        if (HERE / name).exists():
            shutil.copy2(HERE / name, BACKUP / name)
    for name in info["files"]:
        shutil.copy2(INCOMING / name, HERE / name)
    (HERE / "version.txt").write_text(info["version"], encoding="utf-8")
    if "requirements.txt" in info["files"]:
        pip()


def pip():
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt"], cwd=HERE)


def rollback():
    for f in BACKUP.iterdir():
        shutil.copy2(f, HERE / f.name)
    (HERE / "version.txt").write_text("previous version (the last update failed)", encoding="utf-8")
    pip()


def hide():
    """Started from the black window: carry on without it. True if a hidden copy took over."""
    quiet = Path(sys.executable).with_name("pythonw.exe")
    if os.name != "nt" or Path(sys.executable).stem.lower() == "pythonw" or not quiet.exists():
        return False
    subprocess.Popen([str(quiet), str(HERE / "start.py")], cwd=HERE, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    print("The robot now works by itself. You can close this black window.")
    return True


def start_again():
    quiet = Path(sys.executable).with_name("pythonw.exe")
    exe = quiet if os.name == "nt" and quiet.exists() else sys.executable
    say("Restarting the app to finish the update.")
    subprocess.Popen([str(exe), str(HERE / "start.py")], cwd=HERE, env={**os.environ, "BOT_AGAIN": "1"},
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def open_log():
    """Without a window, messages go to robot.log."""
    log = HERE / "robot.log"
    if log.exists() and log.stat().st_size > 1_000_000:
        log.replace(HERE / "robot.old.log")
    sys.stdout = sys.stderr = log.open("a", encoding="utf-8", buffering=1)


def update_while_waiting(server):
    """At the login or the first setup page nothing is running, so a new version goes in at once."""
    if not READY.exists():
        return False
    try:
        info = check()
    except Exception as e:
        say(f"Update refused: {e}")
        try:
            mark_bad(json.loads(READY.read_text(encoding="utf-8"))["build"])
        except (OSError, ValueError, KeyError):
            pass
        shutil.rmtree(INCOMING, ignore_errors=True)
        return False
    install(info)
    shutil.rmtree(INCOMING, ignore_errors=True)
    say(f"Updated to version {info.get('build', '')}")
    server.shutdown()
    server.server_close()
    start_again()
    return True


def frozen(began):
    """The bot writes status.json every few seconds. Nothing for 5 minutes means it hangs, for example inside MT5."""
    try:
        last = (HERE / "status.json").stat().st_mtime
    except OSError:
        last = 0
    return time.time() - max(last, began) > 300


def main():
    again = os.environ.pop("BOT_AGAIN", "")         # restarted by an update: the window is open already
    for n in range(120 if again else 1):
        try:
            server = panel.serve()
            break
        except OSError:
            time.sleep(1 if again else 0)
    else:
        print("The bot is already running on this computer.")
        panel.open_window()
        return
    if not again:
        panel.open_window()
    threading.Thread(target=setup_flow.desktop_icon, args=(True,), daemon=True).start()
    threading.Thread(target=watch_github, daemon=True).start()
    threading.Thread(target=watch_login, daemon=True).start()
    trial_until, build, renew = 0, None, False
    while True:
        if not ACCOUNT.ok and ACCOUNT.d.get("token"):
            ACCOUNT.check()                     # not opened for some days: the login is still good
        if not ACCOUNT.ok:
            say("Log in in the window.")
            while not ACCOUNT.ok:
                if panel.QUIT.wait(0.3) or update_while_waiting(server):
                    return
        if not setup_flow.ready():
            say("Follow the steps in the window.")
            setup_flow.SETUP.begin()
            while setup_flow.SETUP.active:
                if panel.QUIT.wait(0.5) or (setup_flow.SETUP.stage == "key" and update_while_waiting(server)):
                    return
        panel.RESTART.clear()
        FLAG.unlink(missing_ok=True)
        p = subprocess.Popen([sys.executable, "-u", "bot.py", "run"], cwd=HERE, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "ABOVE_NORMAL_PRIORITY_CLASS", 0),     # trades first
                             stdout=sys.stdout, stderr=sys.stderr)
        info, restart, asked, began = None, False, 0, time.time()
        while p.poll() is None:
            time.sleep(1)
            asked = (asked or time.time()) if FLAG.exists() else 0
            if (asked and time.time() - asked > 90) or frozen(began):
                say("The bot was stuck. Starting it again.")
                p.kill()
                p.wait()
                continue
            if panel.QUIT.is_set():         # let it finish the message it is on
                FLAG.touch()
                try:
                    p.wait(60)
                except subprocess.TimeoutExpired:
                    p.terminate()
                FLAG.unlink(missing_ok=True)
                say("Turned off.")
                return
            if panel.RESTART.is_set() and not info:
                panel.RESTART.clear()
                restart = True
                FLAG.touch()
            if renew and time.time() > trial_until and not info:    # the new version works: restart the app too
                FLAG.touch()
                try:
                    p.wait(90)
                except subprocess.TimeoutExpired:
                    p.kill()
                server.shutdown()
                server.server_close()
                start_again()
                return
            if info or not READY.exists() or time.time() < trial_until:
                continue
            try:
                info = check()
                say(f"Update found: {info['version'].replace('|', ', ')}. Restarting the bot...")
                FLAG.touch()
            except Exception as e:
                info = None
                say(f"Update refused, the bot keeps running as it was: {e}")
                panel.NOTE.update(update="ok", next=None)
                try:
                    mark_bad(json.loads(READY.read_text(encoding="utf-8"))["build"])
                except (OSError, ValueError, KeyError):
                    pass
                shutil.rmtree(INCOMING, ignore_errors=True)
        if info:
            install(info)
            shutil.rmtree(INCOMING, ignore_errors=True)
            say(f"Updated to version {info.get('build', '')}")
            panel.NOTE.update(update="ok", next=None)
            trial_until, build = time.time() + TRIAL, info.get("build")
            if {"start.py", "panel.py", "setup_flow.py"} & set(info["files"]):
                renew = True
        elif restart:
            continue
        elif p.returncode not in (0, 2) and time.time() < trial_until:
            say("The new version did not start. Going back to the old one.")
            rollback()
            mark_bad(build)
            renew = False
            trial_until = 0
        elif p.returncode == 0 and FLAG.exists():
            return
        elif p.returncode == 2:             # something to fix, the window says what
            for _ in range(10):
                if panel.QUIT.is_set():
                    return
                if (HERE / "again.flag").exists():
                    break
                if not panel.RESTART.wait(1):
                    continue
                panel.RESTART.clear()
                break
        else:
            say("The bot stopped by itself. Starting it again in 15 seconds.")
            if panel.QUIT.wait(15):
                return


if __name__ == "__main__":
    if hide():
        sys.exit()
    if sys.stdout is None or "BOT_AGAIN" in os.environ or Path(sys.executable).stem.lower() == "pythonw":
        open_log()
    try:
        main()
    except KeyboardInterrupt:
        time.sleep(1)
