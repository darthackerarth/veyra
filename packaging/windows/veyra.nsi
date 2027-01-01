Unicode True
!include MUI2.nsh
!include x64.nsh
!include LogicLib.nsh
!include nsDialogs.nsh
Name "Veyra"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Veyra"
InstallDirRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
VIProductVersion "0.3.0.0"
VIAddVersionKey "ProductName" "Veyra"
VIAddVersionKey "CompanyName" "Arthur Moreira da Silva"
VIAddVersionKey "FileVersion" "0.3.0.0"
VIAddVersionKey "FileDescription" "Veyra Windows x64 installer"
VIAddVersionKey "LegalCopyright" "Arthur Moreira da Silva"
!define MUI_ICON "..\..\assets\veyra.ico"
!define MUI_UNICON "..\..\assets\veyra.ico"

Var Startup
Var Firewall
Var StartupBox
Var FirewallBox
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\..\LICENSE"
Page custom Integrations SaveIntegrations
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Veyra requires Windows x64."
    Abort
  ${EndIf}
  SetRegView 64
  ReadRegStr $0 HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Veyra"
  StrCpy $Startup 0
  StrCpy $Firewall 0
  ${If} $0 != ""
    StrCpy $Startup 1
  ${EndIf}
FunctionEnd

Function Integrations
  !insertmacro MUI_HEADER_TEXT "Windows integration" "Choose how Veyra runs in your Windows session."
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateCheckbox} 0 8u 100% 16u "Start Veyra in the tray when I sign in"
  Pop $StartupBox
  ${NSD_SetState} $StartupBox $Startup
  ${NSD_CreateCheckbox} 0 34u 100% 16u "Allow Veyra on private LANs in Windows Firewall"
  Pop $FirewallBox
  ${NSD_CreateLabel} 0 56u 100% 40u "Firewall authorization prompts for Windows administrator approval."
  Pop $0
  nsDialogs::Show
FunctionEnd

Function SaveIntegrations
  ${NSD_GetState} $StartupBox $Startup
  ${NSD_GetState} $FirewallBox $Firewall
FunctionEnd

Section
  ${If} ${FileExists} "$INSTDIR\Veyra.exe"
    ExecWait '"$INSTDIR\Veyra.exe" --shutdown'
    Sleep 600
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Veyra.lnk" "$INSTDIR\Veyra.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "DisplayName" "Veyra"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "DisplayVersion" "0.3.0-alpha"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "Publisher" "Arthur Moreira da Silva"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "DisplayIcon" "$INSTDIR\Veyra.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra" "NoRepair" 1
  ${If} $Startup == 1
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Veyra" '$\"$INSTDIR\Veyra.exe$\" --background'
  ${Else}
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Veyra"
  ${EndIf}
  ${If} $Firewall == 1
    ExecWait '"$INSTDIR\Veyra.exe" --add-firewall'
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetRegView 64
  ExecWait '"$INSTDIR\Veyra.exe" --shutdown'
  Sleep 600
  IfSilent keep_data
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Remove Veyra firewall rules? Windows may request administrator approval." IDNO keep_data
  ExecWait '"$INSTDIR\Veyra.exe" --remove-firewall'
  keep_data:
  Delete "$SMPROGRAMS\Veyra.lnk"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Veyra"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Veyra"
  Delete "$INSTDIR\Veyra.exe"
  Delete "$INSTDIR\veyra-daemon.exe"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\licenses"
  RMDir "$INSTDIR"
  IfSilent done
  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Remove local Veyra settings, pairing and history? Received media is kept." IDNO done
  RMDir /r "$LOCALAPPDATA\Veyra\trusted"
  Delete "$LOCALAPPDATA\Veyra\identity.dpapi"
  Delete "$LOCALAPPDATA\Veyra\receiver.lock"
  Delete "$LOCALAPPDATA\Veyra\settings.json"
  Delete "$LOCALAPPDATA\Veyra\history.sqlite3"
  Delete "$LOCALAPPDATA\Veyra\receiver.log"
  Delete "$LOCALAPPDATA\Veyra\receiver.log.1"
  Delete "$LOCALAPPDATA\Veyra\receiver.log.2"
  RMDir "$LOCALAPPDATA\Veyra"
  done:
SectionEnd
