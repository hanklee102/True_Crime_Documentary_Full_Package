@echo off
chcp 65001 >nul
title XOA NHAC BAN QUYEN THEO GIAY (UVR5 Kim_Vocal_2 GPU)
echo ============================================================================
echo   CONG CU XOA NHAC BAN QUYEN THEO KHUNG GIO YOUTUBE (UVR5 GPU - GIU 100%% GIONG DOC)
echo ============================================================================
echo.
set /p VIDEO_PATH="1. Keo tha file video (.mp4) vao day roi nhan Enter: "
set VIDEO_PATH=%VIDEO_PATH:"=%

echo.
echo Vi du nhap khung gio YouTube bao ban quyen:
echo   - 1 doan:    12:15-13:05
echo   - Nhieu doan: 00:10-00:45, 18:20-19:10, 01:12:00-01:13:15
set /p SEGMENTS="2. Nhap khung gio can xoa nhac (mm:ss-mm:ss): "

echo.
echo [DANG XU LY TREN GPU...]
"d:\True_Crime_Documentary_Full_Package\Remotion_Studio\.venv\Scripts\python.exe" "d:\True_Crime_Documentary_Full_Package\scripts\detect_and_remove_music_uvr5.py" --input "%VIDEO_PATH%" --remove-segments "%SEGMENTS%"

echo.
echo ============================================================================
echo   HOAN TAT! File video da sach nhac (*_NoMusic.mp4) nam cung thu muc voi file goc.
echo ============================================================================
pause
