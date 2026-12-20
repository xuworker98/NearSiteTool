"""入口：QApplication、样式、异常兜底。"""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime

from PySide6.QtWidgets import QApplication, QMessageBox

from app.ui_common import stylesheet, app_icon
from app.ui_main import MainWindow
from core import config

WINDOWS_APP_USER_MODEL_ID = "com.txmg.NearSiteTool.V2"


def _set_windows_app_user_model_id():
    """在创建 QApplication 前给 Windows Shell 设置稳定的任务栏应用标识。

    PyInstaller one-file 启动进程与 Qt 主窗口可能被 Windows 分别归组；
    明确 AppUserModelID 可避免窗口标题栏有图标、任务栏按钮却退回通用图标。
    """
    if os.name != "nt":
        return
    import ctypes
    set_app_id = ctypes.WinDLL("shell32", use_last_error=True).SetCurrentProcessExplicitAppUserModelID
    set_app_id.argtypes = [ctypes.c_wchar_p]
    set_app_id.restype = ctypes.c_long
    result = set_app_id(WINDOWS_APP_USER_MODEL_ID)
    if result != 0:
        raise OSError("SetCurrentProcessExplicitAppUserModelID failed: 0x%08X" % (result & 0xFFFFFFFF))


def main():
    # 必须早于 QApplication 和任何窗口创建，否则 Windows 任务栏仍用默认身份归组。
    _set_windows_app_user_model_id()
    app = QApplication(sys.argv)
    app.setApplicationName("NearSiteTool V2.0")
    app.setWindowIcon(app_icon())
    app.setStyleSheet(stylesheet())
    win = MainWindow(config.load())
    win.show()
    try:
        return app.exec()
    except Exception:
        msg = traceback.format_exc()
        try:
            d = os.path.join(os.path.expanduser("~"), "Desktop", "批量邻站计算")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "崩溃日志_%s.txt" % datetime.now().strftime("%Y%m%d_%H%M%S")),
                      "w", encoding="utf-8") as f:
                f.write(msg)
        except OSError:
            pass
        QMessageBox.critical(None, "运行失败", "详见运行日志错误明细")
        return 1


if __name__ == "__main__":
    sys.exit(main())
