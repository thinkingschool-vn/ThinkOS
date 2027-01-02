' Opens ThinkOS for shortcuts made before 2027. New ones run server\open_app.py themselves, which does the work.
Set files = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = files.GetParentFolderName(WScript.ScriptFullName)
shell.Run ".venv\Scripts\pythonw.exe server\open_app.py"
