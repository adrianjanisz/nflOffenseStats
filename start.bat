@echo off
rem Starts the app locally: the API (port 8000) and the website (port 5173), each in its own window.
rem To stop the app, close both windows.
cd /d "%~dp0"
start "NFL backend" cmd /k backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
start "NFL frontend" cmd /k npm --prefix frontend run dev
timeout /t 5 /nobreak >nul
start "" http://localhost:5173
