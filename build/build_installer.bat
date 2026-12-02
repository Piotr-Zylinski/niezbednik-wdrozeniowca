@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "..\bin\NiezbednikWdrozeniowca\NiezbednikWdrozeniowca.exe" (echo Najpierw zbuduj wersje BIN: build_bin.bat & pause & exit /b 1)
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (echo Nie znaleziono Inno Setup 6. Pobierz: https://jrsoftware.org/isdl.php & pause & exit /b 1)
%ISCC% installer.iss || (echo [BLAD] Inno Setup & pause & exit /b 1)
echo GOTOWE: folder instalator\
pause
