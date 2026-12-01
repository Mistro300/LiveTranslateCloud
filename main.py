"""Entry point for LiveTranslate Cloud Windows desktop application."""

from __future__ import annotations

import ctypes
import logging
import sys

from PyQt6.QtWidgets import QApplication

from config import APP_NAME, APP_USER_MODEL_ID, load_config
from icon_gen import load_app_icon, load_bundled_fonts
from main_window import MainWindow


def _set_windows_app_user_model_id() -> None:
    """Register AppUserModelID so Windows 11 Taskbar, Alt+Tab, and Tray display our custom icon."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    _set_windows_app_user_model_id()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    load_bundled_fonts()
    app.setWindowIcon(load_app_icon())
    app.setQuitOnLastWindowClosed(False)  # Stay alive in System Tray

    config = load_config()
    window = MainWindow(config)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
