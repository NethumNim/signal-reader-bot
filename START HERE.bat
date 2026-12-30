@echo off
title Signal Reader Bot by Dragora
cd /d "%~dp0"
echo.
echo   Hello! Getting the robot ready. Please wait.
echo   The first time can take a few minutes.
echo.
rem Opened from inside a zip: only this file is here. Get the rest and keep it in a safe place.
if not exist "%~dp0start.py" (
  echo   Getting the robot from the internet...
  powershell -NoProfile -Command "$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';[Net.ServicePointManager]::SecurityProtocol='Tls12';$h=Join-Path $env:LOCALAPPDATA 'Dragora Signal Reader Bot';if(-not(Test-Path (Join-Path $h 'start.py'))){$t=Join-Path $env:TEMP 'signal-reader-bot';Remove-Item $t,($t+'.zip') -Recurse -Force -ErrorAction SilentlyContinue;Invoke-WebRequest 'https://github.com/NethumNim/signal-reader-bot/archive/refs/heads/main.zip' -OutFile ($t+'.zip') -UseBasicParsing;Expand-Archive ($t+'.zip') $t;New-Item $h -ItemType Directory -Force|Out-Null;Copy-Item (Join-Path $t 'signal-reader-bot-main\*') $h -Recurse -Force}"
  if errorlevel 1 (
    echo.
    echo   That did not work. Check your internet, then open START HERE again.
    pause
    exit
  )
  cd /d "%LocalAppData%\Dragora Signal Reader Bot"
)
call :find
if not defined PY (
  echo   Step 1 of 2: installing Python. If Windows asks, press Yes.
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
  call :find
)
if not defined PY (
  echo.
  echo   Python did not install by itself.
  echo   A web page will open. Download Python 3.13, install it, then open START HERE again.
  start "" https://www.python.org/downloads/windows/
  pause
  exit /b
)
%PY% -c "import MetaTrader5, telethon" >nul 2>nul
if errorlevel 1 (
  echo   Step 2 of 2: adding the parts the robot needs...
  %PY% -m pip install -q --disable-pip-version-check -r requirements.txt
  if errorlevel 1 (
    echo.
    echo   That did not work. Check your internet, then open START HERE again.
    pause
    exit /b
  )
)
echo   Ready! The purple window is opening.
echo   This black window closes by itself.
%PY% start.py
if errorlevel 1 pause
exit

:find
set "PY="
for %%V in (3.13 3.14 3.12) do if not defined PY (py -%%V -c "import struct,sys;sys.exit(struct.calcsize('P')!=8)" >nul 2>nul && set "PY=py -%%V")
for %%D in (Python313 Python314 Python312) do if not defined PY if exist "%LocalAppData%\Programs\Python\%%D\python.exe" set PY="%LocalAppData%\Programs\Python\%%D\python.exe"
exit /b
