# System Tray Browser

A small Python/PySide6 app that lives in the Linux/KDE system tray and opens a
mobile-sized browser popup when the tray icon is clicked.

## Run From Source

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e .
system-tray-browser
```

The app starts tray-only. Left-click the tray icon to toggle the popup, or use
the tray context menu for `Open`, `Reload`, and `Quit`.

## Desktop Entry

The launcher template lives at:

```text
share/applications/system-tray-browser.desktop
```

Install it into `~/.local/share/applications/` after installing the Python
package if you want it to appear in Plasma's app launcher.
