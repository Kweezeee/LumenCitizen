"""Regression tests for clean window-close and system-tray Quit shutdown."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from src.models import AppSettings
from src.storage import build_default_dual_evo_profile
from src.ui import main_window as mw_mod


def _make_window(monkeypatch, minimize_to_tray: bool):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    saved = {"profile": 0, "settings": 0}
    monkeypatch.setattr(mw_mod, "save_profile", lambda _p: saved.__setitem__("profile", saved["profile"] + 1))
    monkeypatch.setattr(mw_mod, "save_settings", lambda _s: saved.__setitem__("settings", saved["settings"] + 1))

    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    settings = AppSettings(
        simulate_hardware=True,
        simulate_telemetry=True,
        minimize_to_tray=minimize_to_tray,
    )
    window = mw_mod.MainWindow(settings=settings, profile=build_default_dual_evo_profile())
    return app, window, saved


def test_tray_force_quit_exits_event_loop_when_window_is_hidden(monkeypatch):
    app, window, saved = _make_window(monkeypatch, minimize_to_tray=True)
    window.show()
    timed_out = False

    def _hide_to_tray():
        window.hide()
        assert not window.isVisible()
        QTimer.singleShot(50, window._force_quit)

    def _watchdog():
        nonlocal timed_out
        timed_out = True
        app.quit()

    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(_watchdog)
    watchdog.start(2000)

    QTimer.singleShot(50, _hide_to_tray)
    rc = app.exec()
    watchdog.stop()

    assert rc == 0
    assert not timed_out, "app.exec() stayed alive after tray Quit while window was hidden"
    assert window._shutdown_done is True
    assert saved["profile"] == 1
    assert saved["settings"] == 1
    assert not window._tray.isVisible()


def test_close_exits_event_loop_when_minimize_to_tray_disabled(monkeypatch):
    app, window, saved = _make_window(monkeypatch, minimize_to_tray=False)
    window.show()
    timed_out = False

    def _watchdog():
        nonlocal timed_out
        timed_out = True
        app.quit()

    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(_watchdog)
    watchdog.start(2000)

    QTimer.singleShot(50, window.close)
    rc = app.exec()
    watchdog.stop()

    assert rc == 0
    assert not timed_out, "app.exec() stayed alive after closing window with minimize_to_tray=False"
    assert window._shutdown_done is True
    assert saved["profile"] == 1
    assert saved["settings"] == 1
