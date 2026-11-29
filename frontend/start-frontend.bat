@echo off
setlocal
cd /d "%~dp0"

echo Starting CropChain frontend at http://localhost:8080
echo Keep this window open while using the site.
echo After the server starts, open http://127.0.0.1:8080 in your browser.
echo Press Ctrl+C to stop the server.
py -m http.server 8080

if errorlevel 1 (
  echo.
  echo Could not start the server with "py". Try: python -m http.server 8080
  pause
)
