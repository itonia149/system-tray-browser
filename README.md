# System Tray Browser

A small Python/PySide6 app that lives in the Linux/KDE system tray and opens a mobile-sized browser popup when the tray icon is clicked.

## Run From Source

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e .
python -m system_tray_browser
```

When launched from a virtualenv, the app prefers a system Qt WebEngine runtime
when one is available. On Linux this matters for Facebook/X video playback,
because pip Qt WebEngine wheels may lack H.264/AAC codec support. Set
`SYSTEM_TRAY_BROWSER_NO_SYSTEM_QT=1` to force the virtualenv Qt runtime.

The app starts tray-only. Left-click the tray icon to toggle the popup, or use
the tray context menu for `Open`, `Reload`, and `Quit`.

## Ad Blocking

The browser profile installs a lightweight request interceptor backed by Brave's
`adblock-rust` Python binding. It downloads and caches EasyList on first launch,
then refreshes it weekly.

Set `SYSTEM_TRAY_BROWSER_ADBLOCK=0` to disable blocking, or
`SYSTEM_TRAY_BROWSER_ADBLOCK_UPDATE=0` to use only the cached filter list.

## Desktop Entry

The launcher template lives at:

```text
share/applications/system-tray-browser.desktop
```

Install it into `~/.local/share/applications/` after installing the Python package if you want it to appear in Plasma's app launcher.
