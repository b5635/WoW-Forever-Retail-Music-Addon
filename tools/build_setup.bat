@echo off
rem Builds dist\RetailMusicSetup.exe, the wizard players run to download the music and install the
rem addon. Needs the .NET SDK (dotnet). The exe needs nothing installed: it runs on .NET Framework 4.8,
rem which is part of Windows 10 and 11. The music list inside it is setup\manifest.tsv, written by
rem tools\mapping.bat, so run that first after a mapping change.
cd /d "%~dp0.."
where dotnet >nul 2>nul || (
    echo The .NET SDK wasn't found. Install it from https://dotnet.microsoft.com/download
    goto :failed
)
if not exist "setup\manifest.tsv" (
    echo setup\manifest.tsv is missing. Run tools\mapping.bat first.
    goto :failed
)
dotnet build setup\RetailMusicSetup.csproj -c Release -nologo -v quiet || goto :failed
mkdir dist 2>nul
copy /y "setup\bin\Release\net48\RetailMusicSetup.exe" "dist\" >nul || goto :failed
echo Built dist\RetailMusicSetup.exe
if "%~1"=="" pause
exit /b 0
:failed
echo.
echo The setup wizard wasn't built: see the message above.
if "%~1"=="" pause
exit /b 1
