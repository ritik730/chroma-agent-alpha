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
echo Skipping legacy OAuth proxy (:8080) to protect user accounts.
echo Launching LiteLLM (:4000), optional Sidecars (:8002, :8003), Pipeline Server (:8001), and n8n (:5678)...
powershell -WindowStyle Hidden -Command "$ROOT='%~dp0'.TrimEnd('\'); $P2=if($env:CHROMA_PHASE2_DIR){$env:CHROMA_PHASE2_DIR}else{Join-Path $env:USERPROFILE '.gemini\antigravity\scratch\chroma-phase2-sidecar'}; $P3=if($env:CHROMA_PHASE3_DIR){$env:CHROMA_PHASE3_DIR}else{Join-Path $env:USERPROFILE '.gemini\antigravity\scratch\chroma-phase3-sidecar'}; Start-Process -FilePath (Join-Path $ROOT 'venv\Scripts\litellm.exe') -ArgumentList ('--config \"' + (Join-Path $ROOT 'litellm_config.yaml') + '\"') -WindowStyle Hidden -WorkingDirectory $ROOT; Start-Sleep -Seconds 2; $p2py=Join-Path $P2 '.venv\Scripts\python.exe'; if (Test-Path $p2py) { $env:JEV_ENABLED='true'; Start-Process -FilePath $p2py -ArgumentList '-m uvicorn src.sidecar_app:app --host 127.0.0.1 --port 8002' -WindowStyle Hidden -WorkingDirectory $P2 }; $p3py=Join-Path $P3 '.venv\Scripts\python.exe'; if (Test-Path $p3py) { Start-Process -FilePath $p3py -ArgumentList '-m uvicorn src.phase3_app:app --host 127.0.0.1 --port 8003' -WindowStyle Hidden -WorkingDirectory $P3 }; Start-Sleep -Seconds 2; Start-Process -FilePath (Join-Path $ROOT 'venv\Scripts\python.exe') -ArgumentList ('\"' + (Join-Path $ROOT 'scripts\pipeline_server.py') + '\"') -WindowStyle Hidden -WorkingDirectory $ROOT; Start-Sleep -Seconds 2; Start-Process -FilePath 'cmd.exe' -ArgumentList '/c set NODES_EXCLUDE=[] && n8n start' -WindowStyle Hidden -WorkingDirectory $ROOT"

echo.
echo ========================================================
echo  All services triggered in the background!
echo    - LiteLLM Proxy:     http://localhost:4000
echo    - Pipeline Server:   http://localhost:8001 (Dashboard)
echo    - Phase 2 Sidecar:   http://127.0.0.1:8002 (if installed)
echo    - Phase 3 Sidecar:   http://127.0.0.1:8003 (if installed)
echo    - n8n Workflow:      http://localhost:5678
echo ========================================================
echo.
timeout /t 5 >nul
