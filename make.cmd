@echo off
rem Windows stand-in for the Makefile. Usage: make.cmd install ^| run ^| test ^| app ^| serve
set PY=.venv\Scripts\python.exe
if "%~1"=="install" goto install
if "%~1"=="run" goto run
if "%~1"=="test" goto test
if "%~1"=="app" goto app
if "%~1"=="serve" goto serve
echo Usage: make.cmd install ^| run ^| test ^| app ^| serve
exit /b 1
:install
python -m venv .venv || exit /b 1
%PY% -m pip install -r requirements.txt || exit /b 1
%PY% -m pre_commit install
exit /b 0
:run
%PY% -m agent.pipeline sample_data/leads.csv
exit /b %errorlevel%
:test
%PY% -m pytest --cov=agent --cov-report=term-missing --cov-fail-under=80
exit /b %errorlevel%
:app
%PY% -m streamlit run app.py
exit /b %errorlevel%
:serve
%PY% -m http.server 8765 --bind 127.0.0.1 --directory sample_sites
exit /b %errorlevel%
