' Dipanggil Task Scheduler: menjalankan backup.ps1 tanpa memunculkan jendela.
' Kode keluarnya diteruskan, jadi kegagalan terlihat di kolom Last Run Result.
' Pakai: wscript.exe backup_terjadwal.vbs Full   atau   wscript.exe backup_terjadwal.vbs Binlog
folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
perintah = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\backup.ps1"" -Mode " & WScript.Arguments(0)
WScript.Quit CreateObject("WScript.Shell").Run(perintah, 0, True)
