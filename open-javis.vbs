' ============================================
'  ThinkOS - open like an app (what the Desktop and Start menu shortcuts run)
'
'  ThinkOS already running: only opens the window. Not running: starts it hidden through
'  start-javis.vbs /open, which waits for the server and then opens the window.
'
'  Why not point the shortcut straight at start-javis.vbs: that script ALWAYS stops the old
'  instance first, so clicking the icon a second time would restart the server and kill every
'  job running in the background. Same rule as "ThinkOS.bat", minus the black console window.
'
'  ASCII only: wscript reads this file with the ANSI codepage.
' ============================================
Option Explicit
Dim fso, sh, root, port, url
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)

port = sh.ExpandEnvironmentStrings("%JAVIS_PORT%")
If port = "%JAVIS_PORT%" Or port = "" Then port = "7787"
url = "http://127.0.0.1:" & port

If ServerUp() Then
  OpenWindow
Else
  sh.Run "wscript.exe //nologo """ & root & "\start-javis.vbs"" /open", 0, False
End If

' thinkos-server answers /healthz from its first moment, /health only once Python is ready behind it. Starting
' ThinkOS again in between would end the one that is starting.
Function ServerUp()
  ServerUp = Answers("/healthz")
  If Not ServerUp Then ServerUp = Answers("/health")
End Function

Sub WaitReady()
  Dim i
  For i = 1 To 45
    If Answers("/health") Then Exit Sub
    WScript.Sleep 1000
  Next
End Sub

Function Answers(path)
  Dim http
  Answers = False
  On Error Resume Next
  Set http = CreateObject("MSXML2.ServerXMLHTTP.6.0")
  http.setTimeouts 2000, 2000, 2000, 2000
  http.Open "GET", url & path, False
  http.Send
  If Err.Number = 0 Then
    If http.Status = 200 Then Answers = True
  End If
  Err.Clear
  On Error GoTo 0
End Function

Sub OpenWindow()
  WaitReady
  ' App window (no address bar, own taskbar entry): Edge ships with every Windows 10/11,
  ' then Chrome, then whatever the default browser is.
  Dim cands, c
  cands = Array(sh.ExpandEnvironmentStrings("%ProgramFiles(x86)%") & "\Microsoft\Edge\Application\msedge.exe", _
                sh.ExpandEnvironmentStrings("%ProgramFiles%") & "\Microsoft\Edge\Application\msedge.exe", _
                sh.ExpandEnvironmentStrings("%ProgramFiles%") & "\Google\Chrome\Application\chrome.exe", _
                sh.ExpandEnvironmentStrings("%LocalAppData%") & "\Google\Chrome\Application\chrome.exe")
  For Each c In cands
    If fso.FileExists(c) Then
      sh.Run """" & c & """ --app=" & url, 1, False
      Exit Sub
    End If
  Next
  sh.Run url, 1, False
End Sub
