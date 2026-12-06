' XoProse Unified 1-Click Silent Windows Launcher
' Starts FastAPI + WebSocket (serving frontend/dist) + Native System Tray + Floating Pill HUD
' in a single windowless pythonw.exe process with zero console windows.

Option Explicit

Dim fso, shell, repoDir, backendDir, pythonExe, extraArgs, arg, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

repoDir = fso.GetParentFolderName(WScript.ScriptFullName)
backendDir = fso.BuildPath(repoDir, "backend")
pythonExe = fso.BuildPath(backendDir, ".venv\Scripts\pythonw.exe")

If Not fso.FileExists(pythonExe) Then
    pythonExe = fso.BuildPath(backendDir, ".venv\Scripts\python.exe")
End If

If Not fso.FileExists(pythonExe) Then
    MsgBox "XoProse virtual environment was not found at:" & vbCrLf & _
           fso.BuildPath(backendDir, ".venv\Scripts\pythonw.exe") & vbCrLf & vbCrLf & _
           "Please ensure the backend Python environment is installed.", _
           vbCritical, "XoProse Launcher Error"
    WScript.Quit 1
End If

extraArgs = ""
If WScript.Arguments.Count = 0 Then
    extraArgs = " --open-dashboard"
Else
    For Each arg In WScript.Arguments
        extraArgs = extraArgs & " """ & Replace(arg, """", "\""") & """"
    Next
End If

shell.CurrentDirectory = backendDir
cmd = """" & pythonExe & """ -m app.launcher" & extraArgs

' Window style 0 = SW_HIDE (zero console windows), bWaitOnReturn = False
shell.Run cmd, 0, False
