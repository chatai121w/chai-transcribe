@echo off
rem Continues a paused training from the exact step where it stopped.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0scripts\night_train.py" --continue
