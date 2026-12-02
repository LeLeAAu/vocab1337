"""Desktop update notification and consent."""

import asyncio

import flet as ft

from app_updater import UpdateError, download_installer, find_update, launch_installer
from app_version import APP_VERSION
from components.theme import TEXT_DARK, TEXT_GRAY, close_dialog, nb_button, nb_card
from logger import get_logger

logger = get_logger("updates")


class UpdateController:
    def __init__(self, page: ft.Page, is_busy):
        self.page = page
        self.is_busy = is_busy
        self.checking = False
        self.dialog = None

    async def check(self, event=None, *, automatic=False):
        if self.checking or self.dialog is not None:
            return
        self.checking = True
        if not automatic:
            self.notify("Đang kiểm tra bản cập nhật…")
        try:
            release = await asyncio.to_thread(find_update)
        except Exception as exc:
            logger.warning("Không thể kiểm tra bản cập nhật: %s", exc)
            if not automatic:
                self.notify(str(exc) if isinstance(exc, UpdateError) else "Không thể kết nối GitHub. Hãy thử lại.", error=True)
            return
        finally:
            self.checking = False
        if release is None:
            if not automatic:
                self.notify(f"Vocab1337 v{APP_VERSION} chưa có bản cập nhật mới.")
        elif automatic:
            async def open_update(e):
                self.confirm(release)

            self.notify(f"Có bản cập nhật v{release.version}.", action="XEM", on_action=open_update)
        else:
            self.confirm(release)

    def notify(self, message, *, error=False, action=None, on_action=None):
        self.page.show_dialog(ft.SnackBar(
            ft.Text(message), bgcolor="#991b1b" if error else TEXT_DARK,
            action=action, on_action=on_action, duration=10_000 if action else 4_000,
        ))

    def confirm(self, release):
        if self.dialog is not None:
            return
        status = ft.Text(f"v{APP_VERSION} → v{release.version} · {release.size / (1024 ** 2):.1f} MB")
        instructions = ft.Text("Hãy lưu thay đổi trước khi cài. Ứng dụng sẽ đóng và tự mở lại sau khi cập nhật.")

        def dismiss(e):
            if self.dialog is dialog:
                close_dialog(dialog)
                self.dialog = None

        async def install(e):
            if button.disabled or self.dialog is not dialog:
                return
            if self.is_busy():
                status.value = "Hãy đợi tạo bài học hoàn tất trước khi cập nhật."
                status.update()
                return
            button.disabled = cancel.disabled = True
            status.value = "Đang tải và xác minh bộ cài…"
            progress.visible = True
            dialog.update()
            try:
                installer = await asyncio.to_thread(download_installer, release)
                await asyncio.to_thread(launch_installer, installer)
            except Exception as exc:
                logger.exception("Không thể tải hoặc mở bộ cài.")
                status.value = str(exc) if isinstance(exc, UpdateError) else "Cập nhật thất bại. Hãy thử lại."
                button.disabled = cancel.disabled = False
                progress.visible = False
                dialog.update()
                return
            status.value = "Đang đóng Vocab1337 để cài bản mới…"
            status.update()
            await self.page.window.close()

        button = ft.TextButton("CẬP NHẬT", on_click=install)
        cancel = ft.TextButton("ĐỂ SAU", on_click=dismiss)
        progress = ft.ProgressBar(visible=False)
        dialog = ft.AlertDialog(
            title=ft.Text("CÓ BẢN CẬP NHẬT", weight=ft.FontWeight.W_900),
            content=ft.Column([status, instructions, progress], tight=True, width=390),
            actions=[cancel, button],
            modal=True,
        )
        self.dialog = dialog
        self.page.show_dialog(dialog)


def build_update_card(updates: UpdateController | None) -> ft.Control:
    items = [
        ft.Text("CẬP NHẬT ỨNG DỤNG", size=12, weight=ft.FontWeight.W_700, color=TEXT_GRAY),
        ft.Text(f"Phiên bản v{APP_VERSION}", size=12),
    ]
    if updates is not None:
        items.append(nb_button("Kiểm tra cập nhật", on_click=updates.check))
    return nb_card(ft.Column(items, spacing=8), shadow_size="sm")
