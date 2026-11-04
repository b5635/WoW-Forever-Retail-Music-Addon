@echo off
rem Opens the music tester: plays the addon's music by zone and subzone, outside the game.
cd /d "%~dp0.."
set "PY="
for /f "delims=" %%p in ('where python 2^>nul') do if not defined PY set "PY=%%p"
if not defined PY (
    echo Python wasn't found. Install it from python.org, with "Add to PATH" ticked.
    pause
    exit /b 1
)
"%PY%" tools\music_tester.py
if errorlevel 1 pause
