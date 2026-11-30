@echo off
rem Copies token-saving settings, /handoff and /log commands, and agent model limits into .claude
rem Backs up the current agents first to _claude-setup\backup
cd /d "%~dp0.."
if not exist "_claude-setup\backup" mkdir "_claude-setup\backup"
xcopy ".claude\agents" "_claude-setup\backup\agents\" /E /I /Y >nul
xcopy "_claude-setup\claude" ".claude\" /E /I /Y
echo.
echo Done. Restart Claude in VS Code.
pause
