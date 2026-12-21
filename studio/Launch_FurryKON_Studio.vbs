Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
bridgeExe = dir & "\bridge\Z5iiPtpBridge.exe"
needsBuild = Not fso.FileExists(bridgeExe) Or Not fso.FileExists(dir & "\bridge\Interop.PortableDeviceApiLib.dll") Or Not fso.FileExists(dir & "\bridge\Interop.PortableDeviceTypesLib.dll")
If Not needsBuild Then needsBuild = fso.GetFile(dir & "\bridge\Z5iiPtpBridge.cs").DateLastModified > fso.GetFile(bridgeExe).DateLastModified
If needsBuild Then
    rc = sh.Run("powershell -NoProfile -ExecutionPolicy Bypass -File """ & dir & "\bridge\build_bridge.ps1""", 1, True)
    If rc <> 0 Or Not fso.FileExists(bridgeExe) Then
        MsgBox "Z5iiPtpBridge build failed (exit " & rc & ").", 16, "FurryKON"
        WScript.Quit 1
    End If
End If
sh.CurrentDirectory = dir
sh.Run "pythonw """ & dir & "\z5ii_fpw_studio.py""", 0, False
