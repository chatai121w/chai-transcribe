@echo off
rem Starts the local model runner from the external disk. Models are kept on that disk too.
if not exist "D:\ai\ollama\app\ollama.exe" (
  echo The external disk is not connected, or the runner is missing: D:\ai\ollama\app\ollama.exe
  pause
  exit /b 1
)
set OLLAMA_MODELS=D:\ai\ollama\models
set OLLAMA_HOST=127.0.0.1:11434
"D:\ai\ollama\app\ollama.exe" serve
