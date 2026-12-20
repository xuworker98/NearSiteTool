"""通用界面组件：第四轮定稿视觉规范、圆角控件、编号分组、文件选择行、状态栏文案。

设计口径（去 AI 味、一次定稿）：
1. 白底 + 中性灰阶 + 单一蓝色强调，蓝色只用于主按钮/选中/进度；
2. 字重分层：仅编号分组标题、选项卡名、按钮文字、帮助目录项加粗；
   **所有行首标签与参数文字一律常规字重**（用户红框口径，第五轮纠正）；
3. 圆角收敛为两档：容器 6px、控件 4px；滚动条 8px 方形滑块；
4. 下拉框不显示任何箭头图形，弹窗行为完全不变；宽度按最长选项文本量测；
5. 复选框/单选框 indicator 由图片绘制选中态，单选选中态不再叠加 QSS 外框；
6. 分组按内容自然高度贴顶，多余留白沉底（垂直 Fixed 策略 + 末尾 stretch）。
"""
from __future__ import annotations

import base64
import os
import tempfile

from PySide6.QtGui import QIcon, QPixmap, QFontMetrics
from PySide6.QtWidgets import (QGroupBox, QVBoxLayout, QHBoxLayout, QLabel,
                              QLineEdit, QPushButton, QComboBox, QSizePolicy, QRadioButton)

APP_NAME = "通信批量站距、站轨距计算工具（NearSiteTool）"
STATUS_RIGHT = "关注【通信民工】公众号 | QQ：853665220"

BLUE = "#0D84E8"

# 12×12 白色勾（216 字节），内嵌 base64，运行时落到系统临时目录一次；
# 打包 onefile 后仍不依赖外部图片。
_CHECK_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAwAAAAMCAYAAABWdVznAAAAn0lEQVR4nLXRuw0CQQwE0ONXAg0QEkKARIhE"
    "TgPUADkd0AntkJCTkQAZZA+tzivdnY5PwkjWWvJ4xvYWxQ9Ar/gL0ImYo18tdJNt1RqDeHdKbN+pdrMaF"
    "kE+YZbcMmmCA1aVxinuuGCYxXJxE0oPjDHCFbfUGJxyhxghLbYMwhlHPJNz61mzVcyZsa4ptyybr7JP8"
    "ZHcdGrm35pq/9HEC6NTxMpGkPWlAAAAAElFTkSuQmCC"
)
_CHECK_BYTES = 216

# 12×12 选中态圆环蓝点（479 字节）：Qt QSS 对 indicator 的 border-radius 支持不稳定，
# 单选圆点改由图片保证形状，避免渲染成蓝色方块。
_RADIO_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAwAAAAMCAYAAABWdVznAAABpklEQVR4nG2SQUhUURSGv/feDKPjpJQLhdo"
    "ouBMJ1BBcFLhJl0GkEEKrQGiTTgiBi5YJLg1pIYygCw3aWS5ESGxECVxEYdCA48zC8mWj82Z87807cu+"
    "bERf+cLjnnPvfy/3/cw0REYBAwDRUBo4nVAK4EQsbImBU9yJXyesZl+nNM9JZj4pAV0uEF30NPOmsu+"
    "SYtWRu12Hg3V/2jytM9Dcw9SBB2YfheZtXa6eaoy5BPWkjcy4kczK+WlClpLOuDoXZ7aIwnpP3u46u9"
    "YGHKVs6Zo50Y/TDiTCZ1zGy/E/3hhZsaZs5knNfxCy6wtesy7OeODs5j9SOw60mU8fStxLpQ4+xe3Eyx"
    "z6/bT/UoBypi1RtuAYxK9zzAjATMYOu1giLew69t6OMdNdj/w+wCwGP79bTdydKas+hpdGi/aYVil75X"
    "hJe5rRAha0DV4fCp19lbcibjdNQdCXQqyQ/F7Qbgwu2fPxRktX9sjxdORGSeXm0aEvZD0RxDUW+Oou3X"
    "4paHAKtjRbPe+O8vp8galYnXvsatfGr4ucfHz+Ajmbr0gzVV9kF5WMW+3f8FsEAAAAASUVORK5CYII="
)
_RADIO_BYTES = 479

