from __future__ import annotations

from importlib.resources import files

from PySide6.QtGui import QIcon

from .config import APP_ICON_NAME


def bundled_icon_path() -> str:
    return str(files("system_tray_browser").joinpath("assets/system-tray-browser.svg"))


def load_app_icon() -> QIcon:
    for icon_name in (APP_ICON_NAME, "web-browser"):
        themed_icon = QIcon.fromTheme(icon_name)
        if not themed_icon.isNull():
            return themed_icon

    return QIcon(bundled_icon_path())
