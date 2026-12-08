@echo off
cd /d "%~dp0"
rem Internal variable pointing to this folder (for .env and bundled assistants).
rem Users should not reference or modify it directly.
set "SHABERRYTA_BASE_DIR=%~dp0"
uv run shaberryta run
