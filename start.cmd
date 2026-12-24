@echo off
if exist "%~dp0.env" (
    for /f "usebackq eol=# tokens=1* delims==" %%i in ("%~dp0.env") do (
        set %%i=%%j
    )
)
title CHROMA-AGENT-ALPHA v5
echo ========================================
echo  CHROMA-AGENT-ALPHA // LOCAL STACK
echo ========================================
echo.
echo [1/3] Starting LiteLLM proxy on port 4000...
set "LITELLM_CONFIG=%~dp0litellm_config.yaml"
start "LiteLLM Proxy" /d "%~dp0" "%~dp0venv\Scripts\litellm.exe" --config "%LITELLM_CONFIG%"
timeout /t 4 /nobreak >nul

echo [2/3] Starting Pipeline Server on port 8001...
start "Pipeline Server" "%~dp0venv\Scripts\python.exe" "%~dp0scripts\pipeline_server.py"
timeout /t 3 /nobreak >nul

echo [3/3] Wiring optional local CLI routing to LiteLLM...
if not defined ANTHROPIC_BASE_URL set ANTHROPIC_BASE_URL=http://localhost:4000
if not defined LITELLM_API_KEY set LITELLM_API_KEY=sk-litellm-local
set ANTHROPIC_API_KEY=%LITELLM_API_KEY%
set ANTHROPIC_AUTH_TOKEN=
set CLAUDE_CODE_AUTO_COMPACT_WINDOW=40000
if not defined ENABLE_CLAUDE_PROXY set ENABLE_CLAUDE_PROXY=false
echo.
echo ========================================
echo  STACK READY:
echo    T1 = openrouter/meta/muse-ember-1.1:free
echo    T2 = openrouter/nvidia/nemotron-3.5-super-vl:free
echo    T3 = openrouter/nvidia/nemotron-3-ultra-550b-a55b:free
echo    Pipeline Server: http://localhost:8001
echo    Pipeline Docs:   http://localhost:8001/docs
echo    n8n workflow:    n8n\chroma_workflow.json
echo ========================================
echo.
claude --model claude-t2
