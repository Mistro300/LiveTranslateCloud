@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ========================================================
echo   Building LiveTranslate Cloud (Standalone + Installer)
echo ========================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found.
    exit /b 1
)

set "APP_VERSION="
for /f "usebackq delims=" %%V in (`.venv\Scripts\python.exe -c "import version; print(version.APP_VERSION)"`) do set "APP_VERSION=%%V"
if not defined APP_VERSION set "APP_VERSION=1.0.0"
echo [INFO] Version from version.py: v%APP_VERSION%

echo [1/3] Ensuring multi-resolution app icon exists...
".venv\Scripts\python.exe" icon_gen.py
if errorlevel 1 exit /b 1

echo [2/3] Building standalone app with PyInstaller (--onedir --windowed)...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean LiveTranslateCloud.spec
if errorlevel 1 exit /b 1

echo [OK] Standalone bundle ready: dist\LiveTranslateCloud\LiveTranslateCloud.exe

set "ISCC="
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"

if defined ISCC (
    echo [3/3] Compiling Windows Installer v%APP_VERSION% with Inno Setup...
    "%ISCC%" /DMyAppVersion="%APP_VERSION%" installer.iss
    if errorlevel 1 exit /b 1
    echo [OK] Installer ready: dist\installer\LiveTranslateCloud_Setup.exe
) else (
    echo [INFO] Inno Setup (ISCC.exe) not found. Install Inno Setup 6 and run:
    echo        ISCC.exe /DMyAppVersion="%APP_VERSION%" installer.iss
)

echo ========================================================
echo   Build Complete! (v%APP_VERSION%)
echo ========================================================
exit /b 0
