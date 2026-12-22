@echo off
setlocal
set "EXTRA=pyinstaller"
cd /d "%~dp0"
title AutoFish 0.4
if not exist "autofish.py" (
  echo Khong thay file autofish.py.
  echo Hay GIAI NEN thu muc zip truoc bang Extract all, khong chay trong file zip.
  pause
  exit /b 1
)
set "PY_CMD="
where py >nul 2>nul
if errorlevel 1 goto :no_python
py -3.12 -c "import sys" >nul 2>nul
if errorlevel 1 goto :try_py3
set "PY_CMD=py -3.12"
goto :have_py
:try_py3
py -3 -c "import sys" >nul 2>nul
if errorlevel 1 goto :no_python
set "PY_CMD=py -3"
goto :have_py
:no_python
where python >nul 2>nul
if errorlevel 1 goto :missing_python
set "PY_CMD=python"
:have_py
echo Dung Python:
%PY_CMD% --version
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo [1/3] Tao moi truong rieng...
  %PY_CMD% -m venv .venv
  if errorlevel 1 (
    echo Tao moi truong that bai.
    pause
    exit /b 1
  )
)
echo.
echo [2/3] Cai thu vien va PyInstaller. Lan dau mat 1-2 phut...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt %EXTRA%
if errorlevel 1 (
  echo Cai thu vien that bai. Kiem tra mang.
  pause
  exit /b 1
)
echo.
echo [3/3] Dang tao AutoFish.exe, mat khoang 1-2 phut...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name AutoFish --add-data "config.json;." autofish.py
if errorlevel 1 (
  echo Tao exe that bai.
  pause
  exit /b 1
)
copy /y "dist\AutoFish.exe" "AutoFish.exe" >nul
echo.
echo XONG! Mo file AutoFish.exe trong thu muc nay.
pause
exit /b 0
:missing_python
echo Chua cai Python 3. Cai tai https://www.python.org/downloads/ va nho tick Add python.exe to PATH.
pause
exit /b 1
