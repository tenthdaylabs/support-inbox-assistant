@echo off
rem Start the support inbox assistant: creates .venv on first run, installs it, starts the app.
rem   run.bat            demo on the invented sample shop
rem   run.bat my-shop    your workspace (make one with: .venv\Scripts\support-inbox init my-shop)
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
.venv\Scripts\python -m pip install --quiet --upgrade pip
.venv\Scripts\python -m pip install --quiet -e .
if "%~1"=="" (
  .venv\Scripts\support-inbox demo
) else (
  .venv\Scripts\support-inbox serve "%~1"
)
