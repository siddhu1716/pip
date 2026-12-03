@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python.exe -m venv .venv
    ) else (
        py.exe -3 -m venv .venv
    )
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements-desktop.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" pip_speech.py
if errorlevel 1 echo Pip can use the installed Windows voices. Run setup again to retry the optional Sprout voice.
".venv\Scripts\python.exe" scripts\setup_wake.py
if errorlevel 1 echo The optional keyword model could not be installed. Pip can use Windows speech. Run setup again to retry.
call "Start Pip.cmd"
".venv\Scripts\python.exe" scripts\setup_local.py --start
if errorlevel 1 echo Pip is available for desktop requests. Choose Install or start local AI in Pip to retry local answers.
exit /b
:failed
echo Pip setup could not finish. See the error above, then run setup again.
pause
exit /b 1
