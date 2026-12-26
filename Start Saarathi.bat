@echo off
rem Double-click this on Windows to start Saarathi. The page opens by itself when it is ready.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 run.py) || (python run.py)
pause
