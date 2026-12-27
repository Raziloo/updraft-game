@echo off
rem Starts the game server on this computer and opens a public link for a friend.
cd /d "%~dp0"
py server.py online || python server.py online
pause
