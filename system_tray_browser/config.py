from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QStandardPaths, QSize

APP_ID = "system-tray-browser"
APP_NAME = "System Tray Browser"
APP_ICON_NAME = "system-tray-browser"

DEFAULT_HOME_URL = "https://www.google.com/"
DEFAULT_POPUP_SIZE = QSize(420, 760)
MIN_POPUP_SIZE = QSize(320, 480)
SCREEN_MARGIN = 12
PROFILE_NAME = "system-tray-browser"

MOBILE_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Mobile Safari/537.36"
)


def _standard_path(location: QStandardPaths.StandardLocation, fallback: Path) -> Path:
    value = QStandardPaths.writableLocation(location)
    return Path(value) if value else fallback


def app_data_dir() -> Path:
    return _standard_path(
        QStandardPaths.StandardLocation.AppDataLocation,
        Path.home() / ".local" / "share" / APP_ID,
    )


def cache_root_dir() -> Path:
    return _standard_path(
        QStandardPaths.StandardLocation.CacheLocation,
        Path.home() / ".cache" / APP_ID,
    )


def storage_dir() -> Path:
    return app_data_dir() / "web-profile"


def cache_dir() -> Path:
    return cache_root_dir() / "web-cache"
