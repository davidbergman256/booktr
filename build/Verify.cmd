@echo off
setlocal
chcp 65001 >nul
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0runtime\launch.py" --self-test
set result=%errorlevel%
if %result%==0 (
    echo Kontrola BookTr proběhla v pořádku. Můžete spustit BookTr.exe.
) else (
    echo Kontrola BookTr selhala. Zkontrolujte, zda je rozbalený celý soubor ZIP.
)
if /I not "%~1"=="--no-pause" pause
exit /b %result%
