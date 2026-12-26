import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path, PurePosixPath
from rapidocr_onnxruntime import RapidOCR

# ================= 系統配置 =================
SCRIPT_DIR = Path(__file__).resolve().parent
KEYWORDS_FILE = SCRIPT_DIR / "keywords.txt"
LOCAL_ADB_DIR = SCRIPT_DIR / "platform-tools"

# Google 官方各平台 Platform-Tools 下載網址（僅在找不到本機 ADB 時使用）
ADB_DOWNLOAD_URLS = {
    "win32": "https://dl.google.com/android/repository/platform-tools-latest-windows.zip",
    "darwin": "https://dl.google.com/android/repository/platform-tools-latest-darwin.zip",
    "linux": "https://dl.google.com/android/repository/platform-tools-latest-linux.zip",
}

IS_WINDOWS = sys.platform == "win32"
ADB_BIN_NAME = "adb.exe" if IS_WINDOWS else "adb"

# 常見的本機 ADB 預設路徑
COMMON_ADB_PATHS = [
    LOCAL_ADB_DIR / ADB_BIN_NAME,
    Path(r"C:\app\scrcpy\adb.exe"),
    Path(r"C:\platform-tools\adb.exe"),
    Path.home() / "Library/Android/sdk/platform-tools/adb",
    Path.home() / "Android/Sdk/platform-tools/adb",
    Path("/usr/local/bin/adb"),
    Path("/opt/homebrew/bin/adb"),
]

# 備用：若部分舊機型限制查詢 MediaStore，則退回掃描這些常見資料夾
FALLBACK_DIRS = [
    "/sdcard/DCIM",
    "/sdcard/Pictures",
    "/sdcard/Download",
    "/sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images",
    "/sdcard/WhatsApp/Media/WhatsApp Images",
    "/sdcard/Pictures/WeiXin",
]

# 系統快取與垃圾目錄排除清單（避免掃描到縮圖或 App 介面素材）
EXCLUDE_PATH_KEYWORDS = [
    "/.thumbnails/",
    "/Android/data/",
    "/Android/obb/",
    "/.cache/",
    "/cache/",
]

IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_OCR_WORKERS = 4
ADB_PULL_BATCH_SIZE = 50
ADB_DELETE_BATCH_SIZE = 25
# ===========================================


def load_keywords(filepath: Path) -> list[str]:
    if not filepath.exists():
        raise FileNotFoundError(f"找不到關鍵字檔案：{filepath}，請確認該檔案與 cleaner.py 在同一目錄。")
    keywords = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                keywords.append(line.lower())
    if not keywords:
        raise ValueError("keywords.txt 內沒有任何有效關鍵字！")
    return keywords


