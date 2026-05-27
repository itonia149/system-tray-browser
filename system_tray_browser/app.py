from __future__ import annotations

import os
import sys
from collections.abc import Sequence


def configure_qt_platform() -> None:
    """Prefer XWayland on KDE/Wayland so tray popups can be positioned."""
    if os.environ.get("SYSTEM_TRAY_BROWSER_NATIVE_WAYLAND"):
        return
    if os.environ.get("QT_QPA_PLATFORM"):
        return
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" and os.environ.get(
        "DISPLAY"
    ):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


configure_qt_platform()

from PySide6.QtCore import QCoreApplication
from PySide6.QtWebEngineCore import (
    QWebEngineProfile,
    QWebEngineSettings,
    qWebEngineChromiumVersion,
)
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from .adblocker import install_adblocker
from .config import (
    APP_ID,
    APP_NAME,
    PROFILE_NAME,
    browser_user_agent,
    cache_dir,
    storage_dir,
)
from .tray import TrayController


def _enum_value(owner: object, enum_name: str, value_name: str) -> object:
    enum = getattr(owner, enum_name, None)
    if enum is not None:
        return getattr(enum, value_name)
    return getattr(owner, value_name)


def initialize_web_engine() -> None:
    """Initialize QtWebEngine bindings before any browser widgets are created."""
    try:
        from PySide6.QtWebEngineQuick import QtWebEngineQuick
    except ImportError:
        return

    QtWebEngineQuick.initialize()


def create_profile(parent: QCoreApplication) -> QWebEngineProfile:
    storage_path = storage_dir()
    cache_path = cache_dir()
    storage_path.mkdir(parents=True, exist_ok=True)
    cache_path.mkdir(parents=True, exist_ok=True)

    profile = QWebEngineProfile(PROFILE_NAME, parent)
    profile.setPersistentStoragePath(str(storage_path))
    profile.setCachePath(str(cache_path))
    profile.setHttpCacheType(
        _enum_value(QWebEngineProfile, "HttpCacheType", "DiskHttpCache")
    )
    profile.setPersistentCookiesPolicy(
        _enum_value(
            QWebEngineProfile,
            "PersistentCookiesPolicy",
            "ForcePersistentCookies",
        )
    )
    profile.setHttpUserAgent(browser_user_agent(qWebEngineChromiumVersion()))
    configure_media_settings(profile.settings())
    profile._adblock_interceptor = install_adblocker(profile)
    return profile


def configure_media_settings(settings: QWebEngineSettings) -> None:
    attributes = QWebEngineSettings.WebAttribute
    enabled_attributes = (
        attributes.Accelerated2dCanvasEnabled,
        attributes.FullScreenSupportEnabled,
        attributes.JavascriptEnabled,
        attributes.LocalStorageEnabled,
        attributes.PluginsEnabled,
        attributes.ScreenCaptureEnabled,
        attributes.WebGLEnabled,
    )
    for attribute in enabled_attributes:
        settings.setAttribute(attribute, True)

    settings.setAttribute(attributes.PlaybackRequiresUserGesture, False)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(argv) if argv is not None else sys.argv

    configure_qt_platform()

    QCoreApplication.setOrganizationName(APP_ID)
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setApplicationVersion("0.1.0")

    initialize_web_engine()
    app = QApplication(args)
    app.setQuitOnLastWindowClosed(False)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("System tray is not available; the app will keep running tray-only.")

    profile = create_profile(app)
    controller = TrayController(app=app, profile=profile)
    controller.show()

    return app.exec()
