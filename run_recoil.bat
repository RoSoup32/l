@echo off
title Siege Simple Recoil
cd /d "%~dp0"
python siege_simple_recoil.py
if %errorlevel% neq 0 (
    echo.
    echo [!] Something went wrong. Make sure Python is installed.
    echo [!] Run: pip install memprocfs pyserial
    echo.
    pause
)
