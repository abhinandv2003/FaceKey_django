@echo off
title FaceKey - Caretaker Launcher

:: ============================================================
::  CONFIGURE THIS LINE for your machine:
::  Set PROJECT_PATH to wherever the FacialGuesture folder is.
:: ============================================================
set PROJECT_PATH=C:\Users\Abhinand\Desktop\Main_Project\FacialGuesture

echo Starting FaceKey Client App...
echo Project: %PROJECT_PATH%
echo.

cd /d "%PROJECT_PATH%\ClientApp"
call "%PROJECT_PATH%\venv\Scripts\activate.bat"
python caretaker_launcher.py

pause
