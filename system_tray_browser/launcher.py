from __future__ import annotations

import os
import site
import sys
from pathlib import Path

EXTRA_SITE_PACKAGES = "SYSTEM_TRAY_BROWSER_EXTRA_SITE_PACKAGES"
NO_SYSTEM_QT = "SYSTEM_TRAY_BROWSER_NO_SYSTEM_QT"


def main() -> int:
    """Start the app with the most video-capable Qt WebEngine available."""
    _append_extra_site_packages()
    _prefer_system_qt_from_virtualenv()

    from .app import main as app_main

    return app_main(sys.argv)


def _append_extra_site_packages() -> None:
    for raw_path in os.environ.get(EXTRA_SITE_PACKAGES, "").split(os.pathsep):
        if not raw_path:
            continue
        path = Path(raw_path)
        if path.exists() and str(path) not in sys.path:
            # Append, never prepend: system Qt must win over pip PySide wheels.
            sys.path.append(str(path))


def _prefer_system_qt_from_virtualenv() -> None:
    if os.environ.get(NO_SYSTEM_QT):
        return
    if not _running_inside_virtualenv():
        return

    system_python = Path(sys.base_prefix) / "bin" / "python"
    if not system_python.exists() or Path(sys.executable) == system_python:
        return
    if not _python_has_webengine(system_python):
        return

    env = os.environ.copy()
    env[NO_SYSTEM_QT] = "1"

    extra_site_packages = _current_site_packages()
    if extra_site_packages:
        env[EXTRA_SITE_PACKAGES] = os.pathsep.join(extra_site_packages)

    root = Path(__file__).resolve().parents[1]
    if root.name != "site-packages":
        env["PYTHONPATH"] = _prepend_env_path(root, env.get("PYTHONPATH", ""))

    os.execvpe(
        str(system_python),
        [str(system_python), "-m", "system_tray_browser", *sys.argv[1:]],
        env,
    )


def _running_inside_virtualenv() -> bool:
    return sys.prefix != sys.base_prefix


def _python_has_webengine(python: Path) -> bool:
    probe = (
        "from PySide6.QtWebEngineCore import QWebEngineProfile; "
        "from PySide6.QtWebEngineWidgets import QWebEngineView"
    )
    return os.spawnv(os.P_WAIT, str(python), [str(python), "-c", probe]) == 0


def _current_site_packages() -> list[str]:
    paths: list[str] = []
    try:
        paths.extend(site.getsitepackages())
    except AttributeError:
        pass

    user_site = site.getusersitepackages()
    if user_site:
        paths.append(user_site)

    return [path for path in paths if Path(path).exists()]


def _prepend_env_path(path: Path, existing: str) -> str:
    value = str(path)
    if not existing:
        return value
    paths = existing.split(os.pathsep)
    if value in paths:
        return existing
    return os.pathsep.join([value, existing])
