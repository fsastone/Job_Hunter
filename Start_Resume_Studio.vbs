' Job Hunter Resume Studio - Silent Background Launcher
' Double-click to launch Resume Studio with ZERO terminal window.
' Automatically shuts down 6 seconds after the last Studio browser tab is closed.

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

projectDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonwExe = fso.BuildPath(projectDir, ".venv\Scripts\pythonw.exe")
pythonExe  = fso.BuildPath(projectDir, ".venv\Scripts\python.exe")
studioPy   = fso.BuildPath(projectDir, "workflow\studio.py")

If fso.FileExists(pythonwExe) Then
    runner = pythonwExe
ElseIf fso.FileExists(pythonExe) Then
    runner = pythonExe
Else
    runner = "pythonw"
End If

shell.CurrentDirectory = projectDir
cmd = Chr(34) & runner & Chr(34) & " " & Chr(34) & studioPy & Chr(34) & " --browser edge --auto-shutdown 6"
shell.Run cmd, 0, False
