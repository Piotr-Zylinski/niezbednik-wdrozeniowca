@echo off
setlocal
chcp 65001 >nul
rem ============================================================
rem  Budowa wersji BIN (folder z programem .exe, bez instalatora)
rem  Wynik: bin\NiezbednikWdrozeniowca\NiezbednikWdrozeniowca.exe
rem ============================================================
cd /d "%~dp0.."
set ROOT=%CD%

where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo [BLAD] Nie znaleziono Pythona. Zainstaluj Python 3.11+ z https://www.python.org/downloads/
  echo        i zaznacz "Add python.exe to PATH".
  pause & exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Tworze srodowisko .venv ...
  %PY% -m venv .venv || (echo [BLAD] venv & pause & exit /b 1)
)
set VPY=%ROOT%\.venv\Scripts\python.exe

echo Instaluje zaleznosci ...
"%VPY%" -m pip install --upgrade pip >nul
"%VPY%" -m pip install -r requirements.txt pyinstaller pytest || (echo [BLAD] pip & pause & exit /b 1)

echo Uruchamiam testy ...
"%VPY%" -m pytest -q tests || (echo [BLAD] Testy nie przeszly - przerywam budowe. & pause & exit /b 1)

echo Buduje program ...
"%VPY%" -m PyInstaller --noconfirm --clean --windowed ^
  --name NiezbednikWdrozeniowca ^
  --icon "%ROOT%\build\icon.ico" ^
  --paths "%ROOT%\app" ^
  --add-data "%ROOT%\app\niezbednik\assets;niezbednik\assets" ^
  --collect-all python_calamine ^
  --distpath "%ROOT%\bin" --workpath "%ROOT%\build\tmp" --specpath "%ROOT%\build\tmp" ^
  "%ROOT%\app\main.py" || (echo [BLAD] PyInstaller & pause & exit /b 1)

echo.
echo GOTOWE: %ROOT%\bin\NiezbednikWdrozeniowca\NiezbednikWdrozeniowca.exe
if "%1"=="" pause
endlocal
