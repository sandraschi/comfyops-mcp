; Stop the app and its backend before install/uninstall: the backend keeps
; resources\comfyops-mcp-backend.exe locked, and Tauri only checks the main binary.
!macro KillComfyopsProcesses
  DetailPrint "Stopping ComfyOps and its backend..."
  nsExec::Exec 'taskkill /F /IM comfyops-mcp-backend.exe /T'
  Pop $0
  nsExec::Exec 'taskkill /F /IM comfyops-mcp-native.exe /T'
  Pop $0
  !if "${INSTALLMODE}" == "currentUser"
    nsis_tauri_utils::KillProcessCurrentUser "comfyops-mcp-backend.exe"
    Pop $0
    nsis_tauri_utils::KillProcessCurrentUser "comfyops-mcp-native.exe"
    Pop $0
  !else
    nsis_tauri_utils::KillProcess "comfyops-mcp-backend.exe"
    Pop $0
    nsis_tauri_utils::KillProcess "comfyops-mcp-native.exe"
    Pop $0
  !endif
  Sleep 2000
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro KillComfyopsProcesses
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro KillComfyopsProcesses
!macroend
