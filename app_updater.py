"""Find a stable GitHub release and hand off a verified Windows installer."""

import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app_paths import get_app_dir, is_managed_install
from app_version import APP_VERSION

_REPO = "LeLeAAu/vocab1337"
_RELEASE_API = f"https://api.github.com/repos/{_REPO}/releases/latest"
_ASSET_NAME = "Vocab1337-Setup.exe"
_VERSION = re.compile(r"v?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
_MAX_INSTALLER_SIZE = 1024 * 1024 * 1024
_APP_MUTEX = "Vocab1337.InstalledApp"


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str


class _GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc not in {
            "api.github.com", "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
        }:
            raise UpdateError("Đường dẫn tải xuống không thuộc GitHub Releases.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, accept: str):
    request = Request(url, headers={"Accept": accept, "User-Agent": f"Vocab1337/{APP_VERSION}"})
    return build_opener(_GitHubRedirects()).open(request, timeout=20)


def find_update(current_version: str = APP_VERSION) -> Release | None:
    try:
        with _open(_RELEASE_API, "application/vnd.github+json") as response:
            body = response.read(1024 * 1024 + 1)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    if len(body) > 1024 * 1024:
        raise UpdateError("Thông tin phát hành từ GitHub quá lớn.")
    return _parse_release(json.loads(body), current_version)


def _parse_release(payload: dict, current_version: str) -> Release | None:
    if payload.get("draft") or payload.get("prerelease"):
        return None
    tag = payload.get("tag_name", "")
    release_version = _VERSION.fullmatch(tag) if isinstance(tag, str) else None
    if not release_version:
        return None
    current = _VERSION.fullmatch(current_version)
    if not current:
        raise UpdateError("Phiên bản đang chạy không hợp lệ.")
    if tuple(map(int, release_version.groups())) <= tuple(map(int, current.groups())):
        return None

    expected_url = f"https://github.com/{_REPO}/releases/download/{tag}/{_ASSET_NAME}"
    asset = next((asset for asset in payload.get("assets", []) if asset.get("name") == _ASSET_NAME), None)
    if asset is None:
        raise UpdateError("Bản phát hành mới chưa có bộ cài Windows.")
    size = asset.get("size")
    digest = asset.get("digest") or ""
    if (
        asset.get("browser_download_url") != expected_url
        or type(size) is not int or not 0 < size <= _MAX_INSTALLER_SIZE
        or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
    ):
        raise UpdateError("Không thể xác minh thông tin bộ cài Windows.")
    return Release(release_version[0].removeprefix("v"), expected_url, size, digest[7:])


def download_installer(release: Release) -> Path:
    """Only expose an executable after its length and SHA-256 match the release."""
    directory = get_app_dir() / "cache" / "updates"
    directory.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=directory, prefix=f"Vocab1337-{release.version}-", suffix=".part", delete=False,
        ) as output:
            staged = Path(output.name)
            digest = hashlib.sha256()
            received = 0
            with _open(release.url, "application/octet-stream") as response:
                while chunk := response.read(256 * 1024):
                    received += len(chunk)
                    if received > release.size:
                        raise UpdateError("Kích thước bộ cài không khớp với bản phát hành.")
                    digest.update(chunk)
                    output.write(chunk)
        if received != release.size or digest.hexdigest() != release.sha256:
            raise UpdateError("Bộ cài bị thiếu hoặc mã SHA-256 không khớp.")
        return staged.rename(staged.with_suffix(".exe"))
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def launch_installer(installer: Path) -> None:
    if not is_managed_install():
        raise UpdateError("Bản đang chạy cần được cài bằng Vocab1337 Setup.")
    env = os.environ | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(
        [str(installer), "/SILENT", "/NORESTART", "/VOCAB1337UPDATE",
         f"/DIR={Path(sys.executable).resolve().parent}"],
        cwd=installer.parent, env=env,
    )


@contextmanager
def protect_installed_files():
    """The installer waits for all instances of the installed app to exit."""
    if not is_managed_install():
        yield
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.CreateMutexW(None, False, _APP_MUTEX)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        kernel.CloseHandle(handle)