def ensure_adb() -> str:
    """跨平台自動尋找本機 ADB；若不存在則自動下載對應作業系統的 Google 官方 Platform-Tools。"""
    sys_adb = shutil.which("adb")
    if sys_adb:
        return sys_adb

    for path in COMMON_ADB_PATHS:
        if path.exists():
            return str(path)

    platform_key = "linux" if sys.platform.startswith("linux") else sys.platform
    download_url = ADB_DOWNLOAD_URLS.get(platform_key)
    if not download_url:
        raise RuntimeError(f"不支援自動下載 ADB 的作業系統：{sys.platform}，請手動安裝 android-tools-adb。")

    print(f"[!] 本機未偵測到 ADB 工具，正在自動下載適用於 {platform_key} 的 Android Platform-Tools...")
    zip_path = SCRIPT_DIR / "platform-tools.zip"
    try:
        urllib.request.urlretrieve(download_url, zip_path)
        print("[✓] 下載完成，正在解壓縮...")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(SCRIPT_DIR)

        adb_exe = LOCAL_ADB_DIR / ADB_BIN_NAME
        if not adb_exe.exists():
            raise RuntimeError(f"解壓縮後仍找不到 {ADB_BIN_NAME}。")

        if not IS_WINDOWS:
            adb_exe.chmod(adb_exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        print(f"[✓] ADB 已自動安裝至：{adb_exe}")
        return str(adb_exe)
    finally:
        if zip_path.exists():
            zip_path.unlink()


def run_adb(
    adb: str,
    args: list[str],
    input_text: str | None = None,
    device_id: str | None = None,
) -> subprocess.CompletedProcess:
    command = [adb]
    if device_id:
        command.extend(["-s", device_id])
    return subprocess.run(
        command + args,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )


def get_connected_devices(adb: str) -> list[str]:
    res = run_adb(adb, ["devices"])
    if res.returncode != 0:
        error = res.stderr.strip() or f"adb devices exited with status {res.returncode}"
        raise RuntimeError(f"無法列出 ADB 裝置：{error}")
    return [
        parts[0]
        for line in res.stdout.splitlines()
        if len(parts := line.split()) >= 2 and parts[1] == "device"
    ]


def check_device(adb: str) -> str | None:
    run_adb(adb, ["start-server"])
    devices = get_connected_devices(adb)
    while not devices:
        print("\n[!] ADB 尚未偵測到已連線且已授權的 Android 手機。")
        print("請確認 USB 資料線已連接、手機已解鎖並開啟 USB 偵錯；若手機出現授權提示，請按「允許」。")
        while True:
            choice = input("完成後輸入 r 重新偵測；輸入 q 結束程式：").strip().lower()
            if choice == "r":
                run_adb(adb, ["start-server"])
                devices = get_connected_devices(adb)
                break
            if choice == "q":
                print("已取消，程式未進行掃描或刪除。")
                return None
            print("輸入無效，請輸入 r 或 q。")
    if len(devices) == 1:
        return devices[0]

    print("偵測到多台 Android 裝置：")
    for device in devices:
        print(f"  - {device}")
    while True:
        selected = input("請輸入要清理的裝置序號：").strip()
        if selected in devices:
            return selected
        print("序號不在清單中，請重新輸入。")


def device_is_connected(adb: str, device_id: str) -> bool:
    return device_id in get_connected_devices(adb)


def wait_for_device(adb: str, device_id: str) -> bool:
    while not device_is_connected(adb, device_id):
        print(f"\n[!] ADB 目前未偵測到裝置「{device_id}」。")
        print("請重新連接手機、解鎖手機並確認已開啟 USB 偵錯；若手機出現授權提示，請按「允許」。")
        choice = input("完成後輸入 r 重新檢查；輸入 q 取消尚未執行的刪除：").strip().lower()
        if choice == "q":
            return False
        if choice != "r":
            print("輸入無效，請輸入 r 或 q。")
    return True


def get_all_gallery_images(adb: str, device_id: str, exclude_camera: bool = True) -> list[str]:
    """透過 Android MediaStore 資料庫取得全手機所有相簿圖片的真實路徑。"""
    res = run_adb(adb, [
        "shell", "content", "query",
        "--uri", "content://media/external/images/media",
        "--projection", "_data"
    ], device_id=device_id)

    image_paths = []
    if res.returncode == 0 and "_data=" in res.stdout:
        for line in res.stdout.splitlines():
            if "_data=" not in line:
                continue
            path = line.split("_data=", 1)[1].strip()
            if not path:
                continue
            ext = PurePosixPath(path).suffix.lower()
            if ext not in IMAGE_EXTS:
                continue
            if any(ex in path for ex in EXCLUDE_PATH_KEYWORDS):
                continue
            if exclude_camera and ("/DCIM/Camera/" in path):
                continue
            image_paths.append(path)

    # 若部分機型限制 content query，退回使用 find 指令掃描主要儲存目錄
    if not image_paths:
        print("[!] MediaStore 查詢受限，切換為儲存目錄深度搜尋模式...")
        for base_dir in FALLBACK_DIRS:
            if exclude_camera and base_dir == "/sdcard/DCIM":
                continue
            find_res = run_adb(adb, ["shell", f'find "{base_dir}" -type f 2>/dev/null'], device_id=device_id)
            for line in find_res.stdout.splitlines():
                path = line.strip()
                if PurePosixPath(path).suffix.lower() in IMAGE_EXTS and not any(ex in path for ex in EXCLUDE_PATH_KEYWORDS):
                    image_paths.append(path)

    return sorted(set(image_paths))


_ocr_engine = None
_keywords_cache = []


def init_worker(keywords: list[str]):
    global _ocr_engine, _keywords_cache
    _ocr_engine = RapidOCR()
    _keywords_cache = keywords


def get_ocr_worker_count(cpu_count: int | None = None) -> int:
    available_cpus = cpu_count if cpu_count is not None else (os.cpu_count() or 1)
    return max(1, min(MAX_OCR_WORKERS, available_cpus // 2))


def scan_single_image(fpath: Path) -> tuple[Path, bool, str, str | None]:
    try:
        result, _ = _ocr_engine(str(fpath))
        if result:
            text = "".join(line[1].lower() for line in result)
            for kw in _keywords_cache:
                if kw in text:
                    return fpath, True, f"[{kw}] {text[:30]}", None
    except Exception as exc:
        return fpath, False, "", f"{type(exc).__name__}: {exc}"
    return fpath, False, "", None


def shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def format_progress(label: str, current: int, total: int, width: int = 24) -> str:
    if total <= 0 or not 0 <= current <= total:
        raise ValueError("Progress values must satisfy 0 <= current <= total and total > 0.")
    filled = width * current // total
    percent = current * 100 // total
    count_width = len(str(total))
    bar = "#" * filled + "-" * (width - filled)
    return f"{label} [{bar}] {current:>{count_width}}/{total} {percent:3}%"


def show_progress(label: str, current: int, total: int):
    sys.stdout.write(f"\r\x1b[2K{format_progress(label, current, total)}")
    sys.stdout.flush()


def pull_phone_images(
    adb: str,
    device_id: str,
    phone_images: list[str],
    pull_dir: Path,
) -> tuple[dict[str, str], list[tuple[str, str]]]:
    paths_by_parent: dict[str, list[tuple[int, str]]] = {}
    for index, phone_path in enumerate(phone_images, 1):
        parent = str(PurePosixPath(phone_path).parent)
        paths_by_parent.setdefault(parent, []).append((index, phone_path))

    file_origin_map = {}
    pull_errors = []
    processed_count = 0
    batch_number = 0

    for entries in paths_by_parent.values():
        for offset in range(0, len(entries), ADB_PULL_BATCH_SIZE):
            batch = entries[offset:offset + ADB_PULL_BATCH_SIZE]
            batch_number += 1
            staging_dir = pull_dir / f".adb_pull_batch_{batch_number:05d}"
            staging_dir.mkdir()
            remote_paths = [phone_path for _, phone_path in batch]
            batch_result = run_adb(
                adb,
                ["pull", *remote_paths, str(staging_dir)],
                device_id=device_id,
            )

            for index, phone_path in batch:
                path_obj = PurePosixPath(phone_path)
                unique_name = f"{index:05d}_{path_obj.parent.name}__{path_obj.name}"
                local_file = pull_dir / unique_name
                staged_file = staging_dir / path_obj.name

                if batch_result.returncode == 0 and staged_file.is_file():
                    shutil.move(str(staged_file), str(local_file))
                    file_origin_map[unique_name] = phone_path
                else:
                    res = run_adb(adb, ["pull", phone_path, str(local_file)], device_id=device_id)
                    if res.returncode == 0 and local_file.is_file():
                        file_origin_map[unique_name] = phone_path
                    else:
                        if local_file.exists():
                            local_file.unlink()
                        error = res.stderr.strip() or res.stdout.strip()
                        if not error:
                            if res.returncode != 0:
                                error = f"adb pull exited with status {res.returncode}"
                            else:
                                error = "adb pull did not create the expected local file"
                        pull_errors.append((phone_path, error))

                processed_count += 1
                show_progress("[2/4] Pull", processed_count, len(phone_images))

            shutil.rmtree(staging_dir, ignore_errors=True)

    return file_origin_map, pull_errors


def format_elapsed_time(seconds: float) -> str:
    total_seconds = max(0, int(seconds))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def delete_phone_image(adb: str, device_id: str, phone_path: str) -> tuple[bool, str | None]:
    if not phone_path.startswith("/"):
        return False, f"拒絕刪除非絕對 Android 路徑：{phone_path}"

    media_store_where = "_data='" + phone_path.replace("'", "''") + "'"
    media_store_command = (
        "content delete --uri "
        + shell_quote("content://media/external/images/media")
        + " --where "
        + shell_quote(media_store_where)
    )
    media_store_res = run_adb(adb, ["shell", media_store_command], device_id=device_id)

    remove_command = "rm -f " + shell_quote(phone_path)
    remove_res = run_adb(adb, ["shell", remove_command], device_id=device_id)
    if remove_res.returncode != 0:
        error = remove_res.stderr.strip() or f"rm exited with status {remove_res.returncode}"
        if media_store_res.returncode != 0:
            error += "; MediaStore: " + (media_store_res.stderr.strip() or f"exit {media_store_res.returncode}")
        return False, error

    if media_store_res.returncode != 0:
        error = media_store_res.stderr.strip() or f"content delete exited with status {media_store_res.returncode}"
        return True, f"檔案已刪除，但 MediaStore 更新失敗：{error}"
    return True, None


def delete_phone_image_batch(
    adb: str,
    device_id: str,
    phone_paths: list[str],
) -> tuple[bool, str | None]:
    if not phone_paths:
        return True, None
    if any(not phone_path.startswith("/") for phone_path in phone_paths):
        return False, "拒絕批次刪除非絕對 Android 路徑。"

    media_store_paths = ", ".join(
        "'" + phone_path.replace("'", "''") + "'"
        for phone_path in phone_paths
    )
    media_store_where = f"_data IN ({media_store_paths})"
    media_store_command = (
        "content delete --uri "
        + shell_quote("content://media/external/images/media")
        + " --where "
        + shell_quote(media_store_where)
    )
    media_store_res = run_adb(adb, ["shell", media_store_command], device_id=device_id)

    remove_command = "rm -f " + " ".join(shell_quote(phone_path) for phone_path in phone_paths)
    remove_res = run_adb(adb, ["shell", remove_command], device_id=device_id)
    if remove_res.returncode == 0 and media_store_res.returncode == 0:
        return True, None

    errors = []
    if remove_res.returncode != 0:
        errors.append(remove_res.stderr.strip() or f"rm exited with status {remove_res.returncode}")
    if media_store_res.returncode != 0:
        errors.append(
            media_store_res.stderr.strip()
            or f"content delete exited with status {media_store_res.returncode}"
        )
    return False, "; ".join(errors)


def delete_phone_images(
    adb: str,
    device_id: str,
    phone_paths: list[str],
) -> tuple[int, list[tuple[str, str]], bool]:
    deleted_count = 0
    delete_errors = []
    processed_count = 0

    for offset in range(0, len(phone_paths), ADB_DELETE_BATCH_SIZE):
        batch = phone_paths[offset:offset + ADB_DELETE_BATCH_SIZE]
        if not wait_for_device(adb, device_id):
            print("[!] 已取消剩餘刪除作業。")
            return deleted_count, delete_errors, True

        batch_deleted, batch_error = delete_phone_image_batch(adb, device_id, batch)
        if batch_deleted:
            deleted_count += len(batch)
            processed_count += len(batch)
            show_progress("[4/4] Delete", processed_count, len(phone_paths))
            continue

        print(f"\n[!] 批次刪除未成功，改為逐張處理：{batch_error}")
        for phone_path in batch:
            while True:
                if not wait_for_device(adb, device_id):
                    print("\n[!] 已取消剩餘刪除作業。")
                    return deleted_count, delete_errors, True

                deleted, error = delete_phone_image(adb, device_id, phone_path)
                if deleted:
                    deleted_count += 1
                    if error:
                        delete_errors.append((phone_path, error))
                    processed_count += 1
                    show_progress("[4/4] Delete", processed_count, len(phone_paths))
                    break

                print(f"\n[!] 無法刪除「{phone_path}」：{error}")
                while True:
                    choice = input(
                        "輸入 r 重新檢查連線並重試此檔；輸入 s 略過此檔；輸入 q 取消剩餘刪除："
                    ).strip().lower()
                    if choice == "r":
                        break
                    if choice == "s":
                        delete_errors.append((phone_path, error or "使用者略過此檔"))
                        processed_count += 1
                        show_progress("[4/4] Delete", processed_count, len(phone_paths))
                        break
                    if choice == "q":
                        delete_errors.append((phone_path, error or "使用者取消此檔"))
                        print("[!] 已取消剩餘刪除作業。")
                        return deleted_count, delete_errors, True
                    print("輸入無效，請輸入 r、s 或 q。")
                if choice == "s":
                    break

    if phone_paths:
        print()

    return deleted_count, delete_errors, False


def open_folder_gui(folder: Path):
    if sys.platform == "win32":
        os.startfile(str(folder))
    elif sys.platform == "darwin":
        subprocess.run(["open", str(folder)])
    else:
        subprocess.run(["xdg-open", str(folder)])


def run_application():
    print("======================================================")
    print("   長輩圖本地 AI 自動清理工具 (全機 Gallery 版)       ")
    print("======================================================\n")

    keywords = load_keywords(KEYWORDS_FILE)
    print(f"[✓] 已載入 {len(keywords)} 個過濾關鍵字 ({KEYWORDS_FILE.name})")

    adb = ensure_adb()
    device_id = check_device(adb)
    if device_id is None:
        return
    print(f"[✓] 已連接 Android 裝置：{device_id}\n")

    print("請選擇掃描範圍：")
    print("  1. 全手機相簿（排除相機自拍 DCIM/Camera，推薦，速度較快）")
    print("  2. 全手機所有相簿（包含相機在內的 100% 無死角掃描）")
    mode = input("請輸入選項編號（直接按 Enter 預設選 1）：").strip()
    exclude_camera = (mode != "2")

    print("\n[1/4] 正在讀取手機 Gallery 媒體庫索引...")
    phone_images = get_all_gallery_images(adb, device_id, exclude_camera=exclude_camera)
    total = len(phone_images)
    if total == 0:
        print("未在手機相簿中找到符合條件的圖片，程式結束。")
        return

    folder_counts: dict[str, int] = {}
    for p in phone_images:
        parent = str(PurePosixPath(p).parent)
        folder_counts[parent] = folder_counts.get(parent, 0) + 1

    print(f"[✓] 共偵測到 {total} 張相簿圖片，分佈於 {len(folder_counts)} 個資料夾（顯示前 8 大）：")
    for folder, cnt in sorted(folder_counts.items(), key=lambda x: x[1], reverse=True)[:8]:
        print(f"    - {folder} ({cnt} 張)")

    work_dir = Path(tempfile.mkdtemp(prefix="MemeCleaner_"))
    pull_dir = work_dir / "pulled"
    review_dir = work_dir / "REVIEW_TO_DELETE"
    pull_dir.mkdir()
    review_dir.mkdir()

    try:
        print(f"\n[2/4] 正在透過 ADB 將 {total} 張圖片拉取至本地暫存區（請勿拔除 USB）...")
        file_origin_map, pull_errors = pull_phone_images(adb, device_id, phone_images, pull_dir)
        print()

        pulled_files = list(pull_dir.iterdir())
        workers = get_ocr_worker_count()
        print(f"[✓] 成功拉取 {len(file_origin_map)} 張圖片，啟動 {workers} 個本地 OCR 工作程序...")
        if pull_errors:
            print(f"[!] {len(pull_errors)} 張圖片拉取失敗，未納入 OCR。前 10 筆錯誤：")
            for phone_path, error in pull_errors[:10]:
                print(f"    - {phone_path}: {error}")

        matched = 0
        ocr_errors: list[tuple[str, str]] = []
        with ProcessPoolExecutor(max_workers=workers, initializer=init_worker, initargs=(keywords,)) as executor:
            futures = {executor.submit(scan_single_image, img): img for img in pulled_files}
            for idx, future in enumerate(as_completed(futures), 1):
                fpath, is_meme, preview, error = future.result()
                if is_meme:
                    shutil.move(str(fpath), str(review_dir / fpath.name))
                    matched += 1
                    orig_name = fpath.name.split("__", 1)[-1]
                    sys.stdout.write("\r\x1b[2K")
                    print(f"  [命中 {matched}] {orig_name} -> {preview}...")
                if error:
                    ocr_errors.append((fpath.name, error))
                show_progress("[OCR]", idx, len(pulled_files))
        if pulled_files:
            print()

        if ocr_errors:
            print(f"\n[!] {len(ocr_errors)} 張圖片 OCR 失敗，未納入命中結果。前 5 筆錯誤：")
            for filename, error in ocr_errors[:5]:
                print(f"    - {filename}: {error}")

        if matched == 0:
            print("\n未偵測到任何符合關鍵字的長輩圖！")
            return

        print(f"\n[3/4] 掃描完成！共挑出 {matched} 張疑似長輩圖。")
        print(f"正在開啟審核資料夾：{review_dir}")
        print(">>> 請檢視彈出視窗內的圖片（建議切換為「大圖示」檢視）：")
        print(">>> 若發現【想保留】的正常照片，請直接將它從該資料夾【刪除或移走】。")

        open_folder_gui(review_dir)

        confirm = input("\n確認資料夾內剩下的圖片【全部都要從手機永久刪除】嗎？輸入 y 並按 Enter 執行（其他鍵取消）：")
        if confirm.strip().lower() != "y":
            print("已取消刪除操作，手機檔案未受任何更動。")
            return

        to_delete_names = [p.name for p in review_dir.iterdir() if p.is_file()]
        if not to_delete_names:
            print("審核資料夾已空，無需刪除任何手機檔案。")
            return

        print(f"\n[4/4] 正在透過 ADB 批量刪除手機上的 {len(to_delete_names)} 張長輩圖...")
        target_phone_paths = [file_origin_map[name] for name in to_delete_names if name in file_origin_map]
        deleted_count, delete_errors, deletion_cancelled = delete_phone_images(
            adb,
            device_id,
            target_phone_paths,
        )

        print(f"[✓] 手機端檔案已刪除 {deleted_count} / {len(target_phone_paths)} 張。")
        if deletion_cancelled:
            print("[!] 部分檔案可能尚未刪除；如需繼續，請重新執行程式並再次審核。")
        if delete_errors:
            print(f"[!] {len(delete_errors)} 張圖片刪除或媒體庫更新有問題：")
            for phone_path, error in delete_errors[:10]:
                print(f"    - {phone_path}: {error}")

    finally:
        print("\n[清理] 正在自動刪除電腦端所有本地暫存資料夾...")
        shutil.rmtree(work_dir, ignore_errors=True)
        print("[✓] 本地暫存資料夾已徹底清空！")


def main():
    started_at = time.monotonic()
    try:
        run_application()
    finally:
        elapsed = time.monotonic() - started_at
        print(f"\n[✓] 本次執行總耗時：{format_elapsed_time(elapsed)}")


if __name__ == "__main__":
    main()
