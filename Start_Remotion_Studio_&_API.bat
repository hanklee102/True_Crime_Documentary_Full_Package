@echo off
chcp 65001 >nul
title Forensic Files - Remotion Studio ^& Antigravity 2.0 API
set "PATH=C:\Program Files\nodejs;%PATH%"
cd /d "%~dp0Remotion_Studio"

echo ============================================================================
echo   FORENSIC FILES - REMOTION VIDEO STUDIO ^& ANTIGRAVITY 2.0 REST API
echo ============================================================================
echo   - Remotion Live Studio UI : http://localhost:3000
echo   - Remotion REST HTTP API  : http://127.0.0.1:3123/api/health
echo ============================================================================

start "Remotion REST API (Port 3123)" /min "C:\Program Files\nodejs\node.exe" api_server.mjs
start "" "http://localhost:3000"
"C:\Program Files\nodejs\node.exe" "node_modules\@remotion\cli\remotion-cli.js" studio src/index.ts --port 3000
