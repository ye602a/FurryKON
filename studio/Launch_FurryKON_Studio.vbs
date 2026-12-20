Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
bridgeExe = dir & "\bridge\Z5iiPtpBridge.exe"
If Not fso.FileExists(bridgeExe) Then
    sh.Run "powershell -NoProfile -ExecutionPolicy Bypass -File """ & dir & "\bridge\build_bridge.ps1""", 1, True
End If
sh.CurrentDirectory = dir
sh.Run "pythonw """ & dir & "\z5ii_fpw_studio.py""", 0, False
