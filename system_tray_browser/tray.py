from __future__ import annotations

import time

from PySide6.QtCore import QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .config import APP_NAME
from .icons import load_app_icon
from .popup import PopupBrowser

RECENT_TRAY_CLICK_SECONDS = 1.25
PANEL_EDGE_BAND = 96
MAX_TRAY_GEOMETRY_SIZE = 96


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
        self._last_tray_position: QPoint | None = None
        self._last_tray_position_at = 0.0
        self.popup.hidden.connect(self._remember_popup_hide)

    def show(self) -> None:
        self.tray.show()

    def open_popup(self) -> None:
        self.popup.show_near(fallback_point=self._popup_anchor_point())

    def toggle_popup(self) -> None:
        if self.popup.isVisible():
            self.popup.hide()
            return

        # The panel can close from focus changes just before tray activation
        # arrives. Treat that second click as "close" instead of reopening.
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
        menu.addAction("Open", self.open_popup_from_menu)
        menu.addAction("Reload", self.reload_popup_from_menu)
        menu.addSeparator()
        menu.addAction("Quit", self.quit)
        return menu

    def open_popup_from_menu(self) -> None:
        QTimer.singleShot(50, self.open_popup)

    def reload_popup_from_menu(self) -> None:
        QTimer.singleShot(50, self.reload_popup)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        trigger = QSystemTrayIcon.ActivationReason.Trigger
        double_click = QSystemTrayIcon.ActivationReason.DoubleClick
        if reason in (trigger, double_click):
            self._remember_tray_position()
            self.toggle_popup()

    def _remember_popup_hide(self) -> None:
        self._last_popup_hide = time.monotonic()

    def _remember_tray_position(self) -> None:
        self._last_tray_position = QCursor.pos()
        self._last_tray_position_at = time.monotonic()

    def _popup_anchor_point(self) -> QPoint:
        recent_click = self._recent_tray_click_position()
        if recent_click is not None:
            return recent_click

        tray_geometry = self._plausible_tray_geometry()
        if tray_geometry is not None:
            return tray_geometry.center()

        cursor = QCursor.pos()
        if self._point_tracks_panel(cursor):
            return cursor

        return self._panel_fallback_point(cursor)

    def _recent_tray_click_position(self) -> QPoint | None:
        if self._last_tray_position is None:
            return None
        if time.monotonic() - self._last_tray_position_at > RECENT_TRAY_CLICK_SECONDS:
            return None
        if self._point_tracks_panel(self._last_tray_position):
            return self._last_tray_position
        return None

    def _plausible_tray_geometry(self) -> QRect | None:
        geometry = self.tray.geometry()
        if not geometry.isValid() or geometry.isNull():
            return None
        if (
            geometry.width() > MAX_TRAY_GEOMETRY_SIZE
            or geometry.height() > MAX_TRAY_GEOMETRY_SIZE
        ):
            return None
        if not self._point_tracks_panel(geometry.center()):
            return None
        return geometry

    def _point_tracks_panel(self, point: QPoint) -> bool:
        screen = QApplication.screenAt(point)
        if screen is None:
            return False

        screen_geometry = screen.geometry()
        available = screen.availableGeometry()
        if not screen_geometry.contains(point):
            return False

        top_reserved = max(0, available.top() - screen_geometry.top())
        bottom_reserved = max(0, screen_geometry.bottom() - available.bottom())
        left_reserved = max(0, available.left() - screen_geometry.left())
        right_reserved = max(0, screen_geometry.right() - available.right())

        if any(
            reserved > 0
            for reserved in (
                top_reserved,
                bottom_reserved,
                left_reserved,
                right_reserved,
            )
        ):
            if top_reserved > 0 and point.y() <= available.top() + PANEL_EDGE_BAND:
                return True
            if bottom_reserved > 0 and point.y() >= available.bottom() - PANEL_EDGE_BAND:
                return True
            if left_reserved > 0 and point.x() <= available.left() + PANEL_EDGE_BAND:
                return True
            if right_reserved > 0 and point.x() >= available.right() - PANEL_EDGE_BAND:
                return True
            return False

        return min(
            abs(point.y() - screen_geometry.top()),
            abs(screen_geometry.bottom() - point.y()),
            abs(point.x() - screen_geometry.left()),
            abs(screen_geometry.right() - point.x()),
        ) <= PANEL_EDGE_BAND

    def _panel_fallback_point(self, preferred_point: QPoint) -> QPoint:
        screen = QApplication.screenAt(preferred_point) or QApplication.primaryScreen()
        if screen is None:
            return preferred_point

        screen_geometry = screen.geometry()
        available = screen.availableGeometry()
        if not available.isValid() or available.isNull():
            available = screen_geometry

        top_reserved = max(0, available.top() - screen_geometry.top())
        bottom_reserved = max(0, screen_geometry.bottom() - available.bottom())
        left_reserved = max(0, available.left() - screen_geometry.left())
        right_reserved = max(0, screen_geometry.right() - available.right())
        reservations = (
            (top_reserved, QPoint(available.right(), screen_geometry.top())),
            (bottom_reserved, QPoint(available.right(), screen_geometry.bottom())),
            (right_reserved, QPoint(screen_geometry.right(), available.top())),
            (left_reserved, QPoint(screen_geometry.left(), available.top())),
        )
        reserved_size, fallback = max(reservations, key=lambda item: item[0])
        if reserved_size > 0:
            return fallback

        # Some compositors do not subtract panels from availableGeometry().
        # Default to the common KDE top/right tray area instead of the cursor.
        return QPoint(screen_geometry.right(), screen_geometry.top())
