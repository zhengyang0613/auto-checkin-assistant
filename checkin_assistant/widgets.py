"""界面基础组件（卡片、标题、按钮状态等）."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)


def repolish(widget) -> None:
    """动态属性变化后刷新样式（如 badge 的 kind、按钮的 state）."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def make_button(text: str, primary: bool = False, danger: bool = False) -> QPushButton:
    btn = QPushButton(text)
    if primary:
        btn.setObjectName("primary")
    elif danger:
        btn.setObjectName("danger")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def set_done(btn: QPushButton, done: bool) -> None:
    btn.setProperty("done", "true" if done else "false")
    btn.style().unpolish(btn)
    btn.style().polish(btn)


def make_card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    return frame, layout


def make_page_header(title: str, subtitle: str) -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    s = QLabel(subtitle)
    s.setObjectName("pageSubtitle")
    s.setWordWrap(True)
    layout.addWidget(t)
    layout.addWidget(s)
    return box


def make_label(text: str, object_name: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    if object_name:
        label.setObjectName(object_name)
    label.setWordWrap(wrap)
    return label


def make_section_card(title: str, subtitle: str = "") -> QWidget:
    """卡片内的小节标题（sectionTitle + 可选 sectionSubtitle）."""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("sectionTitle")
    layout.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("sectionSubtitle")
        s.setWordWrap(True)
        layout.addWidget(s)
    return box


def hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Plain)
    line.setStyleSheet("background:#EDF1F7;border:none;max-height:1px;")
    return line


def hbox(*widgets, stretch_end: bool = True, spacing: int = 8) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        if w is None:
            row.addStretch(1)
        else:
            row.addWidget(w)
    if stretch_end:
        row.addStretch(1)
    return row


def link_button(text: str, danger: bool = False) -> QPushButton:
    """表格操作列用的文字链接按钮（透明底、主色字）."""
    btn = QPushButton(text)
    btn.setObjectName("linkDanger" if danger else "linkBtn")
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


class ToggleSwitch(QAbstractButton):
    """iOS 风格开关（计划任务启用/停用）."""

    def __init__(self, parent: QWidget | None = None, width: int = 42, height: int = 24):
        super().__init__(parent)
        self._w = width
        self._h = height
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(width, height)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._w, self._h)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        checked = self.isChecked()
        if not self.isEnabled():
            track = QColor("#BFD2F5") if checked else QColor("#E5E9F0")
        else:
            track = QColor("#2563EB") if checked else QColor("#CBD5E1")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        radius = self._h / 2
        painter.drawRoundedRect(QRectF(0, 0, self._w, self._h), radius, radius)
        knob = self._h - 6
        x = self._w - knob - 3 if checked else 3
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, 3, knob, knob))
        painter.end()
