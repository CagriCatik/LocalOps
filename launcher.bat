@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Virtual environment not found at .venv\
    echo Set it up first:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    echo.
    exit /b 1
)

rem Load .env if present (simple KEY=VALUE per line, # for comments) -- this
rem is the launcher-level convenience mentioned in README.md/.env.example;
rem the Python code itself only ever reads real environment variables.
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        set "_line=%%A"
        if not "!_line:~0,1!"=="#" if not "!_line!"=="" (
            set "%%A=%%B"
        )
    )
)

set "PYTHON=.venv\Scripts\python.exe"

rem These two are ONLY for this script's own curl health-checks below -- they
rem deliberately do NOT set the real API_BASE_URL/OLLAMA_HOST environment
rem variables. If we set those here, they'd already "exist" by the time
rem config_loader.py runs inside Python, and its os.environ.setdefault(...)
rem calls would then never apply config.yaml's values -- real env vars always
rem win, so leaving them unset here is what lets config.yaml's settings
rem actually take effect.
set "_API_CHECK_URL=%API_BASE_URL%"
if "%_API_CHECK_URL%"=="" set "_API_CHECK_URL=http://127.0.0.1:8000"
set "_OLLAMA_CHECK_HOST=%OLLAMA_HOST%"
if "%_OLLAMA_CHECK_HOST%"=="" set "_OLLAMA_CHECK_HOST=http://localhost:11434"

echo Checking for a running LocalOps API at %_API_CHECK_URL% ...
curl -s -o nul --max-time 2 "%_API_CHECK_URL%/summary"
if errorlevel 1 (
    echo Starting LocalOps API in a new window...
    rem "python -m adapters.inbound.http.main" does exactly what "uvicorn
    rem adapters.inbound.http.main:app --port 8000" does, but it runs through
    rem that module's own __main__ guard first -- which is what picks up
    rem config.yaml (see config_loader.py).
    start "LocalOps API" /D "%~dp0" cmd /k ""%PYTHON%" -m adapters.inbound.http.main"
    timeout /t 2 /nobreak >nul
) else (
    echo API already running.
)

echo Checking Ollama at %_OLLAMA_CHECK_HOST% ...
curl -s -o nul --max-time 2 "%_OLLAMA_CHECK_HOST%/api/tags"
if errorlevel 1 (
    echo WARNING: Ollama not reachable at %_OLLAMA_CHECK_HOST%.
    echo Start it with: ollama serve
    echo LocalOps will report this clearly if you try to chat before it's running.
)

echo.
if "%~1"=="" (
    echo Launching LocalOps TUI...
    "%PYTHON%" -m agent.tui
) else (
    echo Running LocalOps agent: %*
    "%PYTHON%" -m agent.cli %*
)

endlocal
