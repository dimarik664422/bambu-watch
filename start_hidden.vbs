' Запуск Bambu-вотчера совершенно без окон.
' Двойной клик по этому файлу — скрипт работает в фоне, ничего не мигает.
Option Explicit
Dim fso, sh, dir, rc
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")

dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir

On Error Resume Next
' 1) pythonw.exe — интерпретатор без консоли (обычная установка с python.org)
rc = sh.Run("pythonw.exe """ & dir & "\bambu_watch.py""", 0, False)
If Err.Number <> 0 Then
    Err.Clear
    ' 2) запасной вариант: python.exe, но окно скрыто (0)
    rc = sh.Run("python """ & dir & "\bambu_watch.py""", 0, False)
End If
If Err.Number <> 0 Then
    MsgBox "Не нашёл Python. Запустите install.bat заново.", 48, "Bambu Watch"
End If
On Error Goto 0
