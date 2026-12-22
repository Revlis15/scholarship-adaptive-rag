@echo off
setlocal
"C:\Users\admin\AppData\Local\Programs\Python\Python312\python.exe" -I -B "%~dp0bridge.py"
exit /b %errorlevel%
