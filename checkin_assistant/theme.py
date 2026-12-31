"""主题：Fusion 风格 + 原版 QSS + Microsoft YaHei 字体 + 程序图标."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from .paths import resource_path


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei")
    font.setPointSize(10)
    app.setFont(font)
    try:
        import checkin_assistant.rc_icons  # noqa: F401  (注册 :/icons/*.svg 资源)
    except Exception:
        pass
    qss = resource_path("theme.qss").read_text(encoding="utf-8")
    app.setStyleSheet(qss)


def make_app_icon(size: int = 64) -> QIcon:
    """程序图标：主色圆角方块 + 白色「签」字（不依赖外部图片资源）。"""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2563EB"))
    radius = size * 0.22
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Microsoft YaHei")
    font.setBold(True)
    font.setPixelSize(int(size * 0.56))
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), int(Qt.AlignmentFlag.AlignCenter), "签")
    painter.end()
    return QIcon(pix)
