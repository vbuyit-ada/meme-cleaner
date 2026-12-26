@echo off
chcp 65001 >nul
title Meme Cleaner - 長輩圖本地 AI 自動清理工具

echo ======================================================
echo    長輩圖本地 AI 自動清理工具 (Windows 一鍵啟動器)
echo ======================================================
echo.

cd /d "%~dp0"

set "PY_CMD="

where py >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py"
    goto :FOUND_PYTHON
)

for /f "delims=" %%i in ('where python 2^>nul') do (
    echo %%i | findstr /i "WindowsApps" >nul
    if errorlevel 1 (
        set "PY_CMD=%%i"
        goto :FOUND_PYTHON
    )
)

for %%v in (313 312 311 310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe" (
        set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
        goto :FOUND_PYTHON
    )
)

echo [錯誤] 找不到 Python 環境！
echo 請先開啟 PowerShell 執行以下指令安裝 Python 3.11：
echo     winget install Python.Python.3.11
echo.
pause
exit /b 1

:FOUND_PYTHON
echo [✓] 偵測到 Python：%PY_CMD%

"%PY_CMD%" -c "import rapidocr_onnxruntime" >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] 首次執行，正在自動安裝本地 OCR 依賴套件...
    "%PY_CMD%" -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [錯誤] 套件安裝失敗，請檢查網路連線。
        pause
        exit /b 1
    )
)

echo [✓] 環境就緒，正在啟動主程式...
echo.
"%PY_CMD%" cleaner.py

echo.
pause
