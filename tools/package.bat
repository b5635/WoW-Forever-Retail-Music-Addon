@echo off
rem Builds dist\RetailMusic-<version>.zip, ready to unzip into Interface\AddOns or upload to
rem CurseForge. The version comes from RetailMusic.toc. Music isn't included.
cd /d "%~dp0.."
set "VERSION="
for /f "tokens=2 delims=:" %%v in ('findstr /b /c:"## Version:" RetailMusic.toc') do set "VERSION=%%v"
if not defined VERSION (
    echo No "## Version:" line in RetailMusic.toc.
    goto :failed
)
set "VERSION=%VERSION: =%"
set "ZIP=RetailMusic-%VERSION%.zip"
if exist "dist\RetailMusic" rmdir /s /q "dist\RetailMusic"
if exist "dist\%ZIP%" del /q "dist\%ZIP%"
mkdir "dist\RetailMusic" 2>nul
call tools\copy_addon.bat "dist\RetailMusic" || goto :failed
rem Windows' own tar, by full path: others on PATH may not write zips. The addon's folder must be the zip's top level.
"%SystemRoot%\System32\tar.exe" -a -c -f "dist\%ZIP%" -C dist RetailMusic || goto :failed
rmdir /s /q "dist\RetailMusic"
echo Built dist\%ZIP%
if "%~1"=="" pause
exit /b 0
:failed
echo.
echo The package wasn't built: see the message above.
if "%~1"=="" pause
exit /b 1
