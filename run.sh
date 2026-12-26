#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "======================================================"
echo "   長輩圖本地 AI 自動清理工具 (macOS / Linux 啟動器)"
echo "======================================================"
echo

if ! command -v python3 &> /dev/null; then
    echo "[錯誤] 找不到 python3！請先安裝 Python 3.10 或以上版本。"
    exit 1
fi

# 使用本地虛擬環境，避免 macOS / Debian/Ubuntu 系統級 pip 權限衝突
if [ ! -d ".venv" ]; then
    echo "[!] 首次執行，正在建立隔離虛擬環境 (.venv)..."
    python3 -m venv .venv
fi

source .venv/bin/activate

if ! python -c "import rapidocr_onnxruntime" &> /dev/null; then
    echo "[!] 正在安裝本地 OCR 依賴套件..."
    pip install --upgrade pip
    pip install -r requirements.txt
fi

echo "[✓] 環境就緒，正在啟動主程式..."
echo
python cleaner.py
