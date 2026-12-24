"""Entrypoint for LumenCitizen."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QDir, QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from src.storage import get_app_root, ensure_default_profile, load_profile, load_settings
from src.ui.main_window import MainWindow, load_app_icon
from src.ui.theme import DARK_STYLESHEET


def _configure_logging() -> None:
    """Configure console logging in dev and rotating file logging beside the .exe."""
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    try:
        log_path = get_app_root() / "lumencitizen.log"
        handlers.append(
            RotatingFileHandler(
                log_path,
                maxBytes=512 * 1024,
                backupCount=1,
                encoding="utf-8",
            )
        )
    except OSError:
        pass

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers or None,
    )


def main() -> int:
    _configure_logging()

    # Ensure Windows taskbar displays the custom LumenCitizen icon
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LumenCitizen.App")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("LumenCitizen")
    app.setWindowIcon(load_app_icon())
    app.setStyleSheet(DARK_STYLESHEET)
    # Tray-resident app: only explicit Quit (or closing with minimize_to_tray off) exits
    app.setQuitOnLastWindowClosed(False)

    # Prevent duplicate background instances from fighting over USB HID handles
    lock_file = QLockFile(f"{QDir.tempPath()}/LumenCitizen.lock")
    lock_file.setStaleLockTime(0)
    if not lock_file.tryLock(100):
        QMessageBox.information(
            None,
            "LumenCitizen Already Running",
            "LumenCitizen is already running in the background.\n\n"
            "Check your Windows system tray (near the clock) to open or quit it.",
        )
        return 0

    settings = load_settings()
    try:
        profile = load_profile(settings.active_profile)
    except FileNotFoundError:
        profile = ensure_default_profile()
        settings.active_profile = profile.name

    window = MainWindow(settings=settings, profile=profile)
    window.show()
    try:
        return app.exec()
    finally:
        lock_file.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
