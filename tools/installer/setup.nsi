Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
!include MUI2.nsh
!define APP "Dragora Signal Reader Bot"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DragoraSignalReaderBot"
Name "${APP}"
OutFile "Signal Reader Bot Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\${APP}"
BrandingText "Powered by Dragora LK"
VIProductVersion "${VER}.0.0"
VIAddVersionKey ProductName "${APP}"
VIAddVersionKey FileDescription "${APP} Setup"
VIAddVersionKey CompanyName "Dragora LK"
VIAddVersionKey LegalCopyright "Dragora LK"
VIAddVersionKey FileVersion "${VER}"
VIAddVersionKey ProductVersion "${VER}"
!define MUI_ICON robot.ico
!define MUI_UNICON robot.ico
!define MUI_WELCOMEFINISHPAGE_BITMAP side.bmp
!define MUI_UNWELCOMEFINISHPAGE_BITMAP side.bmp
!define MUI_WELCOMEFINISHPAGE_BITMAP_STRETCH FitControl
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP head.bmp
!define MUI_HEADERIMAGE_UNBITMAP head.bmp
!define MUI_HEADERIMAGE_BITMAP_STRETCH FitControl
!define MUI_WELCOMEPAGE_TITLE "Hi! I am your trading robot"
!define MUI_WELCOMEPAGE_TEXT "I read signals from a Telegram channel you choose and copy them to your XM MT5 app. We start with practice money.$\r$\n$\r$\nPress Install. It takes about a minute.$\r$\n$\r$\nTrading is risky. You can lose all the money you trade with. I only copy signals and do not know if they are good."
!define MUI_PAGE_CUSTOMFUNCTION_SHOW InstallButton
!insertmacro MUI_PAGE_WELCOME
!define MUI_INSTFILESPAGE_FINISHHEADER_TEXT "Ready"
!define MUI_INSTFILESPAGE_FINISHHEADER_SUBTEXT "The robot is on your computer."
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "I am ready!"
!define MUI_FINISHPAGE_TEXT "You can find me on your desktop and in the Start menu.$\r$\n$\r$\nI will show you each step with pictures, and I update myself."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Open the robot now"
!define MUI_FINISHPAGE_RUN_FUNCTION Open
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE English

Function InstallButton
  GetDlgItem $0 $HWNDPARENT 1
  SendMessage $0 ${WM_SETTEXT} 0 "STR:Install"
FunctionEnd
Function Open
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\runtime\pythonw.exe" "$INSTDIR\start.py"'
FunctionEnd

Section
  SetDetailsPrint textonly
  DetailPrint "Getting ready..."
  InitPluginsDir
  File "/oname=$PLUGINSDIR\prepare.ps1" prepare.ps1
  nsExec::Exec 'powershell -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\prepare.ps1" -New "$INSTDIR"'
  Pop $0
  DetailPrint "Putting the robot on your computer..."
  SetDetailsPrint none
  RMDir /r "$INSTDIR\runtime"
  SetOutPath "$INSTDIR"
  File /r "stage\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\start.py"' "$INSTDIR\robot.ico"
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\runtime\pythonw.exe" '"$INSTDIR\start.py"' "$INSTDIR\robot.ico"
  WriteRegStr HKCU "${KEY}" DisplayName "${APP}"
  WriteRegStr HKCU "${KEY}" DisplayIcon "$INSTDIR\robot.ico"
  WriteRegStr HKCU "${KEY}" DisplayVersion "${VER}"
  WriteRegStr HKCU "${KEY}" Publisher "Dragora LK"
  WriteRegStr HKCU "${KEY}" URLInfoAbout "https://www.dragora.lk/tradebot"
  WriteRegStr HKCU "${KEY}" UninstallString '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" QuietUninstallString '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" NoModify 1
  WriteRegDWORD HKCU "${KEY}" NoRepair 1
  WriteRegDWORD HKCU "${KEY}" EstimatedSize ${KB}
SectionEnd

Section Uninstall
  InitPluginsDir
  File "/oname=$PLUGINSDIR\prepare.ps1" prepare.ps1
  nsExec::Exec 'powershell -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\prepare.ps1" -New "$INSTDIR" -StopOnly'
  Pop $0
  Delete "$DESKTOP\${APP}.lnk"
  Delete "$SMPROGRAMS\${APP}.lnk"
  DeleteRegKey HKCU "${KEY}"
  ; Only our own fixed folder: the person cannot pick another one
  StrCmp "$INSTDIR" "$LOCALAPPDATA\${APP}" 0 +2
  RMDir /r "$INSTDIR"
SectionEnd
