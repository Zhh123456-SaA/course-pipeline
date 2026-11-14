@echo off
setlocal
python "%~dp0scripts\course_lab.py" open
if errorlevel 1 pause
