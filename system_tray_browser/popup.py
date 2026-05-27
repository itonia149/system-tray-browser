from __future__ import annotations

import os
import time
from dataclasses import dataclass
from enum import Enum
from urllib.parse import quote_plus

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QEasingCurve,
    QRect,
    QRectF,
    QSize,
    QTimer,
    QUrl,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QEnterEvent,
    QKeyEvent,
    QMouseEvent,
    QPainterPath,
    QPalette,
    QRegion,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWebEngineCore import (
    QWebEngineFullScreenRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    DEFAULT_HOME_URL,
    DEFAULT_POPUP_SIZE,
    DEFAULT_SEARCH_URL,
    MIN_POPUP_SIZE,
    SCREEN_MARGIN,
)

CHROME_MARGIN = 0
PANEL_GAP = 8
PANEL_OPEN_GAP = 24
FALLBACK_PANEL_THICKNESS = 48
OPEN_ANIMATION_MS = 140
PANEL_RADIUS = 18
EDGE_CENTER_BAND = 0.10
MAX_WIDGET_SIZE = 16_777_215
BOOKMARKS: tuple[tuple[str, str], ...] = (
    ("Facebook", "https://www.facebook.com/"),
    ("X", "https://x.com/"),
    ("Reddit", "https://www.reddit.com/"),
    ("Instagram", "https://www.instagram.com/"),
)


