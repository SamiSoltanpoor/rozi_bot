@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem رزی باید با پایتون 3.12 اجرا شود، چون بسته pygame برای نسخه 3.14 ویندوز بیلد آماده ندارد.
set "PY312=%LocalAppData%\Programs\Python\Python312\python.exe"

if exist "%PY312%" (
    "%PY312%" main.py %*
) else (
    py -3.12 main.py %*
)

if errorlevel 1 pause
