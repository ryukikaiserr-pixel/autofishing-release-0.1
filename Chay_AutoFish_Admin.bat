@echo off
setlocal
cd /d "%~dp0"
title AutoFish 0.4 (Admin)
net session >nul 2>&1
if %errorlevel% == 0 (
  call "%~dp0Chay_AutoFish.bat"
  exit /b
)
echo Dang xin quyen Administrator de AutoFish dieu khien duoc Roblox neu Roblox chay admin...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~dp0Chay_AutoFish.bat' -Verb RunAs"
if errorlevel 1 (
  echo Khong the mo ban chay admin. Hay mo PowerShell as administrator roi chay Chay_AutoFish.bat.
  pause
  exit /b 1
)
