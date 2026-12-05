@echo off
setlocal
set "FREQUENCY_PYTHON=%USERPROFILE%\miniforge3\envs\mfa\python.exe"
"%FREQUENCY_PYTHON%" -B -X utf8 "%~dp0python\open_three_corpus_frequency.py"
if errorlevel 1 pause
