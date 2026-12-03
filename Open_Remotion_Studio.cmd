@echo off
setlocal
chcp 65001 >nul
set "COMP_ID=%~1"
if "%COMP_ID%"=="" set "COMP_ID=ForensicFiles-S13E01"

echo ============================================================================
echo   REMOTION STUDIO 4.0.539 - FORENSIC FILES LIVE NLE (CAPCUT V4 4-LAYER)
echo ============================================================================
echo [1/2] Dang khoi dong Remotion Studio (:3000) ^& Media Streamer (:3123)...

pushd "%~dp0Remotion_Studio"
call npm run studio:daemon
node -e "import('./core_editor.mjs').then((m)=>m.controlStudioAndApi({action:'status'})).then((s)=>{if(!s.restApiRunning){return m.controlStudioAndApi({action:'restart_api'});}})" 2>nul
popd

set "STUDIO_URL=http://localhost:3000/%COMP_ID%"
echo [2/2] Dang mo cua so ung dung Remotion Studio: %STUDIO_URL%

if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" --app=%STUDIO_URL%
    goto :eof
)
if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" --app=%STUDIO_URL%
    goto :eof
)
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
    start "" "%ProgramFiles%\Google\Chrome\Application\chrome.exe" --app=%STUDIO_URL%
    goto :eof
)
start "" "%STUDIO_URL%"
