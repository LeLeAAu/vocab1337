"""
app_paths.py — Vocab1337
Chuẩn hóa đường dẫn gốc cho cả chế độ chạy Python trực tiếp và chế độ đóng gói (.exe PyInstaller).
"""

import os
import sys
from pathlib import Path


def is_managed_install() -> bool:
    return (
        sys.platform == "win32"
        and getattr(sys, "frozen", False)
        and (Path(sys.executable).parent / "vocab1337-install.ini").is_file()
    )


def get_app_dir() -> Path:
    """
    Trả về thư mục chứa dữ liệu người dùng (settings.json, brain_archive.db, logs, cache, exports).
    - Khi cài bằng Setup trên Windows: %LOCALAPPDATA%\Vocab1337.
    - Khi chạy file .exe độc lập (PyInstaller): thư mục chứa file .exe.
    - Khi chạy từ mã nguồn Python: thư mục gốc dự án.
    """
    if is_managed_install():
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        data_dir = local / "Vocab1337"
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir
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
    """Ưu tiên tài nguyên tùy chỉnh trong thư mục dữ liệu hoặc cạnh ứng dụng."""
    roots = [get_app_dir()]
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent)
    for root in roots:
        candidate = root / name
        if candidate.exists():
            return candidate
    return get_resource_dir() / name
