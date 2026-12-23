@echo off
rem Run d2d from this folder without activating the virtual environment: .\d2d build bme280
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" -m d2d %*
) else (
  echo No .venv found. Set it up once with:
  echo   py -3.11 -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -e .
  exit /b 1
)
