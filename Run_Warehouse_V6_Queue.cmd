@echo off
setlocal
cd /d "d:\True_Crime_Documentary_Full_Package"
echo ============================================================================
echo   FORENSIC REMOTION V6 BRAIN — AUTONOMOUS WAREHOUSE QUEUE (RTX 2060 POLITE)
echo   - Stops cleanly at Pre-Render Interactive Draft (0 blind MP4 renders)
echo   - Resumes automatically from episodes\_batch_reports\warehouse_v6_progress.json
echo   - Live Dashboard: episodes\_batch_reports\Warehouse_V6_Dashboard.html
echo ============================================================================
start "ForensicV6WarehouseQueue" /BELOWNORMAL /B "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" batch-warehouse --all-unfinished --resume --continue-on-error
endlocal
