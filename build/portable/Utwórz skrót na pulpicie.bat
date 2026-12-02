@echo off
set "NWD=%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=$env:NWD; $n='Niezb'+[char]0x119+'dnik wdro'+[char]0x17C+'eniowca.lnk'; $w=New-Object -ComObject WScript.Shell; foreach($p in @([Environment]::GetFolderPath('Desktop'), $d)){ $s=$w.CreateShortcut((Join-Path $p $n)); $s.TargetPath=$d+'python\pythonw.exe'; $s.Arguments=[char]34+$d+'app\main.py'+[char]34; $s.WorkingDirectory=$d; $s.IconLocation=$d+'app\niezbednik\assets\icon.ico,0'; $s.Save() }; Write-Host 'Gotowe: skrot jest na pulpicie i w tym folderze.'"
if errorlevel 1 (echo Nie udalo sie utworzyc skrotu.) 
pause
