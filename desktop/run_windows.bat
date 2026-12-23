@echo off
rem Run Sherlock Desktop straight from a checkout (no build step needed).
cd /d "%~dp0.."
python -m desktop.sherlock_desktop %*
