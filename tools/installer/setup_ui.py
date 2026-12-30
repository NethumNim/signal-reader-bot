"""The installer window. Runs from a temporary folder, shows setup.html, and puts the app in its own folder."""
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent          # <temp>\\...\\ui
BASE = HERE.parent
APP = "Signal Reader Bot by Dragora"
FOLDER = "Dragora Signal Reader Bot"            # never changes, so updates and older copies are found
HOME = Path(os.environ.get("LOCALAPPDATA", BASE)) / FOLDER
TOKEN = secrets.token_urlsafe(24)
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
S = {"step": "welcome", "done": 0.0, "error": "", "seen": time.time()}


def run(*args, **env):
    return subprocess.run(args, timeout=120, creationflags=QUIET, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, env={**os.environ, **env}).returncode


def files():
    return [(p, p.relative_to(BASE / "app")) for p in (BASE / "app").rglob("*") if p.is_file()] + \
           [(p, p.relative_to(BASE)) for p in (BASE / "runtime").rglob("*") if p.is_file()]


def shortcuts():
    script = ("$ErrorActionPreference='Stop';$w=New-Object -ComObject WScript.Shell;"
              "foreach($d in 'Desktop','Programs'){$s=$w.CreateShortcut((Join-Path ([Environment]::GetFolderPath($d)) ($env:B_NAME+'.lnk')));"
              "$s.TargetPath=Join-Path $env:B_HOME 'runtime\\pythonw.exe';$s.Arguments='\"'+(Join-Path $env:B_HOME 'start.py')+'\"';"
              "$s.WorkingDirectory=$env:B_HOME;$s.IconLocation=Join-Path $env:B_HOME 'robot3d.ico';$s.Save();"
              "Remove-Item (Join-Path ([Environment]::GetFolderPath($d)) ($env:B_OLD+'.lnk')) -ErrorAction SilentlyContinue}")
    if run("powershell", "-NoProfile", "-Command", script, B_NAME=APP, B_OLD=FOLDER, B_HOME=str(HOME)):
        raise OSError("the desktop icon could not be made")
    (HOME / "icon_made_3.txt").touch()


def register(version, size):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\DragoraSignalReaderBot") as k:
        for name, value in dict(DisplayName=APP, DisplayIcon=str(HOME / "robot3d.ico"), DisplayVersion=version, Publisher="Dragora LK",
                                URLInfoAbout="https://www.dragora.lk/tradebot", InstallLocation=str(HOME),
                                UninstallString=f'"{HOME / "Uninstall.exe"}"', QuietUninstallString=f'"{HOME / "Uninstall.exe"}" /S').items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name, value in dict(NoModify=1, NoRepair=1, EstimatedSize=size // 1024).items():
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


def install():
    try:
        S.update(step="installing", done=0.0, error="")
        for _ in range(600):                    # the Setup file is still unpacking the last parts
            if (BASE / "ready").exists():
                break
            time.sleep(0.2)
        else:
            raise OSError("the Setup file did not finish unpacking")
        run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "prepare.ps1"), "-New", str(HOME))
        S["done"] = 0.08
        shutil.rmtree(HOME / "runtime", ignore_errors=True)
        todo = files()
        total, copied, began = sum(p.stat().st_size + 20000 for p, _ in todo), 0, time.time()
        for src, name in todo:
            (HOME / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, HOME / name)
            copied += src.stat().st_size + 20000
            S["done"] = 0.08 + 0.84 * copied / total
        shortcuts()
        S["done"] = 0.96
        if os.name == "nt":
            register(json.loads((HOME / "release.json").read_text(encoding="utf-8"))["label"], sum(p.stat().st_size for p, _ in todo))
        time.sleep(max(0, 1.2 - (time.time() - began)))
        S.update(step="ready", done=1.0)
    except Exception as e:
        S.update(step="problem", error=str(e)[:200])


def open_robot():
    """Starts the app without a second window: this window turns into the app."""
    exe = HOME / "runtime" / "pythonw.exe"
    subprocess.Popen([str(exe), str(HOME / "start.py")], cwd=HOME, env={**os.environ, "BOT_AGAIN": "1"}, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


class Page(BaseHTTPRequestHandler):
    def send(self, body, kind="application/json"):
        self.send_response(200)
        for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", "X-Frame-Options": "DENY"}.items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(body)

    def mine(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.mine():
            return self.send_error(403)
        if self.path == "/":
            return self.send((HERE / "setup.html").read_bytes().replace(b"__TOKEN__", TOKEN.encode()), "text/html; charset=utf-8")
        if self.path == "/state":
            S["seen"] = time.time()
            return self.send(json.dumps({k: S[k] for k in ("step", "done", "error")}).encode())
        self.send_error(404)

    def do_POST(self):
        if not self.mine() or not secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN):
            return self.send_error(403)
        if self.path == "/install" and S["step"] in ("welcome", "problem"):
            S["step"] = "installing"
            threading.Thread(target=install, daemon=True).start()
        elif self.path == "/open" and S["step"] == "ready":
            S["step"] = "opened"
            open_robot()
        self.send(b"{}")

    def log_message(self, *a):
        pass


def window(url):
    for root in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(root, "")) / "Microsoft/Edge/Application/msedge.exe"
        if os.environ.get(root) and edge.exists():
            return subprocess.Popen([str(edge), f"--app={url}", "--window-size=960,640"])
    webbrowser.open(url)


def clean_up():
    """The temporary folder removes itself with the installed copy of Python."""
    exe = HOME / "runtime" / "pythonw.exe"
    if exe.exists() and BASE.name.startswith("DragoraSetup"):
        subprocess.Popen([str(exe), "-c", "import shutil,sys,time\nfor i in range(20):\n time.sleep(3); shutil.rmtree(sys.argv[1], ignore_errors=True)", str(BASE)],
                         cwd=HOME, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0), close_fds=True)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if "--no-window" in sys.argv:
        print(server.server_port, flush=True)
    else:
        window(f"http://127.0.0.1:{server.server_port}/")
    while S["step"] == "installing" or time.time() - S["seen"] < (25 if S["step"] == "opened" else 90):
        time.sleep(1)                           # ends by itself soon after the window is closed
    clean_up()
