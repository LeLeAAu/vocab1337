import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from urllib.error import HTTPError

import flet as ft

import app_paths
import app_updater as updater
from views import updates


def release_payload(tag="v0.2.10"):
    return {
        "tag_name": tag,
        "assets": [{
            "name": "Vocab1337-Setup.exe",
            "browser_download_url": f"https://github.com/LeLeAAu/vocab1337/releases/download/{tag}/Vocab1337-Setup.exe",
            "size": 4,
            "digest": "sha256:" + hashlib.sha256(b"test").hexdigest(),
        }],
    }


class AppUpdateTests(unittest.TestCase):
    def test_accepts_only_a_newer_stable_release(self):
        release = release_payload()
        self.assertEqual(updater._parse_release(release, "0.2.9").version, "0.2.10")
        self.assertIsNone(updater._parse_release(release, "0.2.10"))
        self.assertIsNone(updater._parse_release(release, "0.3.0"))
        self.assertIsNone(updater._parse_release(release | {"prerelease": True}, "0.2.9"))
        self.assertIsNone(updater._parse_release(release_payload("v0.2.11-beta"), "0.2.9"))

    def test_no_release_is_not_an_error(self):
        missing = HTTPError("https://api.github.com/", 404, "not found", None, None)
        with patch.object(updater, "_open", side_effect=missing):
            self.assertIsNone(updater.find_update())

    def test_requires_official_asset_with_digest(self):
        for fields in (
            {"browser_download_url": "https://example.com/Vocab1337-Setup.exe"},
            {"size": None},
            {"digest": None},
        ):
            with self.subTest(fields=fields):
                payload = release_payload()
                payload["assets"][0].update(fields)
                with self.assertRaises(updater.UpdateError):
                    updater._parse_release(payload, "0.2.9")

    def test_fails_closed_on_redirect_outside_github(self):
        with self.assertRaises(updater.UpdateError):
            updater._GitHubRedirects().redirect_request(None, None, 302, "", {}, "https://example.org/update.exe")

    def test_exposes_only_verified_downloads_and_removes_partial_files(self):
        release = updater._parse_release(release_payload(), "0.2.9")
        with tempfile.TemporaryDirectory() as folder, patch.object(updater, "get_app_dir", return_value=Path(folder)):
            for body in (b"bad!", b"bad", b"test!"):
                with self.subTest(body=body), patch.object(updater, "_open", return_value=io.BytesIO(body)):
                    with self.assertRaises(updater.UpdateError):
                        updater.download_installer(release)
                    self.assertEqual(list(Path(folder).rglob("*.*")), [])
            with patch.object(updater, "_open", return_value=io.BytesIO(b"test")):
                path = updater.download_installer(release)
                self.assertEqual(path.suffix, ".exe")
                self.assertEqual(path.read_bytes(), b"test")

    def test_installed_and_portable_data_paths_are_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            exe = root / "program" / "Vocab1337.exe"
            exe.parent.mkdir()
            with patch.multiple(app_paths.sys, platform="win32", executable=str(exe), frozen=True, create=True):
                self.assertEqual(app_paths.get_app_dir(), exe.parent)
                (exe.parent / "vocab1337-install.ini").touch()
                with patch.dict(os.environ, {"LOCALAPPDATA": str(root / "local")}):
                    data = root / "local" / "Vocab1337"
                    self.assertEqual(app_paths.get_app_dir(), data)
                    self.assertTrue(data.is_dir())

    def test_installer_handoff_keeps_custom_install_directory(self):
        installer = Path("cache/Vocab1337-Setup.exe")
        exe = Path("my folder/Vocab1337.exe")
        with patch.object(updater, "is_managed_install", return_value=True), patch.object(
            updater.sys, "executable", str(exe)
        ), patch.object(updater.subprocess, "Popen") as spawn:
            updater.launch_installer(installer)
        self.assertEqual(spawn.call_args.args[0], [
            str(installer), "/SILENT", "/NORESTART", "/VOCAB1337UPDATE", f"/DIR={exe.resolve().parent}",
        ])


class UpdateConsentTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_notification_waits_for_consent_before_install(self):
        page = Mock(window=Mock(close=AsyncMock()))
        controller = updates.UpdateController(page, lambda: False)
        release = updater._parse_release(release_payload(), "0.2.9")
        with patch.object(updates, "find_update", return_value=release), patch.object(
            updates, "download_installer", return_value=Path("download.exe")
        ) as download, patch.object(updates, "launch_installer") as launch, patch.object(ft.Control, "update"):
            await controller.check(automatic=True)
            notice = page.show_dialog.call_args.args[0]
            self.assertIsInstance(notice, ft.SnackBar)
            download.assert_not_called()
            await notice.on_action(None)
            cancel, button = controller.dialog.actions
            cancel.on_click(None)
            self.assertIsNone(controller.dialog)
            await button.on_click(None)
            download.assert_not_called()
            launch.assert_not_called()
            page.window.close.assert_not_awaited()

            await controller.check()
            await controller.dialog.actions[-1].on_click(None)
            download.assert_called_once_with(release)
            launch.assert_called_once_with(Path("download.exe"))
            page.window.close.assert_awaited_once()

    async def test_failed_download_leaves_the_app_open_and_allows_retry(self):
        page = Mock(window=Mock(close=AsyncMock()))
        controller = updates.UpdateController(page, lambda: False)
        controller.confirm(updater._parse_release(release_payload(), "0.2.9"))
        with patch.object(updates, "download_installer", side_effect=updater.UpdateError("Hash không khớp")), patch.object(
            updates, "launch_installer"
        ) as launch, patch.object(ft.Control, "update"):
            await controller.dialog.actions[-1].on_click(None)
        launch.assert_not_called()
        page.window.close.assert_not_awaited()
        self.assertFalse(controller.dialog.actions[-1].disabled)
