@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\pythonw.exe" (echo Najpierw uruchom build\build_bin.bat & pause & exit /b 1)
start "" ".venv\Scripts\pythonw.exe" app\main.py