QSS = """
QWidget {
    font-family: "Microsoft YaHei", "微软雅黑", sans-serif;
    font-size: 13px; color: #243040; background: #FFFFFF;
}
QMainWindow, QTabWidget, QStatusBar, QGroupBox, QTextBrowser, QListWidget { background: #FFFFFF; }
QTabWidget::pane { border: none; top: -1px; background: #FFFFFF; }
QTabBar::tab {
    background: #F5F7FA; border: 1px solid #E2E8F0; border-bottom: none;
    border-top-left-radius: 6px; border-top-right-radius: 6px;
    padding: 8px 18px; margin-right: 3px;
    color: #5A6676; font-size: 13px; font-weight: 700;
}
QTabBar::tab:hover { background: #EEF3F9; }
QTabBar::tab:selected {
    background: #FFFFFF; color: #0D84E8; font-weight: 700;
    border: 1px solid #E2E8F0; border-bottom: 2px solid #0D84E8;
}
QGroupBox {
    border: 1px solid #E2E8F0; border-radius: 6px;
    margin-top: 12px; padding: 10px 10px 9px 10px;
    background: #FFFFFF; font-size: 13px; font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 12px; padding: 0 6px;
    color: #1B2430; font-size: 15px; font-weight: 700; background: #FFFFFF;
}
QLabel { background: transparent; font-size: 13px; font-weight: 400; }
QLabel.required { color: #C0392B; }
QLineEdit, QComboBox {
    border: 1px solid #D6E0EC; border-radius: 4px; padding: 5px 9px;
    background: #FFFFFF; min-height: 20px; color: #243040; font-size: 13px; font-weight: 400;
}
QLineEdit:hover, QComboBox:hover { border: 1px solid #B9CFEA; }
QLineEdit:focus, QComboBox:focus { border: 1px solid #0D84E8; }
QLineEdit:read-only { background: #FBFCFE; color: #3C4A5C; }
QComboBox { padding-right: 8px; }
QComboBox::drop-down { width: 0px; border: none; background: transparent; }
QComboBox::down-arrow { image: none; width: 0px; height: 0px; border: none; }
QPushButton {
    background: #0D84E8; color: #FFFFFF; border: none;
    border-radius: 4px; padding: 6px 16px; font-size: 13px; font-weight: 700;
}
QPushButton:hover { background: #0A75D0; }
QPushButton:pressed { background: #0969BB; }
QPushButton:disabled { background: #E6EAF0; color: #333333; font-weight: 700; }
QCheckBox, QRadioButton { spacing: 5px; background: transparent; font-size: 13px; font-weight: 400; }
QCheckBox::indicator, QRadioButton::indicator {
    width: 16px; height: 16px; border: none; background: transparent;
}
QCheckBox::indicator { border-radius: 3px; width: 14px; height: 14px;
    border: 1px solid #B9C6D6; background: #FFFFFF; }
QCheckBox::indicator:checked { background: #0D84E8; border: 1px solid #0D84E8; }
/* 单选框改由 FlatRadioButton 自绘，四态恒定 16px，不再用位图与 QSS 圆角 */
QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { background: #C2CEDB; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #9FB2C8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QTextBrowser {
    border: 1px solid #E2E8F0; border-radius: 6px; background: #FFFFFF; font-size: 14px;
}
QListWidget { border: 1px solid #E2E8F0; border-radius: 6px; padding: 6px; font-size: 13px; }
QListWidget::item { border-radius: 4px; padding: 7px 10px; color: #5A6676; font-weight: 700; }
QListWidget::item:hover { background: #F0F5FB; }
QListWidget::item:selected { background: #E8F2FE; color: #0D84E8; font-weight: 700; }
QStatusBar { border-top: 1px solid #E6EDF6; }
QStatusBar::item { border: none; }
"""


def _check_path():
    p = os.path.join(tempfile.gettempdir(), "nearsitetool_v2_check.png")
    try:
        if not os.path.exists(p) or os.path.getsize(p) != _CHECK_BYTES:
            with open(p, "wb") as f:
                f.write(base64.b64decode(_CHECK_B64))
    except OSError:
        return ""
    return p.replace("\\", "/")


def _radio_path():
    p = os.path.join(tempfile.gettempdir(), "nearsitetool_v2_radio.png")
    try:
        if not os.path.exists(p) or os.path.getsize(p) != _RADIO_BYTES:
            with open(p, "wb") as f:
                f.write(base64.b64decode(_RADIO_B64))
    except OSError:
        return ""
    return p.replace("\\", "/")


def stylesheet():
    """QSS + 复选框勾选标记；单选框由 FlatRadioButton 自绘，不注入位图。"""
    c = _check_path()
    extra = "\nQCheckBox::indicator:checked { image: url(%s); }\n" % c if c else ""
    return QSS + extra


def _pixmap(b64):
    pm = QPixmap()
    pm.loadFromData(base64.b64decode(b64))
    return pm


def app_icon():
    from app import app_assets
    return QIcon(_pixmap(app_assets.LOGO_PNG_B64))