class PanelEdge(Enum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


@dataclass(frozen=True)
class PanelPlacement:
    position: QPoint
    edge: PanelEdge


class BrowserView(QWebEngineView):
    interactionStarted = Signal()

    def enterEvent(self, event: QEnterEvent) -> None:
        self.interactionStarted.emit()
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().enterEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.interactionStarted.emit()
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        self.interactionStarted.emit()
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._scroll_from_wheel(event)
        event.accept()

    def _scroll_from_wheel(self, event: QWheelEvent) -> None:
        local_position = event.position().toPoint()
        delta = event.pixelDelta()
        if delta.isNull():
            delta = event.angleDelta()

        scroll_x = -delta.x()
        scroll_y = -delta.y()
        if scroll_x == 0 and scroll_y == 0:
            return

        script = f"""
        (() => {{
            const x = {local_position.x()};
            const y = {local_position.y()};
            const dx = {scroll_x};
            const dy = {scroll_y};
            const canScroll = (element, axis) => {{
                if (!element || element === document.body || element === document.documentElement) {{
                    return false;
                }}
                const style = window.getComputedStyle(element);
                const overflow = axis === "y" ? style.overflowY : style.overflowX;
                if (!/(auto|scroll|overlay)/.test(overflow)) {{
                    return false;
                }}
                return axis === "y"
                    ? element.scrollHeight > element.clientHeight
                    : element.scrollWidth > element.clientWidth;
            }};

            for (let element = document.elementFromPoint(x, y); element; element = element.parentElement) {{
                const scrollsY = Math.abs(dy) > 0 && canScroll(element, "y");
                const scrollsX = Math.abs(dx) > 0 && canScroll(element, "x");
                if (scrollsY || scrollsX) {{
                    element.scrollBy(dx, dy);
                    return true;
                }}
            }}

            window.scrollBy(dx, dy);
            return true;
        }})();
        """
        self.page().runJavaScript(script)


class PopupBrowser(QWidget):
    hidden = Signal()

    def __init__(self, profile: QWebEngineProfile, parent: QWidget | None = None) -> None:
        super().__init__(parent, self._window_flags())
        self.setObjectName("PopupBrowser")
        self.setWindowTitle("System Tray Browser")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAutoFillBackground(True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._opened_at = 0.0
        self._open_animation: QPropertyAnimation | None = None
        self._fullscreen_restore_geometry: QRect | None = None
        self._fullscreen_restore_surface_size: QSize | None = None

        self.profile = profile

        self.back_button = self._make_button(
            "Back",
            QStyle.StandardPixmap.SP_ArrowBack,
        )
        self.forward_button = self._make_button(
            "Forward",
            QStyle.StandardPixmap.SP_ArrowForward,
        )
        self.reload_button = self._make_button(
            "Reload",
            QStyle.StandardPixmap.SP_BrowserReload,
        )

        # Keep the bar simple like Qt's WebEngine examples, with a browser-like
        # search fallback layered on top of QUrl.fromUserInput().
        self.address = QLineEdit()
        self.address.setClearButtonEnabled(True)
        self.address.setMinimumHeight(34)
        self.address.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.address.setPlaceholderText("Search or enter a URL")
        self.address.returnPressed.connect(self.navigate_from_address)
        self.address.installEventFilter(self)
        self.bookmark_buttons = [
            self._make_bookmark_button(label, url) for label, url in BOOKMARKS
        ]

        self.view = BrowserView()
        self.view.setObjectName("BrowserView")
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.view.interactionStarted.connect(self._activate_for_input)
        self.page = QWebEnginePage(self.profile, self.view)
        self.view.setPage(self.page)
        self._configure_media_settings(self.profile.settings())
        self._configure_media_settings(self.page.settings())

        self.back_button.clicked.connect(self.view.back)
        self.forward_button.clicked.connect(self.view.forward)
        self.reload_button.clicked.connect(self.view.reload)
        self.view.urlChanged.connect(self._sync_url)
        self.view.loadStarted.connect(self._update_navigation_state)
        self.view.loadFinished.connect(self._update_navigation_state)
        self.page.fullScreenRequested.connect(self._handle_fullscreen_request)
        self.page.featurePermissionRequested.connect(
            self._handle_feature_permission_request
        )

        self.surface = QFrame()
        self.surface.setObjectName("PanelSurface")
        self.surface.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._build_layout()
        self._apply_style()

        self.view.load(QUrl(DEFAULT_HOME_URL))
        self._update_navigation_state()

    def show_near(
        self,
        anchor: QRect | None = None,
        fallback_point: QPoint | None = None,
    ) -> None:
        screen = self._screen_for_anchor(anchor, fallback_point)
        screen_geometry = screen.geometry()
        reported_available = screen.availableGeometry()
        activation_point = self._activation_point(anchor, fallback_point)
        edge = self._activation_edge(
            activation_point,
            screen_geometry,
            reported_available,
        )
        available = self._safe_popup_geometry(
            activation_point,
            edge,
            anchor,
            screen_geometry,
            reported_available,
        )

        content_size = self._clamped_content_size(available)
        outer_size = self._outer_size(content_size)
        placement = self._edge_placement(
            activation_point,
            edge,
            available,
            outer_size,
        )

        self._log_placement(
            anchor,
            fallback_point,
            screen_geometry,
            reported_available,
            available,
            placement,
            activation_point,
        )

        self.surface.setFixedSize(content_size)
        self.setFixedSize(outer_size)
        self._apply_window_mask()
        self.move(placement.position)
        self._opened_at = time.monotonic()
        self.setWindowOpacity(1.0)
        self.show()
        self._apply_window_mask()
        self._activate_for_input()
        self._animate_open(placement)
        QTimer.singleShot(0, self._apply_window_mask)
        QTimer.singleShot(80, self._focus_address)

    def reload(self) -> None:
        self.view.reload()

    def navigate_from_address(self) -> None:
        url = self._url_for_address_text(self.address.text())
        if url.isValid():
            self.view.load(url)
            self.view.setFocus(Qt.FocusReason.OtherFocusReason)

    def hideEvent(self, event: QEvent) -> None:
        super().hideEvent(event)
        self.hidden.emit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_window_mask()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (
            event.key() == Qt.Key.Key_Escape
            and self._fullscreen_restore_geometry is not None
        ):
            self._leave_web_fullscreen()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowDeactivate:
            QTimer.singleShot(90, self._hide_if_inactive)
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            QTimer.singleShot(0, self._apply_style)
        return super().event(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.address and event.type() == QEvent.Type.MouseButtonPress:
            self._activate_for_input()
            QTimer.singleShot(0, self._focus_address)
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._activate_for_input()
        super().mousePressEvent(event)

    def _build_layout(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(CHROME_MARGIN, CHROME_MARGIN, CHROME_MARGIN, CHROME_MARGIN)
        root.setSpacing(0)
        root.addWidget(self.surface)

        panel_layout = QVBoxLayout(self.surface)
        panel_layout.setContentsMargins(1, 1, 1, 1)
        panel_layout.setSpacing(0)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(10, 10, 10, 8)
        top_bar.setSpacing(7)
        top_bar.addWidget(self.back_button)
        top_bar.addWidget(self.forward_button)
        top_bar.addWidget(self.reload_button)
        top_bar.addWidget(self.address, 1)

        panel_layout.addLayout(top_bar)

        bookmark_bar = QHBoxLayout()
        bookmark_bar.setContentsMargins(10, 0, 10, 9)
        bookmark_bar.setSpacing(7)
        for button in self.bookmark_buttons:
            bookmark_bar.addWidget(button)
        bookmark_bar.addStretch(1)

        panel_layout.addLayout(bookmark_bar)
        panel_layout.addWidget(self.view, 1)

    def _apply_style(self) -> None:
        chrome = self._chrome_colors()

        self.setStyleSheet(
            f"""
            #PopupBrowser {{
                background: {self._css_color(chrome["surface"])};
                border: 0;
            }}
            #PanelSurface {{
                background: {self._css_color(chrome["surface"])};
                border: 1px solid {self._css_color(chrome["border"])};
                border-radius: {PANEL_RADIUS}px;
            }}
            QLineEdit {{
                background: {self._css_color(chrome["field"])};
                border: 1px solid {self._css_color(chrome["field_border"])};
                border-radius: 17px;
                color: {self._css_color(chrome["text"])};
                padding: 6px 13px;
                placeholder-text-color: {self._css_color(chrome["muted_text"])};
                selection-background-color: {self._css_color(chrome["highlight"])};
                selection-color: {self._css_color(chrome["highlighted_text"])};
            }}
            QLineEdit:focus {{
                border: 1px solid {self._css_color(chrome["highlight"])};
            }}
            QToolButton {{
                background: {self._css_color(chrome["button"])};
                border: 1px solid {self._css_color(chrome["button_border"])};
                border-radius: 16px;
                color: {self._css_color(chrome["button_text"])};
                min-width: 31px;
                min-height: 31px;
            }}
            QToolButton:hover {{
                background: {self._css_color(chrome["button_hover"])};
            }}
            QToolButton:pressed {{
                background: {self._css_color(chrome["button_pressed"])};
            }}
            QToolButton:disabled {{
                color: {self._css_color(chrome["disabled_text"])};
                background: {self._css_color(chrome["disabled_button"])};
            }}
            QToolButton#BookmarkButton {{
                background: {self._css_color(chrome["bookmark"])};
                border: 1px solid {self._css_color(chrome["button_border"])};
                border-radius: 13px;
                color: {self._css_color(chrome["button_text"])};
                font-size: 12px;
                font-weight: 600;
                min-height: 25px;
                min-width: 0;
                padding: 2px 10px;
            }}
            QToolButton#BookmarkButton:hover {{
                background: {self._css_color(chrome["bookmark_hover"])};
            }}
            QToolButton#BookmarkButton:pressed {{
                background: {self._css_color(chrome["bookmark_pressed"])};
            }}
            #BrowserView {{
                background: {self._css_color(chrome["field"])};
            }}
            """
        )

    def _apply_window_mask(self) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return

        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), PANEL_RADIUS, PANEL_RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

        surface_path = QPainterPath()
        surface_path.addRoundedRect(QRectF(self.surface.rect()), PANEL_RADIUS, PANEL_RADIUS)
        self.surface.setMask(QRegion(surface_path.toFillPolygon().toPolygon()))

    def _configure_media_settings(self, settings: QWebEngineSettings) -> None:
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

    def _handle_fullscreen_request(
        self,
        request: QWebEngineFullScreenRequest,
    ) -> None:
        request.accept()
        if request.toggleOn():
            self._enter_web_fullscreen()
        else:
            self._leave_web_fullscreen()

    def _enter_web_fullscreen(self) -> None:
        if self._fullscreen_restore_geometry is None:
            self._fullscreen_restore_geometry = self.geometry()
            self._fullscreen_restore_surface_size = self.surface.size()

        self.setMinimumSize(0, 0)
        self.setMaximumSize(MAX_WIDGET_SIZE, MAX_WIDGET_SIZE)
        self.surface.setMinimumSize(0, 0)
        self.surface.setMaximumSize(MAX_WIDGET_SIZE, MAX_WIDGET_SIZE)
        self.surface.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.showFullScreen()
        self._apply_window_mask()

    def _leave_web_fullscreen(self) -> None:
        if self._fullscreen_restore_geometry is None:
            return

        restore_geometry = QRect(self._fullscreen_restore_geometry)
        restore_surface_size = QSize(
            self._fullscreen_restore_surface_size or restore_geometry.size()
        )
        self._fullscreen_restore_geometry = None
        self._fullscreen_restore_surface_size = None

        self.showNormal()
        self.setFixedSize(restore_geometry.size())
        self.surface.setFixedSize(restore_surface_size)
        self.setGeometry(restore_geometry)
        self._apply_window_mask()

    def _handle_feature_permission_request(
        self,
        security_origin: QUrl,
        feature: QWebEnginePage.Feature,
    ) -> None:
        grant_features = {
            QWebEnginePage.Feature.DesktopAudioVideoCapture,
            QWebEnginePage.Feature.DesktopVideoCapture,
            QWebEnginePage.Feature.MediaAudioCapture,
            QWebEnginePage.Feature.MediaAudioVideoCapture,
            QWebEnginePage.Feature.MediaVideoCapture,
            QWebEnginePage.Feature.MouseLock,
        }
        policy = (
            QWebEnginePage.PermissionPolicy.PermissionGrantedByUser
            if feature in grant_features
            else QWebEnginePage.PermissionPolicy.PermissionUnknown
        )
        self.page.setFeaturePermission(security_origin, feature, policy)

    def _chrome_colors(self) -> dict[str, QColor]:
        palette = QApplication.palette()
        dark_theme = self._theme_is_dark(palette)
        highlight = palette.color(QPalette.ColorRole.Highlight)
        highlighted_text = palette.color(QPalette.ColorRole.HighlightedText)

        if dark_theme:
            surface = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Window),
                QColor(31, 35, 41),
                dark=True,
            )
            field = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Base),
                self._blend(surface, QColor(0, 0, 0), 0.34),
                dark=True,
            )
            button = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Button),
                self._blend(surface, QColor(255, 255, 255), 0.08),
                dark=True,
            )
            text = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Text),
                QColor(238, 241, 245),
                dark=False,
            )
            button_text = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.ButtonText),
                text,
                dark=False,
            )
        else:
            surface = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Window),
                QColor(244, 247, 250),
                dark=False,
            )
            field = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Base),
                QColor(255, 255, 255),
                dark=False,
            )
            button = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Button),
                self._blend(surface, QColor(0, 0, 0), 0.06),
                dark=False,
            )
            text = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.Text),
                QColor(25, 29, 34),
                dark=True,
            )
            button_text = self._themed_or_fallback(
                palette.color(QPalette.ColorRole.ButtonText),
                text,
                dark=True,
            )

        border_source = QColor(255, 255, 255) if dark_theme else QColor(0, 0, 0)
        return {
            "surface": surface,
            "field": field,
            "field_border": self._blend(field, highlight, 0.22),
            "button": button,
            "button_hover": self._hover_color(button),
            "button_pressed": self._pressed_color(button),
            "bookmark": self._blend(button, highlight, 0.08),
            "bookmark_hover": self._blend(button, highlight, 0.16),
            "bookmark_pressed": self._blend(button, highlight, 0.24),
            "button_border": self._blend(button, border_source, 0.18),
            "text": text,
            "muted_text": self._blend(text, surface, 0.42),
            "button_text": button_text,
            "disabled_text": self._blend(button_text, surface, 0.62),
            "disabled_button": self._blend(button, surface, 0.55),
            "highlight": highlight,
            "highlighted_text": highlighted_text,
            "border": self._blend(surface, border_source, 0.26),
        }

    def _css_color(self, color: QColor) -> str:
        return f"rgb({color.red()}, {color.green()}, {color.blue()})"

    def _hover_color(self, color: QColor) -> QColor:
        return color.lighter(118) if self._is_dark(color) else color.darker(104)

    def _pressed_color(self, color: QColor) -> QColor:
        return color.lighter(130) if self._is_dark(color) else color.darker(112)

    def _theme_is_dark(self, palette: QPalette) -> bool:
        color_scheme = QApplication.styleHints().colorScheme()
        if color_scheme == Qt.ColorScheme.Dark:
            return True
        if color_scheme == Qt.ColorScheme.Light:
            return False
        return self._is_dark(palette.color(QPalette.ColorRole.Window))

    def _themed_or_fallback(self, color: QColor, fallback: QColor, *, dark: bool) -> QColor:
        return color if self._is_dark(color) == dark else fallback

    def _blend(self, first: QColor, second: QColor, amount: float) -> QColor:
        amount = self._clamp_float(amount, 0.0, 1.0)
        remaining = 1.0 - amount
        return QColor(
            round((first.red() * remaining) + (second.red() * amount)),
            round((first.green() * remaining) + (second.green() * amount)),
            round((first.blue() * remaining) + (second.blue() * amount)),
        )

    def _is_dark(self, color: QColor) -> bool:
        luminance = color.red() * 0.299 + color.green() * 0.587 + color.blue() * 0.114
        return luminance < 128

    def _make_button(
        self,
        tooltip: str,
        icon: QStyle.StandardPixmap,
    ) -> QToolButton:
        button = QToolButton()
        button.setIcon(QApplication.style().standardIcon(icon))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setAutoRaise(False)
        button.setFixedSize(32, 32)
        return button

    def _make_bookmark_button(self, label: str, url: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("BookmarkButton")
        button.setText(label)
        button.setToolTip(url)
        button.setAccessibleName(f"Open {label}")
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setAutoRaise(False)
        button.clicked.connect(
            lambda checked=False, bookmark_url=url: self._open_bookmark(bookmark_url)
        )
        return button

    def _open_bookmark(self, url: str) -> None:
        self.view.load(QUrl(url))
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)

    def _window_flags(self) -> Qt.WindowType:
        return (
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.CustomizeWindowHint
        )

    def _activate_for_input(self) -> None:
        self.raise_()
        self.activateWindow()
        handle = self.windowHandle()
        if handle:
            handle.requestActivate()

    def _focus_address(self) -> None:
        self._activate_for_input()
        self.address.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.address.selectAll()

    def _hide_if_inactive(self) -> None:
        if time.monotonic() - self._opened_at < 0.35:
            return
        if self.isActiveWindow() or self._has_internal_focus():
            return
        self.hide()

    def _sync_url(self, url: QUrl) -> None:
        if self.address.hasFocus() and self.address.isModified():
            return
        self.address.setText(url.toString())
        self.address.setCursorPosition(0)
        self.address.setModified(False)
        self._update_navigation_state()

    def _has_valid_anchor(self, anchor: QRect | None) -> bool:
        return bool(anchor and anchor.isValid() and not anchor.isNull())

    def _url_for_address_text(self, text: str) -> QUrl:
        value = text.strip()
        if not value:
            return QUrl()

        if self._looks_like_url(value):
            return QUrl.fromUserInput(value)

        return QUrl(DEFAULT_SEARCH_URL.format(query=quote_plus(value)))

    def _looks_like_url(self, value: str) -> bool:
        lower_value = value.lower()
        if "://" in value or lower_value.startswith(("about:", "data:", "file:")):
            return True
        if any(character.isspace() for character in value):
            return False

        host_candidate = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        lower_host = host_candidate.lower()
        return (
            "." in host_candidate
            or ":" in host_candidate
            or lower_host == "localhost"
            or lower_host.startswith("localhost:")
        )

    def _update_navigation_state(self) -> None:
        history = self.view.history()
        self.back_button.setEnabled(history.canGoBack())
        self.forward_button.setEnabled(history.canGoForward())

    def _has_internal_focus(self) -> bool:
        focus_widget = QApplication.focusWidget()
        return bool(
            focus_widget
            and (focus_widget is self or self.isAncestorOf(focus_widget))
        )

    def _screen_for_anchor(self, anchor: QRect | None, fallback_point: QPoint | None):
        if anchor and anchor.isValid() and not anchor.isNull():
            screen = QApplication.screenAt(anchor.center())
            if screen:
                return screen

        if fallback_point:
            screen = QApplication.screenAt(fallback_point)
            if screen:
                return screen

        cursor_screen = QApplication.screenAt(QCursor.pos())
        if cursor_screen:
            return cursor_screen

        return QApplication.primaryScreen()

    def _clamped_content_size(self, available: QRect) -> QSize:
        max_width = max(240, available.width() - (SCREEN_MARGIN * 2) - (CHROME_MARGIN * 2))
        max_height = max(360, available.height() - (SCREEN_MARGIN * 2) - (CHROME_MARGIN * 2))
        width = min(DEFAULT_POPUP_SIZE.width(), max_width)
        height = min(DEFAULT_POPUP_SIZE.height(), max_height)

        if max_width >= MIN_POPUP_SIZE.width():
            width = max(width, MIN_POPUP_SIZE.width())
        if max_height >= MIN_POPUP_SIZE.height():
            height = max(height, MIN_POPUP_SIZE.height())

        return QSize(width, height)

    def _outer_size(self, content_size: QSize) -> QSize:
        return QSize(
            content_size.width() + (CHROME_MARGIN * 2),
            content_size.height() + (CHROME_MARGIN * 2),
        )

    def _activation_point(
        self,
        anchor: QRect | None,
        fallback_point: QPoint | None,
    ) -> QPoint:
        if self._has_valid_anchor(anchor):
            return anchor.center()
        return fallback_point or QCursor.pos()

    def _activation_edge(
        self,
        point: QPoint,
        screen_geometry: QRect,
        available: QRect,
    ) -> PanelEdge:
        outside_edge = self._edge_outside_available(point, available)
        if outside_edge:
            return outside_edge
        return self._nearest_screen_edge(point, screen_geometry)

    def _safe_popup_geometry(
        self,
        point: QPoint,
        edge: PanelEdge,
        anchor: QRect | None,
        screen_geometry: QRect,
        reported_available: QRect,
    ) -> QRect:
        safe = self._base_available_geometry(screen_geometry, reported_available)
        thickness = self._edge_panel_thickness(
            edge,
            point,
            anchor,
            screen_geometry,
            reported_available,
        )

        if edge == PanelEdge.TOP:
            safe.setTop(max(safe.top(), screen_geometry.top() + thickness))
        elif edge == PanelEdge.BOTTOM:
            safe.setBottom(min(safe.bottom(), screen_geometry.bottom() - thickness))
        elif edge == PanelEdge.LEFT:
            safe.setLeft(max(safe.left(), screen_geometry.left() + thickness))
        elif edge == PanelEdge.RIGHT:
            safe.setRight(min(safe.right(), screen_geometry.right() - thickness))

        safe = safe.intersected(screen_geometry)
        if safe.isValid() and not safe.isNull():
            return safe
        return QRect(screen_geometry)

    def _base_available_geometry(
        self,
        screen_geometry: QRect,
        reported_available: QRect,
    ) -> QRect:
        if reported_available.isValid() and not reported_available.isNull():
            available = reported_available.intersected(screen_geometry)
            if available.isValid() and not available.isNull():
                return available
        return QRect(screen_geometry)

    def _edge_panel_thickness(
        self,
        edge: PanelEdge,
        point: QPoint,
        anchor: QRect | None,
        screen_geometry: QRect,
        available: QRect,
    ) -> int:
        reserved = self._reserved_thickness(edge, screen_geometry, available)
        observed = self._edge_observed_thickness(edge, point, anchor, screen_geometry)
        if reserved > PANEL_GAP:
            return max(reserved, observed)
        return max(FALLBACK_PANEL_THICKNESS, observed)

    def _edge_observed_thickness(
        self,
        edge: PanelEdge,
        point: QPoint,
        anchor: QRect | None,
        screen_geometry: QRect,
    ) -> int:
        if self._has_valid_anchor(anchor):
            if edge == PanelEdge.TOP:
                return max(0, anchor.bottom() - screen_geometry.top() + 1)
            if edge == PanelEdge.BOTTOM:
                return max(0, screen_geometry.bottom() - anchor.top() + 1)
            if edge == PanelEdge.LEFT:
                return max(0, anchor.right() - screen_geometry.left() + 1)
            return max(0, screen_geometry.right() - anchor.left() + 1)

        if edge == PanelEdge.TOP:
            return max(0, point.y() - screen_geometry.top() + 1)
        if edge == PanelEdge.BOTTOM:
            return max(0, screen_geometry.bottom() - point.y() + 1)
        if edge == PanelEdge.LEFT:
            return max(0, point.x() - screen_geometry.left() + 1)
        return max(0, screen_geometry.right() - point.x() + 1)

    def _edge_placement(
        self,
        point: QPoint,
        edge: PanelEdge,
        available: QRect,
        outer_size: QSize,
    ) -> PanelPlacement:
        minimum_x = available.left() + PANEL_OPEN_GAP
        maximum_x = available.right() - outer_size.width() - PANEL_OPEN_GAP
        minimum_y = available.top() + PANEL_OPEN_GAP
        maximum_y = available.bottom() - outer_size.height() - PANEL_OPEN_GAP

        if edge in (PanelEdge.TOP, PanelEdge.BOTTOM):
            x = self._axis_origin(
                point.x(),
                available.left(),
                available.width(),
                outer_size.width(),
            )
            y = minimum_y if edge == PanelEdge.TOP else maximum_y
        else:
            x = minimum_x if edge == PanelEdge.LEFT else maximum_x
            y = self._axis_origin(
                point.y(),
                available.top(),
                available.height(),
                outer_size.height(),
            )

        return PanelPlacement(
            QPoint(
                self._clamp(x, minimum_x, maximum_x),
                self._clamp(y, minimum_y, maximum_y),
            ),
            edge,
        )

    def _axis_origin(
        self,
        value: int,
        start: int,
        span: int,
        size: int,
    ) -> int:
        ratio = self._ratio(value, start, span)
        minimum = start + PANEL_OPEN_GAP
        maximum = start + span - size - PANEL_OPEN_GAP
        center = start + ((span - size) // 2)

        if ratio < 0.5 - EDGE_CENTER_BAND:
            return minimum
        if ratio > 0.5 + EDGE_CENTER_BAND:
            return maximum
        return center

    def _ratio(self, value: int, start: int, span: int) -> float:
        if span <= 0:
            return 0.0
        return self._clamp_float((value - start) / span, 0.0, 1.0)

    def _reserved_thickness(
        self,
        edge: PanelEdge,
        screen_geometry: QRect,
        available: QRect,
    ) -> int:
        if edge == PanelEdge.TOP:
            return max(0, available.top() - screen_geometry.top())
        if edge == PanelEdge.BOTTOM:
            return max(0, screen_geometry.bottom() - available.bottom())
        if edge == PanelEdge.LEFT:
            return max(0, available.left() - screen_geometry.left())
        return max(0, screen_geometry.right() - available.right())

    def _edge_outside_available(self, point: QPoint, available: QRect) -> PanelEdge | None:
        if point.y() < available.top():
            return PanelEdge.TOP
        if point.y() > available.bottom():
            return PanelEdge.BOTTOM
        if point.x() < available.left():
            return PanelEdge.LEFT
        if point.x() > available.right():
            return PanelEdge.RIGHT
        return None

    def _nearest_screen_edge(self, point: QPoint, geometry: QRect) -> PanelEdge:
        distances = {
            PanelEdge.TOP: abs(point.y() - geometry.top()),
            PanelEdge.BOTTOM: abs(geometry.bottom() - point.y()),
            PanelEdge.LEFT: abs(point.x() - geometry.left()),
            PanelEdge.RIGHT: abs(geometry.right() - point.x()),
        }
        return min(distances, key=distances.get)

    def _animate_open(self, placement: PanelPlacement) -> None:
        start_position = placement.position + self._animation_offset(placement.edge)
        self.move(start_position)

        position_animation = QPropertyAnimation(self, b"pos", self)
        position_animation.setDuration(OPEN_ANIMATION_MS)
        position_animation.setStartValue(start_position)
        position_animation.setEndValue(placement.position)
        position_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._open_animation = position_animation
        position_animation.start()

    def _animation_offset(self, edge: PanelEdge) -> QPoint:
        if edge == PanelEdge.TOP:
            return QPoint(0, 10)
        if edge == PanelEdge.LEFT:
            return QPoint(10, 0)
        if edge == PanelEdge.RIGHT:
            return QPoint(-10, 0)
        return QPoint(0, -10)

    def _clamp(self, value: int, minimum: int, maximum: int) -> int:
        if maximum < minimum:
            return minimum
        return min(max(value, minimum), maximum)

    def _clamp_float(self, value: float, minimum: float, maximum: float) -> float:
        if maximum < minimum:
            return minimum
        return min(max(value, minimum), maximum)

    def _log_placement(
        self,
        anchor: QRect | None,
        fallback_point: QPoint | None,
        screen_geometry: QRect,
        reported_available: QRect,
        safe_available: QRect,
        placement: PanelPlacement,
        activation_point: QPoint,
    ) -> None:
        if not os.environ.get("SYSTEM_TRAY_BROWSER_DEBUG_PLACEMENT"):
            return

        print(
            "placement:",
            f"anchor={anchor}",
            f"fallback={fallback_point}",
            f"screen={screen_geometry}",
            f"reported_available={reported_available}",
            f"safe_available={safe_available}",
            f"activation={activation_point}",
            f"edge={placement.edge.value}",
            f"position={placement.position}",
            flush=True,
        )
