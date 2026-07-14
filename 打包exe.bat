@echo off
chcp 65001 >nul 2>&1
echo ============================================================
echo   MamboZai Build Script
echo ============================================================
echo.

python build_exe.py

echo.
pause
