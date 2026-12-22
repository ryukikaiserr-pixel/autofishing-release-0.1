@echo off
setlocal
set "EXTRA="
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
echo [2/3] Cai thu vien. Lan dau mat 1-2 phut, vui long cho, dung tat cua so nay...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt %EXTRA%
if errorlevel 1 (
  echo.
  echo Cai thu vien that bai. Kiem tra mang. Neu van loi, xoa thu muc .venv roi chay lai.
  pause
  exit /b 1
)
echo.
echo [3/3] Dang mo AutoFish 0.4. Dong cua so den nay se tat chuong trinh.
".venv\Scripts\python.exe" autofish.py
echo.
echo Chuong trinh da dung. Neu co loi, xem cac dong o tren hoac file crash.log.
pause
exit /b 0
:missing_python
echo Chua cai Python 3. Cai tai https://www.python.org/downloads/ va nho tick Add python.exe to PATH.
pause
exit /b 1
