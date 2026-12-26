# Local AI Meme Cleaner (跨平台全機長輩圖本地 AI 自動清理工具)

![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![OCR Engine](https://img.shields.io/badge/OCR-RapidOCR%20%2B%20ONNXRuntime-00A98F)
![Privacy](https://img.shields.io/badge/Privacy-100%25%20Local-success)
![License](https://img.shields.io/github/license/vbuyit-ada/meme-cleaner)

A **100% local, offline, cross-platform** (Windows / macOS / Linux) automation tool designed to clean up accumulated greeting images ("長輩圖" / memes / holiday cards) across your entire Android Gallery via **ADB + RapidOCR**.

一個 **100% 本地離線運行** 的跨平台（Windows / macOS / Linux）自動化工具，專為清理 Android 手機相簿（包含 WhatsApp、WeChat、Telegram、LINE、Download 等全機 Gallery 目錄）中大量囤積的「長輩圖 / 問候圖 / 節日祝福圖」而設計。

---

## ✨ 核心特色 (Key Features)

* **全手機 Gallery 媒體庫掃描 (Full-Gallery MediaStore Scan)**：透過 ADB 直接查詢 Android `MediaStore` 系統資料庫，自動覆蓋全機所有相簿（不再侷限於單一通訊軟體資料夾），並支援一鍵選擇「排除相機自拍 (`DCIM/Camera`)」或「100% 無死角全掃描」。
* **100% 隱私安全・純本地離線 (100% Offline & Private)**：所有圖片文字辨識均在個人電腦 CPU/ONNX 本地完成，絕不將任何私人照片上傳至雲端。
* **跨平台一鍵啟動 (Cross-Platform One-Click Launchers)**：
  * Windows：雙擊 `run.bat` 自動偵測 Python、安裝依賴並啟動。
  * macOS / Linux：執行 `./run.sh` 自動建立隔離虛擬環境（`.venv`）、安裝依賴並啟動。
* **零配置自動安裝 ADB (Zero-Config Auto ADB Setup)**：自動偵測本機或系統環境變數中的 `adb`；若未安裝，自動從 Google 官方下載並配置對應作業系統的 `platform-tools`。
* **低負載並行 OCR (Multi-Process OCR)**：採用 `RapidOCR` 輕量級引擎，依 CPU 數量使用約一半的工作程序，最多 4 個，兼顧辨識速度與電腦負載。
* **獨立關鍵字庫 (`keywords.txt`)**：內建日常問候、佛語禪意，以及大陸、香港、台灣常見傳統與現代節日關鍵字，支援隨時自訂修改。
* **人機協作防誤刪與自毀清理 (Human-in-the-Loop & Auto Cleanup)**：篩選完成後自動彈出審核資料夾，確認無誤後才執行雙端高速同步刪除並刷新媒體庫索引（不留破圖），結束後自動徹底銷毀所有本地暫存目錄。

---

## 📁 專案結構 (Project Structure)

```text
meme-cleaner/
├── run.bat             # Windows 一鍵啟動批次檔
├── run.sh              # macOS / Linux 一鍵啟動腳本
├── cleaner.py          # 跨平台主程式（全機 MediaStore 掃描、自動 ADB、多進程 OCR、同步刪除）
├── keywords.txt        # 獨立關鍵字庫（日常問候、佛語、中港台節日、英文祝福）
├── requirements.txt    # Python 依賴清單
├── LICENSE             # MIT 授權條款
├── .gitignore          # Git 忽略清單
└── README.md           # 專案說明文件
```

---

## 🚀 快速開始 (Quick Start)

### 1. 準備工作 (Prerequisites)
* **電腦端**：Windows 10/11、macOS 或 Linux，已安裝 Python 3.10 或以上版本。
* **手機端**：Android 手機已開啟「開發人員選項 > **USB 偵錯 (USB Debugging)**」，並透過 USB 傳輸線連接電腦（首次連接請在手機螢幕點擊「允許 USB 偵錯」）。
  若同時連接多台裝置，程式會要求輸入要清理的裝置序號。
  若啟動時尚未偵測到手機，程式會提示檢查連線；重新連接並授權後輸入 `r` 重試，或輸入 `q` 結束。

### 2. 下載專案 (Clone Repository)
```bash
git clone https://github.com/vbuyit-ada/meme-cleaner.git
cd meme-cleaner
```

### 3. 一鍵啟動 (Run)

* **Windows 用戶**：
  直接雙擊資料夾內的 **`run.bat`** 即可自動完成環境檢查與啟動。

* **macOS / Linux 用戶**：
  在終端機執行：
  ```bash
  chmod +x run.sh
  ./run.sh
  ```

---

## 🛠️ 工作流程說明 (How It Works)

1. **選擇掃描範圍 (Select Scope)**：
   * `模式 1（預設推薦）`：掃描全手機相簿，自動排除相機自拍目錄（`DCIM/Camera`）與系統快取，速度快且精準。
   * `模式 2`：包含相機在內的全機 100% 無死角掃描。
2. **讀取媒體庫與拉取 (`Pull`)**：透過 ADB 讀取手機 `MediaStore` 索引並統計各資料夾分佈，安全拉取圖片至系統暫存區（自動以序號前綴防同名覆蓋），並顯示拉取進度條。
3. **本地 AI 掃描 (`OCR`)**：依 CPU 數量使用約一半的工作程序（最多 4 個）並行辨識圖片文字，比對 `keywords.txt` 中的祝福與節日詞彙；顯示掃描進度，辨識失敗的圖片會列出錯誤，不會被當成命中。
4. **人工覆核 (`Review`)**：自動開啟 `REVIEW_TO_DELETE` 資料夾（建議切換為「大圖示」檢視）。若發現誤抓的正常照片，只需將其**移出或從該資料夾刪除**即可保留。
5. **雙端刪除與自毀清理 (`Clean`)**：在終端機輸入 `y` 確認後，程式會先確認原選取裝置仍連線，並在刪除每個檔案前再次檢查。若 ADB 中斷，請依提示重新連接並解鎖手機、確認 USB 偵錯已開啟，若出現授權提示請按「允許」，再輸入 `r` 重試；也可輸入 `q` 取消剩餘刪除。單一檔案刪除失敗時可輸入 `r` 重試、`s` 略過或 `q` 取消。程式會逐一刪除手機端對應檔案並移除 MediaStore 索引、顯示錯誤項目，最後自動移除電腦上的暫存資料夾並顯示本次總耗時。

## 🔄 系統架構與運作流程 (Architecture & Workflow)

```mermaid
flowchart TD
    A["📱 Android 手機 USB 連線"] --> B{"偵測 ADB 與裝置"}
    B -- 未安裝 ADB --> B1["自動下載官方 Platform-Tools"] --> B
    B -- 多台裝置 --> B2["輸入指定裝置序號"] --> C
    B -- 單台裝置 --> C["選擇掃描範圍"]

    C --> C1["模式 1：全機相簿（排除 DCIM/Camera）"]
    C --> C2["模式 2：全機 100% 無死角掃描"]
    C1 --> D["查詢 Android MediaStore 索引"]
    C2 --> D

    D --> E["ADB Pull 拉取圖片至本地暫存區"]
    E --> F["最多 4 個工作程序進行 RapidOCR 本地辨識<br/>比對 keywords.txt 關鍵字"]

    F -- 命中關鍵字 --> G["移入 REVIEW_TO_DELETE 審核資料夾"]
    F -- 未命中 --> H["不列入審核；手機原圖保持不動"]
    G --> I{"掃描完成後有命中圖片？"}
    H --> I

    I -- 否 --> Z["🧹 刪除本地暫存資料夾"]
    I -- 是 --> J["👀 開啟資料夾供人工覆核"]
    J --> K{"終端機輸入 y 確認刪除？"}

    K -- 否 --> Z
    K -- 是 --> L["檢查原選取裝置並逐一刪除手機原圖、更新 MediaStore"]
    L -- 全部處理完成 --> Z
    L -- 刪除失敗 --> M["提示選擇：[r] 重試 / [s] 略過 / [q] 取消"]
    M -- r --> L
    M -- s --> N["略過此檔，繼續下一檔"]
    N --> L
    M -- q --> Z

    style A fill:#e1f5fe,stroke:#0288d1
    style F fill:#e8f5e9,stroke:#388e3c
    style J fill:#fff3e0,stroke:#f57c00
    style L fill:#ffebee,stroke:#d32f2f
    style Z fill:#f3e5f5,stroke:#7b1fa2
```


## 🧪 開發者測試 (Developer Tests)

在專案目錄執行：

```bash
python -m unittest discover -v
```

---

## 📝 自訂關鍵字 (Customizing Keywords)

直接編輯 **`keywords.txt`** 即可新增或移除過濾詞（每行一個關鍵字，以 `#` 開頭為註解，自動忽略大小寫）：

```text
# 新增自訂關鍵字
早安
中秋節
Merry Christmas
```
