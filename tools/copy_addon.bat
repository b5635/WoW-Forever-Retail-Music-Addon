@echo off
rem Copies the files the addon needs in game to the folder given. Used by deploy.bat and package.bat.
rem This list is the addon: music isn't in it, as it lives in the game's sound\music folder.
cd /d "%~dp0.."
if "%~1"=="" (
    echo copy_addon.bat needs a destination folder.
    exit /b 1
)
if not exist "Data\Data.lua" (
    echo Data\Data.lua is missing. Run tools\mapping.bat first.
    exit /b 1
)
if not exist "media\silence.mp3" (
    echo media\silence.mp3 is missing. Run tools\mapping.bat first.
    exit /b 1
)
mkdir "%~1\Data" 2>nul
mkdir "%~1\media" 2>nul
copy /y "RetailMusic.toc" "%~1\" >nul || exit /b 1
rem Same TOC under WowUp Hub's WoW Forever name, so the Hub lists the release for Forever.
copy /y "RetailMusic.toc" "%~1\RetailMusic_Forever.toc" >nul || exit /b 1
copy /y "Core.lua" "%~1\" >nul || exit /b 1
copy /y "README.md" "%~1\" >nul || exit /b 1
copy /y "Data\Data.lua" "%~1\Data\" >nul || exit /b 1
copy /y "media\silence.mp3" "%~1\media\" >nul || exit /b 1
exit /b 0
