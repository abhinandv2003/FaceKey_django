@echo off
title FaceKey - Django Server

:: ============================================================
::  CONFIGURE THIS LINE for your machine:
::  Set PROJECT_PATH to wherever the FacialGuesture folder is.
:: ============================================================
set PROJECT_PATH=C:\Users\Abhinand\Desktop\Main_Project\FacialGuesture

echo Starting FaceKey Django Server...
echo Project: %PROJECT_PATH%
echo.

cd /d "%PROJECT_PATH%"
call venv\Scripts\activate.bat
python manage.py runserver 0.0.0.0:8000

pause
