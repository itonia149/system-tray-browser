from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QUrl, Qt, Signal
from PySide6.QtGui import QCursor, QKeyEvent
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    DEFAULT_HOME_URL,
    DEFAULT_POPUP_SIZE,
    MIN_POPUP_SIZE,
    MOBILE_USER_AGENT,
    SCREEN_MARGIN,
)


class PopupBrowser(QWidget):
    hidden = Signal()

    def __init__(self, profile: QWebEngineProfile, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self.setObjectName("PopupBrowser")
        self.setWindowTitle("System Tray Browser")

        self.profile = profile
        self.profile.setHttpUserAgent(MOBILE_USER_AGENT)

        self.back_button = self._make_button("<", "Back")
        self.forward_button = self._make_button(">", "Forward")
        self.reload_button = self._make_button("R", "Reload")
        self.address = QLineEdit()
        self.address.setClearButtonEnabled(True)
        self.address.setPlaceholderText("Search or enter address")
        self.address.returnPressed.connect(self.navigate_from_address)

        self.view = QWebEngineView()
        self.view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.page = QWebEnginePage(self.profile, self.view)
        self.view.setPage(self.page)

        self.back_button.clicked.connect(self.view.back)
        self.forward_button.clicked.connect(self.view.forward)
        self.reload_button.clicked.connect(self.view.reload)
        self.view.urlChanged.connect(self._sync_url)
        self.view.loadStarted.connect(self._update_navigation_state)
        self.view.loadFinished.connect(self._update_navigation_state)

        self._build_layout()
        self._apply_style()
        self.setFixedSize(DEFAULT_POPUP_SIZE)

        self.view.load(QUrl(DEFAULT_HOME_URL))
        self._update_navigation_state()

    def show_near(self, anchor: QRect | None = None) -> None:
        screen = self._screen_for_anchor(anchor)
        available = screen.availableGeometry()
        size = self._clamped_size(available)
        position = self._popup_position(anchor, available, size.width(), size.height())

        self.setFixedSize(size)
        self.move(position)
        self.show()
        self.raise_()
        self.activateWindow()
        self.address.setFocus(Qt.FocusReason.PopupFocusReason)

    def reload(self) -> None:
        self.view.reload()

    def navigate_from_address(self) -> None:
        url = QUrl.fromUserInput(self.address.text().strip())
        if url.isValid():
            self.view.load(url)

    def hideEvent(self, event: QEvent) -> None:
        super().hideEvent(event)
        self.hidden.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.WindowDeactivate:
            self.hide()
        return super().event(event)

    def _build_layout(self) -> None:
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(8, 8, 8, 4)
        top_bar.setSpacing(6)
        top_bar.addWidget(self.back_button)
        top_bar.addWidget(self.forward_button)
        top_bar.addWidget(self.reload_button)
        top_bar.addWidget(self.address, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(top_bar)
        root.addWidget(self.view, 1)

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            #PopupBrowser {
                background: #f8f5ee;
                border: 1px solid rgba(30, 27, 20, 0.22);
                border-radius: 14px;
            }
            QLineEdit {
                background: #ffffff;
                border: 1px solid rgba(30, 27, 20, 0.18);
                border-radius: 13px;
                padding: 5px 10px;
                selection-background-color: #275d59;
            }
            QToolButton {
                background: #ebe4d6;
                border: 1px solid rgba(30, 27, 20, 0.12);
                border-radius: 13px;
                min-width: 27px;
                min-height: 27px;
                font-size: 16px;
            }
            QToolButton:hover {
                background: #dfd3bf;
            }
            QToolButton:disabled {
                color: rgba(30, 27, 20, 0.35);
                background: #f0ebe1;
            }
            """
        )

    def _make_button(self, text: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        return button

    def _sync_url(self, url: QUrl) -> None:
        self.address.setText(url.toString())
        self._update_navigation_state()

    def _update_navigation_state(self) -> None:
        history = self.view.history()
        self.back_button.setEnabled(history.canGoBack())
        self.forward_button.setEnabled(history.canGoForward())

    def _screen_for_anchor(self, anchor: QRect | None):
        if anchor and anchor.isValid() and not anchor.isNull():
            screen = QApplication.screenAt(anchor.center())
            if screen:
                return screen

        cursor_screen = QApplication.screenAt(QCursor.pos())
        if cursor_screen:
            return cursor_screen

        return QApplication.primaryScreen()

    def _clamped_size(self, available: QRect):
        max_width = max(240, available.width() - (SCREEN_MARGIN * 2))
        max_height = max(360, available.height() - (SCREEN_MARGIN * 2))
        width = min(DEFAULT_POPUP_SIZE.width(), max_width)
        height = min(DEFAULT_POPUP_SIZE.height(), max_height)

        if max_width >= MIN_POPUP_SIZE.width():
            width = max(width, MIN_POPUP_SIZE.width())
        if max_height >= MIN_POPUP_SIZE.height():
            height = max(height, MIN_POPUP_SIZE.height())

        return DEFAULT_POPUP_SIZE.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio)

    def _popup_position(
        self,
        anchor: QRect | None,
        available: QRect,
        width: int,
        height: int,
    ) -> QPoint:
        if anchor and anchor.isValid() and not anchor.isNull():
            anchor_center = anchor.center()
            x = anchor_center.x() - (width // 2)
            opens_upward = anchor_center.y() >= available.center().y()
            y = anchor.top() - height - SCREEN_MARGIN if opens_upward else anchor.bottom() + SCREEN_MARGIN
        else:
            cursor = QCursor.pos()
            x = cursor.x() - width
            y = cursor.y() - height

        x = min(max(x, available.left() + SCREEN_MARGIN), available.right() - width - SCREEN_MARGIN)
        y = min(max(y, available.top() + SCREEN_MARGIN), available.bottom() - height - SCREEN_MARGIN)
        return QPoint(x, y)
