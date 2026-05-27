# KDE Tray Browser Plan

## Summary
Build a Python desktop app for Linux/KDE Plasma that lives in the system tray and opens a small, mobile-sized browser popup when the tray icon is clicked.

Use `PySide6` with `QtWebEngine` for the browser engine and UI. Implement the popup as a custom frameless `Qt.Popup` window so it behaves like a KDE tray popup: opens near the tray, closes on focus loss or `Esc`, and does not create a normal always-visible main window.

## Key Changes
- Create a Python entrypoint that starts a `QApplication`, initializes `QtWebEngine`, creates a `QSystemTrayIcon`, and runs tray-only with no standard main window shown at launch.
- Add a tray controller that:
  - toggles the popup on tray icon click
  - exposes a minimal context menu with at least `Open`, `Reload`, and `Quit`
  - uses tray icon geometry for placement when available
  - falls back to cursor/screen-edge positioning on Wayland if exact tray geometry is unavailable
- Add a popup browser window sized like a phone viewport by default, with:
  - fixed portrait-style dimensions, default around `420x760`, clamped to screen bounds
  - `Qt.Popup` and frameless flags for tray-menu behavior
  - close on blur and `Esc`
  - a compact top bar with back, forward, reload, and address field
  - an embedded `QWebEngineView`
- Configure the embedded browser for “mobile-like” use:
  - use a narrow portrait viewport
  - set a mobile or mobile-leaning user agent string so responsive sites prefer phone layouts
  - persist cookies/session data through a named `QWebEngineProfile` in the user data directory
- Add desktop integration:
  - a `.desktop` launcher that starts the app in the tray
  - an app icon strategy: theme icon first, bundled fallback icon second
- Organize code so UI behavior is separated from app bootstrap:
  - bootstrap / app startup
  - tray controller
  - popup browser widget
  - small config/constants module for default URL, size, and profile paths

## Public Interfaces / Config
- Python runtime dependency: `PySide6` with `QtWebEngine`
- Minimal configuration defaults:
  - default home URL: use a neutral default such as `https://www.google.com/` unless changed during implementation
  - popup size constants
  - profile/storage directory constants
- Desktop entry:
  - app name
  - executable command
  - icon name/path
- No tabs, bookmarks, or multi-window support in v1

## Test Plan
- Launching the app starts it in the tray only, without a normal main window.
- Clicking the tray icon opens a popup near the tray area.
- Clicking the tray icon again or pressing `Esc` closes the popup.
- Clicking outside the popup closes it.
- Back, forward, reload, and address navigation work inside the popup.
- A responsive website loads in a phone-style layout rather than a wide desktop layout.
- Cookies/session survive app restart through the persistent web profile.
- Popup placement stays on-screen on multi-monitor setups and under KDE/Wayland fallback positioning.
- The `.desktop` launcher starts the app correctly from Plasma’s app launcher.

## Assumptions
- We are targeting “KDE-like tray popup behavior,” not a true Plasma widget/applet.
- Python is preferred and acceptable even if exact Plasma-native visuals are not 100% identical.
- v1 scope is a single embedded mini-browser with minimal controls only.
- Startup behavior is tray-only.
- Popup behavior is auto-hide on blur.
- Desktop integration includes a `.desktop` file, but not autostart yet.
