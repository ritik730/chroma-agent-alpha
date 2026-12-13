@echo off
if exist "%~dp0.env" (
    for /f "usebackq eol=# tokens=1* delims==" %%i in ("%~dp0.env") do (
        set %%i=%%j
    )
)
title CHROMA-AGENT-ALPHA Master Service Launcher
echo ========================================================
echo  CHROMA-AGENT-ALPHA - Starting All Services (Hidden Mode)
echo ========================================================
echo.
echo Skipping Antigravity Claude Proxy (:8080) to protect Google accounts.
echo Launching LiteLLM (:4000), Phase 2 Sidecar (:8002), Phase 3 Sidecar (:8003), Pipeline Server (:8001), and n8n (:5678)...
powershell -WindowStyle Hidden -Command "Start-Process -FilePath 'C:\chroma-agent-alpha\venv\Scripts\litellm.exe' -ArgumentList '--config C:\chroma-agent-alpha\litellm_config.yaml' -WindowStyle Hidden -WorkingDirectory 'C:\chroma-agent-alpha'; Start-Sleep -Seconds 2; if (Test-Path 'C:\Users\yaduv\.gemini\antigravity\scratch\chroma-phase2-sidecar\.venv\Scripts\python.exe') { $env:JEV_ENABLED='false'; Start-Process -FilePath 'C:\Users\yaduv\.gemini\antigravity\scratch\chroma-phase2-sidecar\.venv\Scripts\python.exe' -ArgumentList '-m uvicorn src.sidecar_app:app --host 127.0.0.1 --port 8002' -WindowStyle Hidden -WorkingDirectory 'C:\Users\yaduv\.gemini\antigravity\scratch\chroma-phase2-sidecar' }; if (Test-Path 'C:\Users\yaduv\.gemini\antigravity\scratch\chroma-phase3-sidecar\.venv\Scripts\python.exe') { Start-Process -FilePath 'C:\Users\yaduv\.gemini\antigravity\scratch\chroma-phase3-sidecar\.venv\Scripts\python.exe' -ArgumentList '-m uvicorn src.phase3_app:app --host 127.0.0.1 --port 8003' -WindowStyle Hidden -WorkingDirectory 'C:\Users\yaduv\.gemini\antigravity\scratch\chroma-phase3-sidecar' }; Start-Sleep -Seconds 2; Start-Process -FilePath 'C:\chroma-agent-alpha\venv\Scripts\python.exe' -ArgumentList 'C:\chroma-agent-alpha\scripts\pipeline_server.py' -WindowStyle Hidden -WorkingDirectory 'C:\chroma-agent-alpha'; Start-Sleep -Seconds 2; Start-Process -FilePath 'cmd.exe' -ArgumentList '/c set NODES_EXCLUDE=[] && n8n start' -WindowStyle Hidden -WorkingDirectory 'C:\chroma-agent-alpha'"

echo.
echo ========================================================
echo  All services triggered in the background!
echo    - LiteLLM Proxy:     http://localhost:4000
echo    - Pipeline Server:   http://localhost:8001 (Dashboard)
echo    - Phase 2 Sidecar:   http://127.0.0.1:8002
echo    - Phase 3 Sidecar:   http://127.0.0.1:8003
echo    - n8n Workflow:      http://localhost:5678
echo ========================================================
echo.
echo Closing this window in 5 seconds...
timeout /t 5 >nul
