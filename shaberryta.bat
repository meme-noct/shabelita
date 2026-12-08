@echo off
cd /d "%~dp0"
rem Internal variable for loading the .env file in this folder.
rem Users should not reference or modify it directly.
set "SHABERRYTA_BASE_ENV_PATH=%~dp0.env"
uv run shaberryta run
