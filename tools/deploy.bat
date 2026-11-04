@echo off
rem Installs the addon into the game, at RM_ADDON_DIR in .env. Overwrites the addon's own
rem files and deletes nothing. Settings live in the game's WTF folder, so they aren't touched.
cd /d "%~dp0.."
set "RM_ADDON_DIR="
if not exist ".env" (
    echo .env is missing. Copy .env.example to .env and set the paths.
    goto :failed
)
for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do if /i "%%a"=="RM_ADDON_DIR" set "RM_ADDON_DIR=%%~b"
if not defined RM_ADDON_DIR (
    echo RM_ADDON_DIR isn't set in .env.
    goto :failed
)
call tools\copy_addon.bat "%RM_ADDON_DIR%" || goto :failed
echo Installed to %RM_ADDON_DIR%
echo /reload in game to load it. A brand new addon needs a full game restart.
if "%~1"=="" pause
exit /b 0
:failed
echo.
echo Nothing was installed, or the copy didn't finish: see the message above.
echo Under Program Files, Windows may need this run as administrator.
if "%~1"=="" pause
exit /b 1
