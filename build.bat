@echo off
rem Rebuild into D:\Cortex-build (never into OneDrive), then copy exe + _internal
rem to the folder Nayan launches. Do not copy a data\ folder.
setlocal
set SRC=D:\Cortex-build\dist\Clinical Notes Library
set DST=C:\Users\ANT-PC\OneDrive\Cortex Windows

python -m PyInstaller ClinicalNotesDesktop.spec --noconfirm --distpath "D:\Cortex-build\dist" --workpath "D:\Cortex-build\build"
if errorlevel 1 (
    echo BUILD FAILED
    exit /b 1
)

if not exist "%DST%" mkdir "%DST%"
copy /Y "%SRC%\Clinical Notes Library.exe" "%DST%\Clinical Notes Library.exe" >nul
if errorlevel 1 (
    echo DEPLOY FAILED: could not copy the exe. Close the app and retry.
    exit /b 1
)
robocopy "%SRC%\_internal" "%DST%\_internal" /MIR /R:2 /W:2 /NFL /NDL /NJH /NJS /NP
if errorlevel 8 (
    echo DEPLOY FAILED: could not copy _internal
    exit /b 1
)

echo.
echo Build OK and deployed to %DST%
