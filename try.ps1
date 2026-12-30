New-Item out -ItemType Directory -Force | Out-Null
Start-Transcript out/log.txt | Out-Null
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
function Shot($n){ $b=[Windows.Forms.Screen]::PrimaryScreen.Bounds; $i=New-Object Drawing.Bitmap $b.Width,$b.Height; $g=[Drawing.Graphics]::FromImage($i); $g.CopyFromScreen(0,0,0,0,$i.Size); $i.Save("$PWD\out\$n.png") }
$app=Join-Path $env:LOCALAPPDATA 'Dragora Signal Reader Bot'; $ws=New-Object -ComObject WScript.Shell
$p=Start-Process ./setup.exe -PassThru; Start-Sleep 5; Shot 1-welcome
$ws.AppActivate($p.Id) | Out-Null; $ws.SendKeys('{ENTER}'); Start-Sleep 4; Shot 2-installing
for($i=0;$i -lt 90 -and -not (Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Dragora Signal Reader Bot.lnk'));$i++){Start-Sleep 1}
"installed after $i s"; Start-Sleep 4; Shot 3-finish
$ws.AppActivate($p.Id) | Out-Null; $ws.SendKeys('{ENTER}'); Start-Sleep 20; Shot 4-app
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" | % { $_.CommandLine }
try { (Invoke-WebRequest http://127.0.0.1:8765/state -UseBasicParsing).Content } catch { "state: $_" }
"--- robot.log"; Get-Content (Join-Path $app 'robot.log')
"--- parts"; & "$app\runtime\python.exe" -c "import MetaTrader5,telethon,numpy;print(MetaTrader5.__version__,telethon.__version__,numpy.__version__)"
& "$app\runtime\python.exe" "$app\selftest.py"
$l=$ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Dragora Signal Reader Bot.lnk')); "link: $($l.TargetPath) | $($l.Arguments) | $($l.IconLocation)"
"--- older copy moves in"
Get-Process pythonw -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep 1
$old="$env:USERPROFILE\Documents\old bot"; Copy-Item $app $old -Recurse; Set-Content "$old\telegram.ini" "[telegram]`napi_id = 1"; Remove-Item "$app\telegram.ini" -ErrorAction SilentlyContinue
$l.WorkingDirectory=$old; $l.Save(); Start-Process "$old\runtime\pythonw.exe" -ArgumentList "`"$old\start.py`""; Start-Sleep 5
Start-Process ./setup.exe -ArgumentList '/S' -Wait
"moved login: $(Test-Path "$app\telegram.ini"); old still running: $(@(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | ? {$_.CommandLine -like '*old bot*'}).Count)"
"--- uninstall"; Start-Process "$app\Uninstall.exe" -ArgumentList '/S' -Wait; Start-Sleep 8; "folder left: $(Test-Path $app); icon left: $(Test-Path (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Dragora Signal Reader Bot.lnk'))"
Stop-Transcript | Out-Null
