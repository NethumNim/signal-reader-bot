; A silent helper: it unpacks to a temporary folder and starts the real installer window (setup_ui.py + setup.html).
Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
SilentInstall silent
SilentUnInstall silent
!include FileFunc.nsh
!include WordFunc.nsh
!insertmacro un.GetParameters
!insertmacro un.WordFind
!define APP "Signal Reader Bot by Dragora"
!define FOLDER "Dragora Signal Reader Bot"
Name "${APP}"
OutFile "Signal Reader Bot Setup.exe"
RequestExecutionLevel user
Icon robot.ico
UninstallIcon robot.ico
VIProductVersion "${VER}.0.0"
VIAddVersionKey ProductName "${APP}"
VIAddVersionKey FileDescription "${APP} Setup"
VIAddVersionKey CompanyName "Dragora LK"
VIAddVersionKey LegalCopyright "Dragora LK"
VIAddVersionKey FileVersion "${VER}"
VIAddVersionKey ProductVersion "${VER}"
Var B

Section
  SetOverwrite on
  System::Call 'kernel32::GetTickCount()i.r1'
  StrCpy $B "$TEMP\DragoraSetup-$1"
  ; First only what the window needs, so it opens quickly. The rest unpacks behind it.
  SetOutPath "$B\runtime"
  File /r /x site-packages "stage\runtime\*.*"
  SetOutPath "$B\ui"
  File setup_ui.py setup.html prepare.ps1
  Exec '"$B\runtime\pythonw.exe" "$B\ui\setup_ui.py"'
  SetOutPath "$B\runtime\Lib\site-packages"
  File /r "stage\runtime\Lib\site-packages\*.*"
  SetOutPath "$B\app"
  File /r /x runtime "stage\*.*"
  WriteUninstaller "$B\app\Uninstall.exe"
  FileOpen $0 "$B\ready" w
  FileClose $0
  SetOutPath "$TEMP"
SectionEnd

Section Uninstall
  ${un.GetParameters} $0
  ${un.WordFind} " $0" "/S" "E+1{" $1
  IfErrors 0 go
  MessageBox MB_YESNO|MB_ICONQUESTION "Remove ${APP} from this computer?$\r$\n$\r$\nYour settings and Telegram login here are deleted too. Open trades stay in MT5." IDYES go
  Quit
go:
  InitPluginsDir
  File "/oname=$PLUGINSDIR\prepare.ps1" prepare.ps1
  nsExec::Exec 'powershell -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\prepare.ps1" -New "$LOCALAPPDATA\${FOLDER}" -StopOnly'
  Pop $0
  Delete "$DESKTOP\${APP}.lnk"
  Delete "$DESKTOP\${FOLDER}.lnk"
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$SMPROGRAMS\${FOLDER}.lnk"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DragoraSignalReaderBot"
  SetOutPath "$TEMP"
  RMDir /r "$LOCALAPPDATA\${FOLDER}"
SectionEnd
