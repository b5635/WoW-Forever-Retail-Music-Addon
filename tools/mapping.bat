@echo off
rem Rebuilds the addon's data from mapping\*.csv and writes the reports in reports\.
rem Works offline, from the tables cached in mappings.
cd /d "%~dp0.."
set "PY="
for /f "delims=" %%p in ('where python 2^>nul') do if not defined PY set "PY=%%p"
if not defined PY (
    echo Python wasn't found. Install it from python.org, with "Add to PATH" ticked.
    goto :failed
)
"%PY%" tools\build_data.py || goto :failed
"%PY%" tools\mapping_report.py || goto :failed
"%PY%" tools\build_manifest.py || goto :failed
"%PY%" tools\build_site.py || goto :failed
echo.
echo Done. Open reports\summary.txt, then /reload in game.
if "%~1"=="" pause
exit /b 0
:failed
echo.
echo Something failed: see the message above. Python and ffmpeg need to be installed.
if "%~1"=="" pause
exit /b 1
