# System Tray Browser

System Tray Browser is a small KDE-friendly browser that lives in the Linux system tray. Click the tray icon and it opens a compact, rounded popup browser near the panel, with bookmarks, search/address entry, persistent cookies, and a lightweight EasyList-based ad blocker.

The project is built for Arch Linux first. It uses the system Qt WebEngine runtime when available so sites such as X and Facebook can use the H.264/AAC codec support provided by Arch's `qt6-webengine` package.

## Features

- KDE-style tray popup that opens near the panel and closes on focus loss.
- Desktop browser user agent with persistent profile storage.
- Search-capable address bar backed by Google Search.
- Bookmark buttons for Facebook, X, Reddit, and Instagram.
- Request blocking through Brave's `adblock-rust` Python binding.
- Arch package metadata in `packaging/arch`.

## Install On Arch

Install from the AUR with `yay`:

```sh
yay -S system-tray-browser
```

To build the package locally from this repository instead:

```sh
git clone https://github.com/itonia149/system-tray-browser.git
cd system-tray-browser/packaging/arch
makepkg -si
```

The package installs the Python entry point, desktop file, MIT license, README, and hicolor SVG icon.

## Run From Source

For development:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e .
python -m system_tray_browser
```

When launched from a virtualenv, the app prefers a system Qt WebEngine runtime when one is available. Set `SYSTEM_TRAY_BROWSER_NO_SYSTEM_QT=1` to force the virtualenv Qt runtime.

The app starts tray-only. Left-click the tray icon to toggle the popup, or use the tray context menu for `Open`, `Reload`, and `Quit`.

## Ad Blocking

The browser profile installs a request interceptor backed by Brave's `adblock-rust` Python binding. It downloads and caches EasyList on first launch, then refreshes it weekly.

Set `SYSTEM_TRAY_BROWSER_ADBLOCK=0` to disable blocking, or `SYSTEM_TRAY_BROWSER_ADBLOCK_UPDATE=0` to use only the cached filter list.

## Release Checklist

1. Update `pkgver` in `packaging/arch/PKGBUILD` and `__version__` in `system_tray_browser/__init__.py`.
2. Regenerate `packaging/arch/.SRCINFO` with `makepkg --printsrcinfo`.
3. Tag the release as `vX.Y.Z`.
4. Build the Arch package with `makepkg -s`.

## License

System Tray Browser is released under the MIT License. See `LICENSE`.
