@echo off
rem Rebuild the packaged app into dist\Clinical Notes Library.
rem WARNING: PyInstaller wipes that folder on every build - never keep your
rem data folder inside dist. The shipped portable folder is the safe place.
python -m PyInstaller ClinicalNotesDesktop.spec --noconfirm
if errorlevel 1 (
    echo BUILD FAILED
    exit /b 1
)
echo.
echo Build OK: dist\Clinical Notes Library
echo Copy exe + _internal into your portable folder (keep its data\ as-is).
