from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.error import URLError
from urllib.request import Request, urlopen

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import (
    QWebEngineProfile,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)

from .config import APP_NAME, cache_root_dir

try:
    from adblock import Engine, FilterSet
except ImportError:  # pragma: no cover - exercised when optional wheel is absent.
    Engine = None
    FilterSet = None

EASYLIST_URL = "https://easylist.to/easylist/easylist.txt"
FILTER_REFRESH_SECONDS = 7 * 24 * 60 * 60
FILTER_DOWNLOAD_TIMEOUT_SECONDS = 12
MIN_FILTER_LIST_BYTES = 10_000
MEDIA_FILE_EXTENSIONS = (
    ".m3u8",
    ".m4s",
    ".m4v",
    ".mov",
    ".mp4",
    ".mpd",
    ".ogg",
    ".ogv",
    ".ts",
    ".webm",
)
X_LOGIN_SAFE_HOSTS = (
    "x.com",
    "twitter.com",
    "twimg.com",
)


class AdblockInterceptor(QWebEngineUrlRequestInterceptor):
    """Qt request interceptor backed by Brave's adblock-rust engine."""

    def __init__(self, parent: QWebEngineProfile | None = None) -> None:
        super().__init__(parent)
        self._engine = None
        self._engine_lock = threading.RLock()
        self._filter_path = cache_root_dir() / "filters" / "easylist.txt"
        self._debug = bool(os.environ.get("SYSTEM_TRAY_BROWSER_ADBLOCK_DEBUG"))

        if Engine is None or FilterSet is None:
            self._log("disabled: install the 'adblock' package to enable blocking")
            return

        self._load_cached_filters()
        self._refresh_filters_if_needed()

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        engine = self._current_engine()
        if engine is None:
            return

        url = info.requestUrl().toString()
        if not url:
            return

        if self._is_media_request(info, url):
            return

        source_url = self._source_url(info)
        if self._is_x_login_safe_request(url, source_url):
            return

        resource_type = self._request_type_name(info.resourceType())
        try:
            result = engine.check_network_urls(url, source_url, resource_type)
        except Exception as exc:
            self._log(f"check failed for {url}: {exc}")
            return

        if result.matched and not result.exception:
            info.block(True)
            self._log(f"blocked {resource_type}: {url}")

    def _current_engine(self):
        with self._engine_lock:
            return self._engine

    def _set_engine(self, filter_text: str) -> None:
        if Engine is None or FilterSet is None:
            return

        filter_set = FilterSet(False)
        filter_set.add_filter_list(filter_text, "standard")
        engine = Engine(filter_set, True)
        with self._engine_lock:
            self._engine = engine

    def _load_cached_filters(self) -> None:
        try:
            filter_text = self._filter_path.read_text(encoding="utf-8")
        except OSError:
            return

        try:
            self._set_engine(filter_text)
        except Exception as exc:
            self._log(f"cached filter load failed: {exc}")
            return

        self._log(f"loaded cached EasyList from {self._filter_path}")

    def _refresh_filters_if_needed(self) -> None:
        if os.environ.get("SYSTEM_TRAY_BROWSER_ADBLOCK_UPDATE") == "0":
            return
        if self._filter_path.exists() and not self._filters_are_stale():
            return

        thread = threading.Thread(
            target=self._refresh_filters,
            name="system-tray-browser-adblock-refresh",
            daemon=True,
        )
        thread.start()

    def _filters_are_stale(self) -> bool:
        try:
            modified_at = self._filter_path.stat().st_mtime
        except OSError:
            return True
        return time.time() - modified_at >= FILTER_REFRESH_SECONDS

    def _refresh_filters(self) -> None:
        url = os.environ.get("SYSTEM_TRAY_BROWSER_ADBLOCK_LIST_URL", EASYLIST_URL)
        request = Request(url, headers={"User-Agent": f"{APP_NAME}/0.1"})

        try:
            with urlopen(request, timeout=FILTER_DOWNLOAD_TIMEOUT_SECONDS) as response:
                payload = response.read()
        except (OSError, URLError) as exc:
            self._log(f"filter refresh failed: {exc}")
            return

        if len(payload) < MIN_FILTER_LIST_BYTES:
            self._log("filter refresh ignored: downloaded list looked too small")
            return

        try:
            filter_text = payload.decode("utf-8")
            self._set_engine(filter_text)
            self._write_filters(payload)
        except Exception as exc:
            self._log(f"filter refresh failed: {exc}")
            return

        self._log(f"refreshed EasyList from {url}")

    def _write_filters(self, payload: bytes) -> None:
        self._filter_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self._filter_path.with_suffix(".tmp")
        temporary_path.write_bytes(payload)
        temporary_path.replace(self._filter_path)

    def _source_url(self, info: QWebEngineUrlRequestInfo) -> str:
        for url in (info.firstPartyUrl(), info.initiator(), info.requestUrl()):
            if isinstance(url, QUrl) and url.isValid() and not url.isEmpty():
                return url.toString()
        return info.requestUrl().toString()

    def _is_x_login_safe_request(self, url: str, source_url: str) -> bool:
        return self._host_is_x_related(url) or self._host_is_x_related(source_url)

    @staticmethod
    def _host_is_x_related(url: str) -> bool:
        hostname = urlparse(url).hostname or ""
        return any(
            hostname == safe_host or hostname.endswith(f".{safe_host}")
            for safe_host in X_LOGIN_SAFE_HOSTS
        )

    def _is_media_request(
        self,
        info: QWebEngineUrlRequestInfo,
        url: str,
    ) -> bool:
        if info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMedia:
            return True

        path = urlparse(url).path.lower()
        return path.endswith(MEDIA_FILE_EXTENSIONS)

    def _request_type_name(
        self,
        resource_type: QWebEngineUrlRequestInfo.ResourceType,
    ) -> str:
        resource_types = QWebEngineUrlRequestInfo.ResourceType
        mapping = {
            resource_types.ResourceTypeMainFrame: "document",
            resource_types.ResourceTypeNavigationPreloadMainFrame: "document",
            resource_types.ResourceTypeSubFrame: "subdocument",
            resource_types.ResourceTypeNavigationPreloadSubFrame: "subdocument",
            resource_types.ResourceTypeStylesheet: "stylesheet",
            resource_types.ResourceTypeScript: "script",
            resource_types.ResourceTypeWorker: "script",
            resource_types.ResourceTypeSharedWorker: "script",
            resource_types.ResourceTypeServiceWorker: "script",
            resource_types.ResourceTypeImage: "image",
            resource_types.ResourceTypeFavicon: "image",
            resource_types.ResourceTypeFontResource: "font",
            resource_types.ResourceTypeMedia: "media",
            resource_types.ResourceTypeObject: "object",
            resource_types.ResourceTypePluginResource: "object",
            resource_types.ResourceTypeXhr: "xmlhttprequest",
            resource_types.ResourceTypeJson: "xmlhttprequest",
            resource_types.ResourceTypePing: "ping",
            resource_types.ResourceTypeWebSocket: "websocket",
            resource_types.ResourceTypeCspReport: "csp_report",
        }
        return mapping.get(resource_type, "other")

    def _log(self, message: str) -> None:
        if self._debug:
            print(f"adblock: {message}", flush=True)


def install_adblocker(profile: QWebEngineProfile) -> AdblockInterceptor | None:
    if os.environ.get("SYSTEM_TRAY_BROWSER_ADBLOCK") == "0":
        return None

    interceptor = AdblockInterceptor(profile)
    profile.setUrlRequestInterceptor(interceptor)
    return interceptor
