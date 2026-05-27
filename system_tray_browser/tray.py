from __future__ import annotations

import time

from PySide6.QtCore import QObject, QRect
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .config import APP_NAME
from .icons import load_app_icon
from .popup import PopupBrowser


class TrayController(QObject):
    def __init__(self, app: QApplication, profile: QWebEngineProfile) -> None:
        super().__init__(app)
        self.app = app
        self.popup = PopupBrowser(profile=profile)
        self.tray = QSystemTrayIcon(load_app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        self.tray.setContextMenu(self._build_menu())
        self.tray.activated.connect(self._on_activated)

        self._last_popup_hide = 0.0
        self.popup.hidden.connect(self._remember_popup_hide)

    def show(self) -> None:
        self.tray.show()

    def open_popup(self) -> None:
        self.popup.show_near(self._tray_geometry())

    def toggle_popup(self) -> None:
        if self.popup.isVisible():
            self.popup.hide()
            return

        # A Qt.Popup can hide itself just before the tray activation arrives.
        # Treat that second click as "close" instead of immediately reopening.
        if time.monotonic() - self._last_popup_hide < 0.25:
            return

        self.open_popup()

    def reload_popup(self) -> None:
        self.popup.reload()
        if not self.popup.isVisible():
            self.open_popup()

    def quit(self) -> None:
        self.tray.hide()
        self.popup.hide()
        self.app.quit()

    def _build_menu(self) -> QMenu:
        menu = QMenu()
        menu.addAction("Open", self.open_popup)
        menu.addAction("Reload", self.reload_popup)
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        return menu

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        trigger = QSystemTrayIcon.ActivationReason.Trigger
        double_click = QSystemTrayIcon.ActivationReason.DoubleClick
        if reason in (trigger, double_click):
            self.toggle_popup()

    def _tray_geometry(self) -> QRect | None:
        geometry = self.tray.geometry()
        if geometry.isValid() and not geometry.isNull():
            return geometry
        return None

    def _remember_popup_hide(self) -> None:
        self._last_popup_hide = time.monotonic()
