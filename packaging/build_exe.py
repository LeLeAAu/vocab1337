"""
packaging/build_exe.py — Đóng gói Vocab1337 thành ứng dụng Windows (.exe) độc lập.
Chạy từ thư mục bất kỳ:
    python packaging/build_exe.py
Kết quả xuất ra: packaging/dist/Vocab1337/Vocab1337.exe
"""

import shutil
import subprocess
import sys
from pathlib import Path

PACKAGING_DIR = Path(__file__).resolve().parent
ROOT_DIR = PACKAGING_DIR.parent
DIST_DIR = PACKAGING_DIR / "dist"
WORK_DIR = PACKAGING_DIR / "build"
APP_NAME = "Vocab1337"


def main() -> int:
    entry_script = ROOT_DIR / "main.py"
    if not entry_script.exists():
        print(f"[ERROR] Khong tim thay {entry_script}")
        return 1

    # Kiểm tra PyInstaller
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("[INFO] Chua cai PyInstaller. Dang cai dat...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name", APP_NAME,
        "--distpath", str(DIST_DIR),
        "--workpath", str(WORK_DIR),
        "--specpath", str(PACKAGING_DIR),
        "--paths", str(ROOT_DIR),
        # Đóng gói đầy đủ assets & binaries của Flet + Audio + Whisper
        "--collect-all", "flet",
        "--collect-all", "flet_desktop",
        "--collect-all", "flet_audio",
        "--collect-all", "faster_whisper",
        "--collect-all", "ctranslate2",
        "--collect-all", "sounddevice",
        "--collect-all", "soundfile",
        "--collect-all", "edge_tts",
        # Đóng gói sẵn thư mục prompts làm backup trong _internal
        "--add-data", f"{ROOT_DIR / 'prompts'};prompts",
        # Loại bỏ các thư viện nặng không dùng tới (nếu có trong môi trường global)
        "--exclude-module", "torch",
        "--exclude-module", "transformers",
        "--exclude-module", "chromadb",
        "--exclude-module", "sentence_transformers",
        "--exclude-module", "sklearn",
        "--exclude-module", "scipy",
        "--exclude-module", "discord",
        "--exclude-module", "kubernetes",
        "--exclude-module", "yt_dlp",
        "--exclude-module", "pyarrow",
        "--exclude-module", "pandas",
        "--exclude-module", "matplotlib",
        str(entry_script),
    ]

    print("=" * 60)
    print(f"Dang dong goi {APP_NAME} bang Python: {sys.executable}")
    print("=" * 60)
    result = subprocess.run(cmd, cwd=str(ROOT_DIR))
    if result.returncode != 0:
        print(f"[ERROR] PyInstaller that bai voi ma loi {result.returncode}")
        return result.returncode

    app_out_dir = DIST_DIR / APP_NAME
    if not app_out_dir.exists():
        print(f"[ERROR] Khong tim thay thu muc ket qua: {app_out_dir}")
        return 1

    # 1. Copy thư mục prompts/ ra cạnh .exe để dễ chỉnh sửa
    prompts_src = ROOT_DIR / "prompts"
    prompts_dst = app_out_dir / "prompts"
    if prompts_src.exists():
        if prompts_dst.exists():
            shutil.rmtree(prompts_dst)
        shutil.copytree(prompts_src, prompts_dst)
        print(f"[OK] Da copy prompts -> {prompts_dst}")

    # 2. Tạo settings.json sạch từ settings.example.json (không dính API key cá nhân)
    settings_example = ROOT_DIR / "settings.example.json"
    settings_dst = app_out_dir / "settings.json"
    if settings_example.exists() and not settings_dst.exists():
        shutil.copy2(settings_example, settings_dst)
        print(f"[OK] Da tao settings.json mac dinh -> {settings_dst}")

    # 3. Tạo sẵn các thư mục dữ liệu trống cho người dùng mới
    for folder_name in ("logs", "exports", "cache"):
        (app_out_dir / folder_name).mkdir(parents=True, exist_ok=True)

    # 4. Copy hướng dẫn sử dụng cho người dùng cuối
    guide_src = PACKAGING_DIR / "HUONG_DAN_SU_DUNG.txt"
    if guide_src.exists():
        shutil.copy2(guide_src, app_out_dir / "HUONG_DAN_SU_DUNG.txt")

    print("=" * 60)
    print("[THANH CONG] Da dong goi xong!")
    print(f"Thu muc phat hanh: {app_out_dir}")
    print(f"File chay chinh  : {app_out_dir / (APP_NAME + '.exe')}")
    print("Ban chi can nen (zip) thu muc Vocab1337 va gui cho em ban dung.")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
