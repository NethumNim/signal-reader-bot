"""Runs the bot and its window, and installs updates. Updates come from the GitHub repository
in updates.ini, or from files Claude puts in the 'incoming' folder.

An update is installed only if every file matches its list and the self test passes.
The bot finishes the message it is on, restarts, and goes back to the old version if
the new one fails. settings.ini and the Telegram login can never be part of an update."""
import base64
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

HERE = Path(__file__).resolve().parent
INCOMING, BACKUP, FLAG = HERE / "incoming", HERE / "backup", HERE / "stop.flag"
READY = INCOMING / "READY.json"         # written last: {"build": 3, "version": "..", "files": {name: sha256}}
BAD = HERE / "bad_builds.txt"           # builds that failed here, never tried again
ALLOWED = {"bot.py", "broker.py", "core.py", "signal_parser.py", "selftest.py", "start.py",
           "requirements.txt", "settings.example.ini", "README.txt", "BUILD", "panel.py", "panel.html", "setup_flow.py",
           "dragora-logo.png"}
NEW = re.compile(r"[A-Za-z0-9_-]+\.(py|html|png|ico)")      # new parts a later version may add
EVERY = 600                             # look on GitHub every 10 minutes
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

    def get(name):
        with urllib.request.urlopen(f"https://raw.githubusercontent.com/{repo}/main/{name}", timeout=30) as r:
            return r.read(5_000_000)
    raw = get("release.json")
    info = json.loads(raw)
    bad = BAD.read_text().split() if BAD.exists() else []
    if info["build"] <= int((HERE / "BUILD").read_text()) or str(info["build"]) in bad:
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
            download()
            panel.NOTE["text"] = ""
        except Exception as e:
            panel.NOTE["text"] = "Could not check for updates"
            say(f"Could not check for updates: {e}")
        time.sleep(EVERY)


def mark_bad(build):
    with BAD.open("a") as f:
        f.write(f"{build}\n")


def desktop_icon():
    """Puts the robot on the desktop once. If the person deletes it, it stays deleted."""
    done = HERE / "icon_made.txt"
    if os.name != "nt" or done.exists():
        return
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path "
              "([Environment]::GetFolderPath('Desktop')) 'Dragora Signal Reader Bot.lnk'));"
              "$s.TargetPath=Join-Path $env:BOT_HOME 'START HERE.bat';$s.WorkingDirectory=$env:BOT_HOME;"
              "$s.IconLocation=Join-Path $env:BOT_HOME 'robot.ico';$s.WindowStyle=7;$s.Save()")
    try:
        (HERE / "robot.ico").write_bytes(base64.b64decode(ICON))
        r = subprocess.run(["powershell", "-NoProfile", "-Command", script], timeout=60,
                           env={**os.environ, "BOT_HOME": str(HERE)})
        if r.returncode == 0:
            done.touch()
            say("The robot is now on your desktop. Double-click it next time.")
    except (OSError, subprocess.SubprocessError):
        pass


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


def main():
    try:
        panel.serve()
    except OSError:
        print("The bot is already running on this computer.")
        panel.open_window()
        return
    panel.open_window()
    threading.Thread(target=desktop_icon, daemon=True).start()
    threading.Thread(target=watch_github, daemon=True).start()
    trial_until, build = 0, None
    while True:
        if not setup_flow.ready():
            say("Follow the steps in the purple window.")
            setup_flow.SETUP.begin()
            while setup_flow.SETUP.active:
                time.sleep(0.5)
        panel.RESTART.clear()
        FLAG.unlink(missing_ok=True)
        p = subprocess.Popen([sys.executable, "bot.py", "run"], cwd=HERE)
        info, restart = None, False
        while p.poll() is None:
            time.sleep(1)
            if panel.RESTART.is_set() and not info:
                panel.RESTART.clear()
                restart = True
                FLAG.touch()
            if info or not READY.exists() or time.time() < trial_until:
                continue
            try:
                info = check()
                say(f"Update found: {info['version']}. Restarting the bot...")
                FLAG.touch()
            except Exception as e:
                info = None
                say(f"Update refused, the bot keeps running as it was: {e}")
                try:
                    mark_bad(json.loads(READY.read_text(encoding="utf-8"))["build"])
                except (OSError, ValueError, KeyError):
                    pass
                shutil.rmtree(INCOMING, ignore_errors=True)
        if info:
            install(info)
            shutil.rmtree(INCOMING, ignore_errors=True)
            say(f"Updated to: {info['version']}")
            trial_until, build = time.time() + TRIAL, info.get("build")
            if {"start.py", "panel.py", "setup_flow.py"} & set(info["files"]):
                say("Part of this update is used the next time you open START HERE.")
        elif restart:
            continue
        elif p.returncode not in (0, 2) and time.time() < trial_until:
            say("The new version did not start. Going back to the old one.")
            rollback()
            mark_bad(build)
            trial_until = 0
        elif p.returncode == 0:
            return
        elif p.returncode == 2:             # something to fix, the window says what
            for _ in range(10):
                if not panel.RESTART.wait(1):
                    continue
                panel.RESTART.clear()
                break
        else:
            say("The bot stopped by itself. Starting it again in 15 seconds.")
            time.sleep(15)


ICON = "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"

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        time.sleep(1)
