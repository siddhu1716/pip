@echo off
setlocal
cd /d "%~dp0"
where pythonw.exe >nul 2>nul
if errorlevel 1 goto trylauncher
start "" pythonw.exe "%~dp0buddy.py"
exit /b
:trylauncher
where pyw.exe >nul 2>nul
if errorlevel 1 goto missing
start "" pyw.exe -3 "%~dp0buddy.py"
exit /b
:missing
echo Pip needs Python 3 with Tk. Install the standard Windows Python distribution and run this launcher again.
pause
