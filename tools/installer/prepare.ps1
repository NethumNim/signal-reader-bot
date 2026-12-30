# Runs once inside the installer. Turns off a running robot politely and brings over an older copy's settings and Telegram login.
param([string]$New, [switch]$StopOnly)
$ErrorActionPreference = 'SilentlyContinue'
$folders = @($New)
if (-not $StopOnly) {
  $desk = [Environment]::GetFolderPath('Desktop')
  $link = 'Signal Reader Bot by Dragora.lnk', 'Dragora Signal Reader Bot.lnk' | ForEach-Object { Join-Path $desk $_ } | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($link) {
    $old = (New-Object -ComObject WScript.Shell).CreateShortcut($link).WorkingDirectory
    if ($old -and $old.TrimEnd('\') -ne $New.TrimEnd('\') -and (Test-Path (Join-Path $old 'start.py')) -and (Test-Path (Join-Path $old 'signal_parser.py'))) { $folders += $old }
  }
}
function Robots($f) {
  $all = @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'")
  $main = @($all | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($f) })
  $ids = @($main | ForEach-Object { $_.ProcessId })
  $main + @($all | Where-Object { $ids -contains $_.ParentProcessId })
}
foreach ($f in $folders) {
  if (@(Robots $f).Count -eq 0) { continue }
  New-Item (Join-Path $f 'stop.flag') -ItemType File -Force | Out-Null    # it finishes the message it is on, then stops
  for ($i = 0; $i -lt 25 -and @(Robots $f).Count -gt 0; $i++) { Start-Sleep 1 }
  Robots $f | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  Remove-Item (Join-Path $f 'stop.flag') -Force
}
if ($folders.Count -gt 1 -and -not (Test-Path (Join-Path $New 'telegram.ini'))) {
  New-Item $New -ItemType Directory -Force | Out-Null
  foreach ($n in 'telegram.ini', 'telegram.session', 'settings.ini', 'bot.db', 'messages.csv') {
    $p = Join-Path $folders[1] $n
    if (Test-Path $p) { Copy-Item $p $New -Force }
  }
}
exit 0
