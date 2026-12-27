@echo off
rem Starts the game server for this computer and its own network only.
cd /d "%~dp0"
py server.py || python server.py
pause
