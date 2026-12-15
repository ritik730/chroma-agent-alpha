@echo off
title CHROMA-AGENT-ALPHA Service Stopper
echo ========================================================
echo  CHROMA-AGENT-ALPHA - Stopping All Services
echo ========================================================
echo.

echo [1/5] Stopping LiteLLM Proxy...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*litellm*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo [2/5] Stopping Phase 2 and 3 Sidecars...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*src.sidecar_app*' -or $_.CommandLine -like '*src.phase3_app*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo [3/5] Stopping n8n Workflow Engine...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*n8n*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo [4/5] Stopping Chromatography Pipeline Server...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*pipeline_server.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo [5/5] Stopping Antigravity Claude Proxy (if running)...
if exist "%USERPROFILE%\AppData\Roaming\npm\acc.cmd" (
    call "%USERPROFILE%\AppData\Roaming\npm\acc.cmd" stop >nul 2>&1
) else (
    call acc stop >nul 2>&1
)

echo.
echo ========================================================
echo  All services have been stopped successfully!
echo ========================================================
echo.
echo Closing this window in 5 seconds...
timeout /t 5 >nul