def qr_pixmap(size=92):
    from PySide6.QtCore import Qt
    from app import app_assets
    pm = _pixmap(app_assets.QR_PNG_B64)
    if pm.isNull():
        return pm
    return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class FlatRadioButton(QRadioButton):
    """第七轮：自绘单选框，四态（normal/hover/pressed/checked）尺寸恒定 16px。

    旧实现用 14px QSS 描边圈 + 12px 位图圆点两套渲染机制，选中瞬间缩小 2px，
    且无 :pressed 定义导致 Qt 默认 sunken 再内缩 1px。改为 QPainter 抗锯齿统一绘制，
    按下态不改半径，只改颜色，彻底消除「点击时图标变小」。
    """
    RADIUS = 7.0
    DOT = 3.5

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setMinimumHeight(22)
        self.setAttribute(__import__("PySide6").QtCore.Qt.WA_Hover, True)

    def paintEvent(self, ev):
        from PySide6.QtCore import Qt as Qc, QRectF
        from PySide6.QtGui import QPainter, QPen, QBrush, QColor
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        on, hover, enabled = self.isChecked(), self.underMouse(), self.isEnabled()
        active = (on or hover) and enabled
        ring = QColor("#0D84E8") if (on and enabled) else (
            QColor("#0A75D0") if active else QColor("#B9C6D6"))
        cx, cy, r, d = 8.0, float(self.height()) / 2.0, self.RADIUS, self.DOT
        p.setPen(QPen(ring, 1.6 if active else 1.0))
        p.setBrush(QBrush(QColor("#FFFFFF")))
        p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        if on:
            p.setPen(Qc.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#0D84E8") if enabled else QColor("#B9C6D6")))
            p.drawEllipse(QRectF(cx - d, cy - d, 2 * d, 2 * d))
        elif hover and enabled:
            p.setPen(Qc.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#E8F2FE")))
            p.drawEllipse(QRectF(cx - d, cy - d, 2 * d, 2 * d))
        p.setPen(QColor("#243040") if enabled else QColor("#9AA7B6"))
        p.drawText(QRectF(23, 0, max(0, self.width() - 23), self.height()),
                   Qc.AlignmentFlag.AlignVCenter | Qc.AlignmentFlag.AlignLeft, self.text())
        p.end()


def button(text, variant="primary", width=None):
    """统一蓝底白字加粗按钮；禁用态由 QSS 统一为灰底黑字。"""
    b = QPushButton(text)
    if width:
        b.setFixedWidth(width)
    return b


def title_label(text, width=None):
    """行首标签：与参数文字同用常规字重（第五轮用户红框口径）。

    全局 QLabel 已是 font-weight:400，此处不再设置任何局部样式；
    加粗只保留在 QGroupBox::title / QTabBar::tab / QPushButton / QListWidget::item。
    """
    lab = QLabel(text)
    if width:
        lab.setFixedWidth(width)
    return lab


def fit_combo(box, extra=28):
    """按最长选项文本量测定宽，避免下拉被挤到看不见字；弹窗行为完全不变。"""
    fm = QFontMetrics(box.font())
    w = max([fm.horizontalAdvance(box.itemText(i)) for i in range(box.count())] or [0])
    box.setMinimumWidth(w + extra)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    return box


class NumberedCard(QGroupBox):
    """fieldset 式编号分组：加粗标题压线，高度=内容自然高度、不参与均分。"""
    def __init__(self, number, title, parent=None):
        super().__init__("%d. %s" % (number, title), parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        outer.setSpacing(4)
        self.body = QVBoxLayout()
        self.body.setSpacing(6)
        outer.addLayout(self.body)

    def add_row(self, *widgets, stretch=None):
        row = QHBoxLayout()
        row.setSpacing(8)
        for w in widgets:
            row.addWidget(w) if hasattr(w, "setParent") else row.addLayout(w)
        if stretch is not None:
            row.addStretch(stretch)
        self.body.addLayout(row)
        return row


class FileRow:
    """单入口文件行：标签 + 长路径框 + 浏览 + 模板；工作表下拉不在这里。"""
    def __init__(self, label, kind="excel", template_key=None,
                 placeholder="请选择 Excel 数据文件（.xlsx / .xls）"):
        self.label = title_label(label)
        self.label.setFixedWidth(72)
        self.kind = kind
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText(placeholder)
        self.path.setMinimumWidth(420)
        self.path.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.path.textChanged.connect(lambda t: (self.path.setToolTip(t), self.path.setCursorPosition(0)))
        self.browse = button("浏览", width=68)
        self.template = button("模板", width=68)
        self.template_key = template_key

    def add_to(self, card):
        row = card.add_row(self.label, self.path, self.browse, self.template)
        row.setStretchFactor(self.path, 1)


# 运行阶段按百分比分段映射，供状态栏文字进度条显示（近似，但比纯数字更可感知）
_STAGES = ((10, "数据读入"), (20, "候选剪枝"), (90, "距离计算"), (100, "结果写出"))


def _stage_of(p):
    for cap, name in _STAGES:
        if p <= cap:
            return name
    return "结果写出"


def status_text(state, tab, pct, extra=""):
    """状态栏左侧：运行中显示 12 格文字进度条 + 阶段，其余状态保持单行精简。"""
    p = max(0, min(100, int(pct)))
    if state == "运行中":
        filled = p * 12 // 100
        s = "%s | %s%s %d%% | 阶段：%s" % (
            state, "█" * filled, "░" * (12 - filled), p, _stage_of(p))
    else:
        s = "%s | 进度 %d%%" % (state, p)
    if extra:
        s += " | " + extra
    return s
