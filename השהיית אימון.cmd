@echo off
rem Pauses the running training: saves the exact step and frees the graphics card.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0scripts\night_train.py" --pause
