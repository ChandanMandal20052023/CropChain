@echo off
setlocal
cd /d "%~dp0"

echo Applying database migrations...
py manage.py migrate
if errorlevel 1 goto :failed

echo Seeding local dashboard personas...
py manage.py seed_personas
if errorlevel 1 goto :failed

echo Starting CropChain API at http://127.0.0.1:8000
echo Keep this window open while using login and signup.
echo Press Ctrl+C to stop the API.
py manage.py runserver 127.0.0.1:8000
exit /b %errorlevel%

:failed
echo.
echo Backend startup failed. Install dependencies with:
echo py -m pip install -r requirements.txt
pause
exit /b 1
