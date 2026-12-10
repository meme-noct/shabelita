@echo off
cd /d "%~dp0"
rem Internal variable pointing to this folder (for .env and bundled assistants).
rem Users should not reference or modify it directly.
set "SHABELITA_BASE_DIR=%~dp0"

rem Install CPython to avoid path redirection issues in the Microsoft Store version of Python
uv python install

uv run shabelita run
