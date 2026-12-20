"""主窗口：五选项卡、状态栏二分、最小且默认 1024×600，第四轮定稿视觉规范。"""
from __future__ import annotations

from PySide6.QtWidgets import QMainWindow, QTabWidget, QLabel, QStatusBar

from app.tabs import (TAB_NAMES, NeighborTab, RailTab, CoordTab, SettingsTab, HelpTab)
from app.ui_common import APP_NAME, STATUS_RIGHT, status_text, app_icon

_STATUS_COLORS = {"就绪": "#16A34A", "完成": "#16A34A", "失败": "#C0392B", "已取消": "#7A8699"}


class MainWindow(QMainWindow):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle(APP_NAME + " V2.0")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1024, 600)
        self.resize(1024, 600)
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self.status_left = QLabel()
        self.status_left.setStyleSheet("font-size:12px; font-weight:400;")
        self.status_right = QLabel(STATUS_RIGHT)
        self.status_right.setStyleSheet("color: #5A6676; font-size:12px; font-weight:700;")
        bar = QStatusBar()
        bar.addWidget(self.status_left, 1)
        bar.addPermanentWidget(self.status_right)
        self.setStatusBar(bar)
        self._state = ("就绪", 0, "")
        for name, cls in zip(TAB_NAMES, (NeighborTab, RailTab, CoordTab, SettingsTab, HelpTab)):
            if cls in (NeighborTab, RailTab, CoordTab):
                w = cls(name, cfg, self.set_status)
            else:
                w = cls(cfg, self.set_status) if cls is SettingsTab else cls(self.set_status)
            self.tabs.addTab(w, name)
        self.tabs.currentChanged.connect(self._on_tab)
        tab = cfg.get("default_tab", "")
        if tab in TAB_NAMES:
            self.tabs.setCurrentIndex(TAB_NAMES.index(tab))
        self.set_status("就绪", 0, "")

    def set_status(self, state, pct, extra=""):
        label = self.tabs.tabText(self.tabs.currentIndex())
        self._state = (state, pct, label)
        color = _STATUS_COLORS.get(state, "#0D84E8")
        self.status_left.setText('<span style="color:%s;">&#9679;</span>&nbsp;&nbsp;%s'
                                % (color, status_text(state, label, pct, extra)))

    def _on_tab(self, idx):
        self.status_left.setText('<span style="color:#16A34A;">&#9679;</span>&nbsp;&nbsp;'
                                + status_text("就绪", self.tabs.tabText(idx), 0, ""))
