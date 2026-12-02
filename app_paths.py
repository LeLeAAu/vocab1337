"""
app_paths.py — Vocab1337
Chuẩn hóa đường dẫn gốc cho cả chế độ chạy Python trực tiếp và chế độ đóng gói (.exe PyInstaller).
"""

import sys
from pathlib import Path


def get_app_dir() -> Path:
    """
    Trả về thư mục chứa dữ liệu người dùng (settings.json, brain_archive.db, logs, cache, exports).
    - Khi chạy từ file .exe (PyInstaller): thư mục chứa file .exe.
    - Khi chạy từ mã nguồn Python: thư mục gốc dự án.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_dir() -> Path:
    """
    Trả về thư mục chứa tài nguyên đi kèm khi đóng gói (prompts, lessons mẫu, settings.example.json).
    Ưu tiên thư mục cạnh file .exe nếu người dùng tự chỉnh sửa, sau đó mới tới _MEIPASS.
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def resolve_resource_dir(name: str) -> Path:
    """Ưu tiên thư mục tài nguyên cạnh app_dir, fallback sang resource_dir (_MEIPASS)."""
    app_candidate = get_app_dir() / name
    if app_candidate.exists():
        return app_candidate
    return get_resource_dir() / name
