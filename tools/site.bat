@echo off
rem Rebuilds site\data.js from the committed data and opens the zone map in your browser.
rem Run tools\mapping.bat first if you changed mapping\*.csv. Works offline.
cd /d "%~dp0.."
set "PY="
for /f "delims=" %%p in ('where python 2^>nul') do if not defined PY set "PY=%%p"
if not defined PY (
    echo Python wasn't found. Install it from python.org, with "Add to PATH" ticked.
    if "%~1"=="" pause
    exit /b 1
)
"%PY%" tools\build_site.py || (
    echo Something failed: see the message above.
    if "%~1"=="" pause
    exit /b 1
)
if not "%~1"=="nopen" start "" "site\index.html"
