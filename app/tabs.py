"""五个选项卡：统一四段流程容器 + 三个计算页 + 基本设置 + 使用帮助。

第三轮定稿：单 Excel 入口、工作表选择归位字段映射、模板自动映射、下拉不显示箭头、
按钮顺序「开始计算 / 取消 / 打开文件夹」、运行日志收归基本设置、术语去论文/QGIS、
基本设置 3 分类控件框。
第四轮定稿：字重分层（仅控件标题加粗）、搜索模式按最长选项定宽、邻站页参数合一、
单选框去双轮廓、使用帮助改五节（数据准备入节、删注意事项）、联系作者块与二维码等高、
默认窗口显示最小尺寸。
第五轮纠正：行首标签与参数文字全部常规字重（只保留分组标题/选项卡/按钮/目录加粗）、
软件标题 16px、帮助段落首行缩进 2 字符、QQ 写法改 853665220 (@qq.com)。
第六轮：字段下拉改用工作表第一行真实字段名；read_header 表头缓存提速；状态栏文字
进度条分阶段 + 进度信号限流；运行完成简要弹窗（设置可关）；帮助博客网址可点击；
基本设置默认文件夹加浏览按钮。
"""
from __future__ import annotations

import os
import traceback
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QFontMetrics
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
                              QPushButton, QComboBox, QCheckBox, QRadioButton, QButtonGroup,
                              QFileDialog, QTextBrowser, QMessageBox, QScrollArea,
                              QListWidget, QFrame, QSizePolicy)

from core import config, io_reader, io_writer, templates, hygiene, coord, layers
from core.geometry import RailEngine
from core.kernel import NeighborKernel, CancelledError, MODES
from app.ui_common import (NumberedCard, FileRow, APP_NAME, button, qr_pixmap,
                           title_label, fit_combo, FlatRadioButton)

TAB_NAMES = ["批量邻站计算", "批量站轨距计算", "批量坐标转换", "基本设置", "使用帮助"]
SEARCH_MODES = ["匹配最小站距", "范围距离（米）", "最近 N 站", "共站匹配（米）"]
FORMAT_ITEMS = ["Excel（.xlsx）", "CSV（.csv）", "Excel + CSV"]
FORMAT_KEYS = ["xlsx", "csv", "both"]
EXCEL_FILTER = "Excel (*.xlsx *.xls)"
STATION_FILTER = "站点数据 (*.xlsx *.xls *.csv)"
LAYER_FILTER = "图层 (*.kml *.kmz *.mif *.shp *.geojson *.json *.csv)"


def _wrap_problem(err, width=32):
    """把错误首段完整折行供 QMessageBox 显示，不截断内容。

    优先在中文标点后断行，超过 width+8 字强制断行，避免撑宽对话框。
    """
    line = err.splitlines()[0].strip() if err else ""
    out, buf = [], ""
    for ch in line:
        buf += ch
        if len(buf) >= width and ch in "；，。、）)":
            out.append(buf.rstrip())
            buf = ""
        elif len(buf) >= width + 8:
            out.append(buf.rstrip())
            buf = ""
    if buf:
        out.append(buf)
    return "\n".join(out) + "（详见运行日志）" if out else "无"


MODE_ITEMS = ["速算（球面模型，最快）", "精算（椭球模型，较速算更准）"]
MODE_KEYS = ["速算", "精算"]

SETTING_CHOICES = {
    "default_format": FORMAT_ITEMS,
    "default_mode": MODE_ITEMS,
    "default_search_mode": SEARCH_MODES,
    "font_px": ["12", "13", "14"],
    "default_tab": TAB_NAMES,
}
SETTING_GROUPS = [
    ("文件与输出", ["default_dir", "default_filename", "default_format", "gen_log"]),
    ("计算口径", ["default_mode", "default_search_mode", "default_limit", "rail_limit",
                "dedup", "exclude_self"]),
    ("界面与启动", ["font_px", "default_tab", "show_result_dialog"]),
]
SETTING_LABELS = {
    "default_dir": "默认结果文件夹", "default_filename": "默认文件名",
    "default_format": "默认输出格式", "gen_log": "生成运行日志",
    "default_mode": "默认计算模式", "default_search_mode": "默认搜索模式",
    "default_limit": "默认站距上限(米)", "rail_limit": "默认站轨距上限(米)",
    "dedup": "同名站去重", "exclude_self": "排除自身",
    "font_px": "字号(px)", "default_tab": "启动时默认选项卡",
    "show_result_dialog": "运行完成后弹窗",
}


class RunWorker(QThread):
    progress = Signal(int)
    failed = Signal(str)

    def __init__(self, func, total, output=None):
        super().__init__()
        self.func = func
        self.total = max(1, total)
        # 输出参数必须在主线程先复制为普通值；大结果文件写入在线程内完成，
        # 避免 openpyxl 逐行写入时冻结整个窗口。
        self.output = output
        self.files = []
        self.error = None
        self._cancel = False
        self._last_pct = -1
        self.result = None

    def cancel(self):
        self._cancel = True

    def cancelled(self):
        return self._cancel

    def on_progress(self, done):
        # 限流：百分比未变化不 emit，避免进度信号淹没事件队列
        p = min(99, int(done * 100 / self.total))
        if p == self._last_pct:
            return
        self._last_pct = p
        self.progress.emit(p)

    def run(self):
        try:
            self.result = self.func(self.on_progress, self.cancelled)
            if self.output is not None:
                out_dir, filename, fmt = self.output
                columns, rows, info = self.result
                self.files = io_writer.write_result(
                    out_dir, filename, columns, rows, fmt, None,
                    info.get("extra_sheets"))
            self.progress.emit(100)
        except CancelledError:
            self.progress.emit(0)
        except Exception as e:
            self.error = "%s: %s\n%s" % (type(e).__name__, e, traceback.format_exc(limit=3))
            self.failed.emit(self.error)


class BaseFlowTab(QWidget):
    """四段流程 + 三按钮；子类只需填 _build_import/_build_mapping/_build_params/_compute。"""
    def __init__(self, tab_name, cfg, status_cb):
        super().__init__()
        self.tab_name, self.cfg, self.status_cb = tab_name, cfg, status_cb
        self.worker = None
        self.last_dir = ""
        self.sheet_boxes = {}
        self.map_boxes = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 8)
        root.setSpacing(8)
        self.c1, self.c2, self.c3, self.c4 = (
            NumberedCard(1, "数据导入"), NumberedCard(2, "数据映射"),
            NumberedCard(3, "参数设置"), NumberedCard(4, "结果输出"))
        for c in (self.c1, self.c2, self.c3, self.c4):
            root.addWidget(c)
        self._build_import()
        self._build_mapping()
        self._build_params()
        self._build_output()
        bar = QHBoxLayout()
        bar.setSpacing(10)
        bar.addStretch(1)
        self.btn_run = button("开始计算", width=110)
        self.btn_cancel = button("取消", width=90)
        self.btn_open = button("打开文件夹", width=110)
        self.btn_cancel.setEnabled(False)
        self.btn_open.setEnabled(False)
        for b in (self.btn_run, self.btn_cancel, self.btn_open):
            bar.addWidget(b)
        root.addLayout(bar)
        root.addStretch(1)
        self.btn_run.clicked.connect(self._start)
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_open.clicked.connect(self._open_dir)
        self.out_dir = self.cfg.get("default_dir") or io_writer.desktop_dir()
        self.ed_dir.setText(self.out_dir)
        self.ed_name.setText(self._default_name())
        try:
            self.cmb_fmt.setCurrentIndex(FORMAT_KEYS.index(self.cfg.get("default_format", "xlsx")))
        except ValueError:
            pass

    def _default_name(self):
        tpl = self.cfg.get("default_filename") or "{tab}_计算结果_{date}"
        return (tpl.replace("{tab}", self.tab_name)
                   .replace("{date}", datetime.now().strftime("%Y%m%d_%H%M%S")))

    def _build_output(self):
        self.ed_dir = QLineEdit(); self.ed_dir.setReadOnly(True)
        self.ed_dir.setMinimumWidth(420)
        self.ed_dir.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.ed_dir.textChanged.connect(lambda t: (self.ed_dir.setToolTip(t), self.ed_dir.setCursorPosition(0)))
        self.btn_change = button("浏览", width=68)
        self.ed_name = QLineEdit()
        self.cmb_fmt = QComboBox(); self.cmb_fmt.addItems(FORMAT_ITEMS)
        fit_combo(self.cmb_fmt)
        r1 = self.c4.add_row(title_label("目录："), self.ed_dir, self.btn_change)
        r1.setStretchFactor(self.ed_dir, 1)
        r2 = self.c4.add_row(title_label("文件名："), self.ed_name,
                             title_label("格式："), self.cmb_fmt, stretch=1)
        r2.setStretchFactor(self.ed_name, 1)
        self.btn_change.clicked.connect(self._choose_dir)

    def _choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择输出目录", self.out_dir)
        if d:
            self.out_dir = d
            self.ed_dir.setText(d)

    def _choose_file(self, row):
        flt = (LAYER_FILTER if row.kind == "layer" else
               STATION_FILTER if row.kind == "table" else EXCEL_FILTER)
        p, _ = QFileDialog.getOpenFileName(self, "选择数据文件", "", flt)
        if not p:
            return
        row.path.setText(p)
        if row.kind in ("excel", "table"):
            self._on_excel_selected(p)
        return p

    def _on_excel_selected(self, path):
        """选表格后刷新工作表与真实字段名；CSV 视为单表并沿用字段映射。"""
        try:
            names = (["CSV（单表）"] if io_reader.is_csv(path)
                     else io_reader.list_sheets(path))
        except Exception as e:
            self.status_cb("失败", 0, "无法读取工作表：%s" % e)
            return
        for want, box in self.sheet_boxes.items():
            box.clear()
            box.addItems(names)
            if want in names:
                box.setCurrentText(want)
            elif names:
                box.setCurrentIndex(0)
        for key, boxes in self.map_boxes.items():
            sheet = self.sheet_boxes[key].currentText()
            try:
                header, _ = io_reader.read_header(path, sheet or None)
            except Exception:
                continue
            for b in boxes.values():
                _fill_fields(b, header)
            m = io_reader.auto_map(header)
            if m["complete"] and not m["ambiguous"]:
                self._apply_map(boxes, m)
            else:
                for i, b in enumerate(boxes.values()):
                    if b.count():
                        b.setCurrentIndex(min(i, b.count() - 1))

    def _apply_map(self, boxes, m):
        if boxes is None or not m["complete"]:
            return
        for k, b in boxes.items():
            if k in m["map"] and m["map"][k] < b.count():
                b.setCurrentIndex(m["map"][k])

    def _mapping(self, key):
        out = {}
        for default, (k, b) in enumerate(self.map_boxes[key].items()):
            i = b.currentIndex()
            out[k] = i if i >= 0 else default
        return out

    def _download(self, row):
        if not row.template_key:
            return
        try:
            templates.download_template(row.template_key, self._result_dir())
            self.status_cb("就绪", 0, "模板已保存到输出文件夹")
        except Exception as e:
            self.status_cb("失败", 0, "模板生成失败：%s" % e)

    def _fmt(self):
        return FORMAT_KEYS[self.cmb_fmt.currentIndex()]

    def _snapshot(self):
        """主线程里一次性采集控件参数；工作线程严禁再触碰任何 QWidget。"""
        return {}

    def _after_compute(self):
        pass

    def _result_dir(self):
        """第九轮：在当前目录（默认桌面、用户配置或浏览所选）下取统一文件夹名。

        用户配置可能把 default_dir 指到桌面根，故不能只在 DEFAULTS 里改默认路径；
        已以该文件夹名结尾时不重复嵌套。
        """
        base = self.out_dir
        if os.path.basename(os.path.normpath(base)) == io_writer.RESULT_FOLDER:
            return base
        return os.path.join(base, io_writer.RESULT_FOLDER)

    def _start(self):
        # 第九轮：点击「开始计算」即同步创建统一结果文件夹，早失败早提示
        try:
            base = self._result_dir()
            os.makedirs(base, exist_ok=True)
        except OSError as e:
            self.status_cb("失败", 0, "结果文件夹创建失败：%s" % e)
            return
        self.out_dir = base
        self.ed_dir.setText(base)
        try:
            total = self._estimate_total()
        except Exception as e:
            self.status_cb("失败", 0, str(e))
            return
        self.snap = self._snapshot()
        self.t_start = datetime.now()
        self.btn_run.setEnabled(False); self.btn_cancel.setEnabled(True)
        self.status_cb("运行中", 0, "")
        output = (self.out_dir, self.ed_name.text(), self._fmt())
        self.worker = RunWorker(self._compute, total, output)
        # QWidget 方法槽 + 显式队列连接：lambda 会被建成直接连接，工作线程改 GUI 会卡死
        self.worker.progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self.worker.failed.connect(self._on_failed, Qt.ConnectionType.QueuedConnection)
        self.worker.finished.connect(self._on_done, Qt.ConnectionType.QueuedConnection)
        self.worker.start()

    def _on_progress(self, p):
        self.status_cb("运行中" if p < 100 else "完成", p, "")

    def _cancel(self):
        if self.worker:
            self.worker.cancel()
            self.status_cb("已取消", 0, "未生成结果文件")

    def _on_failed(self, msg):
        self._err = msg
        if self.cfg.get("gen_log", True):
            self.status_cb("失败", 0, "错误详情已记入运行日志")
        else:
            self.status_cb("失败", 0, msg.splitlines()[0][:60])

    def _elapsed(self):
        return (datetime.now() - getattr(self, "t_start", datetime.now())).total_seconds()

    def _popup_result(self, files, nrows, err, ok=True):
        """运行完成简要情况弹窗：成果 / 用时 / 文件 / 问题 + 打开文件夹 / 确定。

        非模态 show()，不阻塞事件循环；由基本设置「运行完成后弹窗」控制（默认开）。
        """
        if not self.cfg.get("show_result_dialog", True):
            return
        dlg = QMessageBox(self)
        dlg.setWindowTitle("计算完成" if ok else "计算未完成")
        dlg.setIcon(QMessageBox.Icon.Information if ok and not err else QMessageBox.Icon.Warning)
        main_file = next((f for f in files if "计算结果" in f), files[0] if files else "未生成")
        problem = "无" if not err else _wrap_problem(err)
        dlg.setText("成果：%s\n用时：%.1f s\n文件：%s\n问题：%s" % (
            "已生成（输出 %d 行）" % nrows if ok else "未生成",
            self._elapsed(), os.path.basename(main_file), problem))
        b_open = dlg.addButton("打开文件夹", QMessageBox.ButtonRole.ActionRole)
        dlg.addButton("确定", QMessageBox.ButtonRole.AcceptRole)
        b_open.clicked.connect(self._open_dir)
        b_open.clicked.connect(dlg.accept)
        self._result_dlg = dlg
        dlg.show()

    def _on_done(self):
        self.btn_run.setEnabled(True); self.btn_cancel.setEnabled(False)
        w = self.worker
        err = getattr(self, "_err", None)
        if not err and w is not None:
            err = w.error
        self._err = None
        if w is None or w.result is None or not w.files:
            if err:
                self._write_log([], "", "失败，详见错误明细", [err])
                self._popup_result([], 0, err, ok=False)
            return
        columns, rows, info = w.result
        try:
            self._after_compute()
            files = w.files
            self.btn_open.setEnabled(True)
            self.last_dir = self.out_dir
            conclusion = "成功，无报错" if not err else "部分成功（详见错误明细）"
            self._write_log(files, info.get("result_desc", "输出 %d 行" % len(rows)), conclusion,
                            [err] if err else None)
            self.status_cb("完成", 100, "输出 %d 行 | %s" % (len(rows), self.out_dir))
            self._popup_result(files, len(rows), err)
        except Exception as e:
            self.status_cb("失败", 0, "写出失败：%s" % e)
            self._popup_result([], 0, str(e), ok=False)

    def _write_log(self, files, result_desc, conclusion, errors):
        # 运行日志由基本设置统一控制；出错时例外落盘，避免错误信息无处可查
        if not self.cfg.get("gen_log", True) and not errors:
            return
        ended = datetime.now()
        lines = io_writer.make_log_lines(
            APP_NAME, self.tab_name, getattr(self, "t_start", ended), ended,
            info_desc(self), getattr(self, "hygiene_desc", "无异常"), result_desc,
            "; ".join(files) if files else "未生成", conclusion, errors)
        try:
            p = os.path.join(self.out_dir, "运行日志_%s.csv" % ended.strftime("%Y%m%d_%H%M%S"))
            import csv
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows([["运行日志"]] + [[x] for x in lines])
        except OSError:
            pass

    def _open_dir(self):
        d = self.last_dir or self.out_dir
        if os.path.isdir(d):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))
        else:
            QMessageBox.information(self, "提示", "输出目录尚未创建")

    def _estimate_total(self):
        return 100

    def _compute(self, progress, cancelled):
        raise NotImplementedError


def info_desc(tab):
    p = getattr(tab, "row_input", None)
    return "%s；数据文件 %s" % (tab.tab_name, p.path.text() if p else "—")


def _field_box():
    """字段下拉：项为该工作表第一行真实字段名，currentIndex 即列索引。"""
    b = QComboBox()
    b.setMinimumWidth(120)
    b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    return b


def _fill_fields(box, header):
    """用真实表头填充字段下拉并定宽；超长字段名用 tooltip 看全文。"""
    box.clear()
    box.addItems([h if h else "（空列）" for h in header])
    fm = QFontMetrics(box.font())
    w = max([fm.horizontalAdvance(box.itemText(i)) for i in range(box.count())] or [0])
    box.setMinimumWidth(min(max(120, w + 28), 190))
    for i, h in enumerate(header):
        box.setItemData(i, h or "（空列）", Qt.ToolTipRole)


def _mapping_row(card, key, sheet_boxes, map_boxes, extra=None):
    row = QHBoxLayout(); row.setSpacing(8)
    row.addWidget(title_label(key)); row.addWidget(title_label("工作表"))
    sb = QComboBox(); sb.setFixedWidth(120); sb.addItems(["（未选择）"])
    sheet_boxes[key] = sb
    row.addWidget(sb)
    boxes = {}
    for default, (k, label) in enumerate((("name", "站名*"), ("lon", "经度*"), ("lat", "纬度*"))):
        row.addWidget(title_label(label))
        b = _field_box(); boxes[k] = b; row.addWidget(b)
    map_boxes[key] = boxes
    if extra is not None:
        row.addWidget(extra)
    row.addStretch(1)
    card.body.addLayout(row)


class NeighborTab(BaseFlowTab):
    # 四种搜索模式各自只暴露一个参数：标签、默认值、内核落点（limit=剪枝上限 / param=模式参数）
    PARAM_SPECS = [
        ("距离上限(米)", lambda c: str(c.get("default_limit", 20000)), "limit"),
        ("范围距离(米)", lambda c: "20000", "param"),
        ("最近站数 N", lambda c: "6", "param"),
        ("共站距离(米)", lambda c: "50", "param"),
    ]

    def _build_import(self):
        self.row_input = FileRow("数据文件", kind="excel", template_key="站点清单")
        self.row_input.add_to(self.c1)
        # 单工作簿双 Sheet：搜索站址与输入站址共用同一入口（兼容既有引用）
        self.row_search = self.row_input
        self.row_input.browse.clicked.connect(lambda: self._choose_file(self.row_input))
        self.row_input.template.clicked.connect(lambda: self._download(self.row_input))

    def _build_mapping(self):
        self.chk_extra = QCheckBox("扩展列自动透传"); self.chk_extra.setChecked(True)
        _mapping_row(self.c2, "输入站址", self.sheet_boxes, self.map_boxes)
        _mapping_row(self.c2, "搜索站址", self.sheet_boxes, self.map_boxes, self.chk_extra)

    def _build_params(self):
        c = self.cfg
        self.cmb_mode = QComboBox(); self.cmb_mode.addItems(SEARCH_MODES)
        fit_combo(self.cmb_mode)
        if c.get("default_search_mode") in SEARCH_MODES:
            self.cmb_mode.setCurrentText(c["default_search_mode"])
        # 参数合一：只一个输入框，标签与默认值随搜索模式变化；不再出现两个 20000
        self.lb_param = title_label("距离上限(米)")
        self.ed_param = QLineEdit(); self.ed_param.setFixedWidth(120)
        self.rd_dedup, self.rd_keep = FlatRadioButton("去重"), FlatRadioButton("区分")
        (self.rd_keep if c.get("dedup") is False else self.rd_dedup).setChecked(True)
        g = QButtonGroup(self); g.addButton(self.rd_dedup); g.addButton(self.rd_keep)
        self.chk_self = QCheckBox("排除自身"); self.chk_self.setChecked(bool(c.get("exclude_self", True)))
        self.rd_fast = FlatRadioButton("速算（默认，球面模型，最快）")
        self.rd_precise = FlatRadioButton("精算（椭球模型，较速算更准）")
        (self.rd_precise if c.get("default_mode") == "精算" else self.rd_fast).setChecked(True)
        g2 = QButtonGroup(self); g2.addButton(self.rd_fast); g2.addButton(self.rd_precise)
        self.c3.add_row(title_label("搜索模式"), self.cmb_mode,
                        self.lb_param, self.ed_param, stretch=1)
        self.c3.add_row(title_label("同名站"), self.rd_dedup, self.rd_keep, self.chk_self, stretch=1)
        self.c3.add_row(title_label("计算模式"), self.rd_fast, self.rd_precise, stretch=1)
        # 切换模式只改两个文本，不做布局重建/文件读取，避免卡顿
        self.cmb_mode.currentIndexChanged.connect(self._on_mode_changed)
        self._on_mode_changed(self.cmb_mode.currentIndex())

    def _on_mode_changed(self, idx):
        spec = NeighborTab.PARAM_SPECS[max(0, min(int(idx), len(NeighborTab.PARAM_SPECS) - 1))]
        self.lb_param.setText(spec[0])
        self.ed_param.setText(spec[1](self.cfg))

    def _estimate_total(self):
        p = self.row_input.path.text()
        if not p:
            raise ValueError("请先选择数据文件")
        t = io_reader.read_header(p, self.sheet_boxes["输入站址"].currentText() or None)
        return max(1, t[1])

    def _snapshot(self):
        idx = self.cmb_mode.currentIndex()
        spec = NeighborTab.PARAM_SPECS[max(0, min(idx, 3))]
        val = self.ed_param.text()
        # 唯一参数按模式落到内核口径：limit=剪枝上限，param=模式参数
        limit = str(self.cfg.get("default_limit", 20000))
        param = "1"
        if spec[2] == "limit":
            limit = val
        else:
            param = val
        return {
            "in_path": self.row_input.path.text(),
            "in_sheet": self.sheet_boxes["输入站址"].currentText() or None,
            "s_sheet": self.sheet_boxes["搜索站址"].currentText() or None,
            "map_in": self._mapping("输入站址"), "map_s": self._mapping("搜索站址"),
            "dedup": self.rd_dedup.isChecked(),
            "mode_idx": idx,
            "limit": limit, "param": param,
            "precise": self.rd_precise.isChecked(), "extra": self.chk_extra.isChecked(),
        }

    def _compute(self, progress, cancelled):
        s = self.snap
        t_in = io_reader.read_table(s["in_path"], s["in_sheet"])
        t_s = io_reader.read_table(s["in_path"], s["s_sheet"])
        map_in, map_s = dict(s["map_in"]), dict(s["map_s"])
        n_in, lo_in, la_in, ex_in, _ = io_reader.extract_columns(t_in, map_in)
        rep = hygiene.HygieneReport()
        io_reader.detect_swap(t_s, map_s, rep)
        n_s, lo_s, la_s, ex_head, ex_rows = io_reader.extract_columns(t_s, map_s)
        cleaned_s, lo_s2, la_s2, keep_s, rep_s = hygiene.clean_records(n_s, lo_s, la_s, dedup=s["dedup"])
        rep_s.fixed["swap"] += rep.fixed["swap"]
        cleaned_in, lo_i2, la_i2, keep_i, rep_i = hygiene.clean_records(n_in, lo_in, la_in)
        ex_rows = [ex_rows[k] for k in keep_s]
        names_s = cleaned_s
        self.hygiene_desc = rep_s.summary()
        k = NeighborKernel(lo_s2, la_s2, chunk_size=self.cfg["chunk_size"])
        mode = MODES[s["mode_idx"]]
        r = float(s["limit"] or 20000)
        n = int(s["param"] or 6) if mode == "topn" else 1
        if mode == "range":
            r = float(s["param"] or 20000)
        if mode == "cosite":
            r = float(s["param"] or 50)
        p, q, d, stats = k.query(lo_i2, la_i2, r, mode, n, s["precise"],
                                 progress=progress, cancelled=cancelled)
        qo = k.original_index(q)
        header = list(io_writer.RESULT_HEADER) + (ex_head if s["extra"] else [])
        rows = []
        for pi, qi, di in zip(p, qo, d):
            base = [cleaned_in[pi], round(float(di), 2), names_s[qi],
                    round(float(lo_s2[qi]), 7), round(float(la_s2[qi]), 7)]
            if s["extra"]:
                base += list(ex_rows[qi])
            rows.append(base)
        desc = "输出 %d 行；无匹配 %d 行；候选 %d；耗时 %.1f s；%s" % (
            len(rows), len(lo_i2) - len(np_unique(p)), stats["candidates"], stats["seconds"],
            "精算" if stats["precise"] else "速算")
        return header, rows, {"result_desc": desc}


def np_unique(a):
    import numpy as np
    return np.unique(a)


class RailTab(BaseFlowTab):
    def _build_import(self):
        self.row_input = FileRow("站点清单", kind="table", template_key="站轨距站点",
                                 placeholder="请选择 Excel 或 CSV 站点数据（.xlsx / .xls / .csv）")
        self.row_layer = FileRow("线场景图层", kind="layer", template_key="图层点串",
                                 placeholder="请选择线场景图层文件")
        self.row_input.add_to(self.c1); self.row_layer.add_to(self.c1)
        hint = QLabel("支持 KML / KMZ / SHP / GeoJSON / CSV 点串 / MIF")
        hint.setStyleSheet("font-size:12px; font-weight:400; color:#7A8699;")
        self.c1.body.addWidget(hint)
        self.row_input.browse.clicked.connect(lambda: self._choose_file(self.row_input))
        self.row_layer.browse.clicked.connect(lambda: self._choose_file(self.row_layer))
        self.row_input.template.clicked.connect(lambda: self._download(self.row_input))
        self.row_layer.template.clicked.connect(lambda: self._download(self.row_layer))

    def _build_mapping(self):
        _mapping_row(self.c2, "站点清单", self.sheet_boxes, self.map_boxes)

    def _build_params(self):
        c = self.cfg
        # 站轨距页独立默认 1000 m（1 km 缓冲）；邻站页仍用 default_limit 20 km。
        self.ed_limit = QLineEdit(str(c.get("rail_limit", 1000)))
        self.rd_fast = FlatRadioButton("速算（默认，球面模型，最快）")
        self.rd_precise = FlatRadioButton("精算（椭球模型，较速算更准）")
        (self.rd_precise if c.get("default_mode") == "精算" else self.rd_fast).setChecked(True)
        g = QButtonGroup(self); g.addButton(self.rd_fast); g.addButton(self.rd_precise)
        self.lb_layer = QLabel("图层：未载入")
        self.lb_layer.setStyleSheet("font-size:12px; font-weight:400; color:#7A8699;")
        self.c3.add_row(title_label("最近距离上限(米)"), self.ed_limit, self.lb_layer, stretch=1)
        self.c3.add_row(title_label("计算模式"), self.rd_fast, self.rd_precise, stretch=1)

    def _estimate_total(self):
        if not self.row_input.path.text():
            raise ValueError("请先选择站点清单")
        t = io_reader.read_header(self.row_input.path.text(),
                                  self.sheet_boxes["站点清单"].currentText() or None)
        return max(1, t[1])

    def _snapshot(self):
        return {
            "in_path": self.row_input.path.text(),
            "in_sheet": self.sheet_boxes["站点清单"].currentText() or None,
            "map": self._mapping("站点清单"),
            "layer_path": self.row_layer.path.text(),
            "limit": self.ed_limit.text(), "precise": self.rd_precise.isChecked(),
        }

    def _after_compute(self):
        text = getattr(self, "_layer_label", None)
        if text:
            self.lb_layer.setText(text)

    def _compute(self, progress, cancelled):
        s = self.snap
        t = io_reader.read_table(s["in_path"], s["in_sheet"])
        n, lo, la, ex_h, ex_r = io_reader.extract_columns(t, s["map"])
        nm, lo2, la2, keep, rep = hygiene.clean_records(n, lo, la)
        self.hygiene_desc = rep.summary()
        ls = layers.load_layer(s["layer_path"])
        eng = RailEngine(ls["lines"], self.cfg["thin_m"], self.cfg["dense_m"],
                         self.cfg["k_nearest"], float(s["limit"] or 1000))
        self._layer_label = "图层：%d 条线路 / %d 个顶点" % (ls["line_count"], eng.vertex_count)
        out, sel_idx = eng.query(nm, lo2, la2, s["precise"],
                                 (self.cfg["interval_near"], self.cfg["interval_far"]),
                                 progress, cancelled, return_index=True)
        cols = list(out.keys()) + ex_h
        rows = [[out[c][i] for c in out] + list(ex_r[keep[sel_idx[i]]])
                for i in range(len(out["站点名称"]))]
        return cols, rows, {"result_desc": "输出 %d 行；%s" % (len(rows), "精算" if s["precise"] else "速算")}


class CoordTab(BaseFlowTab):
    def _build_import(self):
        self.row_input = FileRow("站点清单", kind="table", template_key="坐标转换",
                                 placeholder="请选择 Excel 或 CSV 站点数据（.xlsx / .xls / .csv）")
        self.row_input.add_to(self.c1)
        self.row_input.browse.clicked.connect(lambda: self._choose_file(self.row_input))
        self.row_input.template.clicked.connect(lambda: self._download(self.row_input))

    def _build_mapping(self):
        _mapping_row(self.c2, "站点清单", self.sheet_boxes, self.map_boxes)

    def _build_params(self):
        self.cmb_src = QComboBox(); self.cmb_src.addItems(list(coord.SUPPORTED))
        self.cmb_dst = QComboBox(); self.cmb_dst.addItems(list(coord.SUPPORTED))
        fit_combo(self.cmb_src); fit_combo(self.cmb_dst)
        self.cmb_dst.setCurrentIndex(1)
        self.chk_keep = QCheckBox("保留原坐标列"); self.chk_keep.setChecked(True)
        self.rd_crs, self.rd_dms = FlatRadioButton("坐标系互转"), FlatRadioButton("度分秒→十进制度")
        self.rd_crs.setChecked(True)
        g = QButtonGroup(self); g.addButton(self.rd_crs); g.addButton(self.rd_dms)
        self.c3.add_row(title_label("源坐标系"), self.cmb_src, QLabel("→"),
                        title_label("目标坐标系"), self.cmb_dst, self.chk_keep, stretch=1)
        self.c3.add_row(title_label("转换模式"), self.rd_crs, self.rd_dms, stretch=1)

    def _estimate_total(self):
        if not self.row_input.path.text():
            raise ValueError("请先选择站点清单")
        t = io_reader.read_header(self.row_input.path.text(),
                                  self.sheet_boxes["站点清单"].currentText() or None)
        return max(1, t[1])

    def _snapshot(self):
        return {
            "in_path": self.row_input.path.text(),
            "in_sheet": self.sheet_boxes["站点清单"].currentText() or None,
            "map": self._mapping("站点清单"),
            "keep": self.chk_keep.isChecked(),
            "crs_mode": self.rd_crs.isChecked(),
            "src": self.cmb_src.currentText(), "dst": self.cmb_dst.currentText(),
        }

    def _compute(self, progress, cancelled):
        s = self.snap
        t = io_reader.read_table(s["in_path"], s["in_sheet"])
        n, lo, la, ex_h, ex_r = io_reader.extract_columns(t, s["map"])
        nm, lo2, la2, keep, rep = hygiene.clean_records(n, lo, la)
        self.hygiene_desc = rep.summary()
        if s["crs_mode"]:
            x, y, oc = coord.convert(lo2, la2, s["src"], s["dst"])
            if oc:
                rep.warnings.append("%d 行境外坐标未偏移，仅提醒" % oc)
        else:
            x, y = lo2, la2
        cols = ["站名", "原经度", "原纬度", "转换后经度", "转换后纬度", "源坐标系", "目标坐标系"] + ex_h
        rows = []
        for i in range(len(nm)):
            rows.append([nm[i], round(float(lo2[i]), 7), round(float(la2[i]), 7),
                         round(float(x[i]), 7), round(float(y[i]), 7),
                         s["src"], s["dst"]] + list(ex_r[keep[i]]))
            if progress and i % 1000 == 0:
                progress(i)
            if cancelled and cancelled():
                raise CancelledError()
        return cols, rows, {"result_desc": "输出 %d 行；境外提醒 %d 项" % (len(rows), len(rep.warnings))}


def _display_filename(s):
    return s.replace("{tab}", "功能名").replace("{date}", "日期")


def _store_filename(s):
    return s.replace("功能名", "{tab}").replace("日期", "{date}")


class SettingsTab(QWidget):
    """3 个分类控件框，只保留看得懂、必须用户选的 13 项。"""
    def __init__(self, cfg, status_cb):
        super().__init__()
        self.cfg, self.status_cb = cfg, status_cb
        root = QVBoxLayout(self); root.setContentsMargins(14, 10, 14, 8); root.setSpacing(8)
        self.edits = {}
        for i, (title, keys) in enumerate(SETTING_GROUPS, 1):
            card = NumberedCard(i, title)
            grid = QGridLayout(); grid.setHorizontalSpacing(18); grid.setVerticalSpacing(8)
            for j, key in enumerate(keys):
                r, c = divmod(j, 2)
                grid.addWidget(title_label(SETTING_LABELS[key]), r, c * 2)
                v = cfg[key]
                if isinstance(v, bool):
                    w = QCheckBox(); w.setChecked(v)
                elif key in SETTING_CHOICES:
                    w = QComboBox(); w.addItems(SETTING_CHOICES[key])
                    if key == "default_format":
                        shown = FORMAT_ITEMS[FORMAT_KEYS.index(v)] if v in FORMAT_KEYS else FORMAT_ITEMS[0]
                    elif key == "default_mode":
                        shown = MODE_ITEMS[MODE_KEYS.index(v)] if v in MODE_KEYS else MODE_ITEMS[0]
                    else:
                        shown = str(v)
                    if shown in SETTING_CHOICES[key]:
                        w.setCurrentText(shown)
                else:
                    w = QLineEdit(_display_filename(str(v)) if key == "default_filename" else str(v))
                    if key == "default_dir":
                        w.setPlaceholderText("留空＝桌面/批量站距计算（点击计算时自动创建）")
                w.setMinimumWidth(120)
                self.edits[key] = w
                if key == "default_dir":
                    holder = QWidget()
                    hl = QHBoxLayout(holder)
                    hl.setContentsMargins(0, 0, 0, 0)
                    hl.setSpacing(6)
                    hl.addWidget(w, 1)
                    b = button("浏览", width=56)
                    b.clicked.connect(lambda checked=False, e=w: self._pick_default_dir(e))
                    hl.addWidget(b)
                    grid.addWidget(holder, r, c * 2 + 1)
                else:
                    grid.addWidget(w, r, c * 2 + 1)
            card.body.addLayout(grid)
            root.addWidget(card)
        note = QLabel("算法参数已固化为最优值，无需设置。设置保存并重启软件后生效。")
        note.setStyleSheet("font-size:12px; font-weight:400; color:#7A8699;")
        root.addWidget(note)
        bar = QHBoxLayout(); bar.setSpacing(10); bar.addStretch(1)
        b1, b2 = button("恢复默认", width=100), button("保存设置", width=100)
        bar.addWidget(b1); bar.addWidget(b2); root.addLayout(bar)
        root.addStretch(1)
        b1.clicked.connect(self._reset); b2.clicked.connect(self._save)

    def _pick_default_dir(self, edit):
        d = QFileDialog.getExistingDirectory(self, "选择默认结果文件夹", edit.text() or "")
        if d:
            edit.setText(d)

    def _reset(self):
        for k, w in self.edits.items():
            v = config.DEFAULTS[k]
            if isinstance(w, QCheckBox):
                w.setChecked(v)
            elif isinstance(w, QComboBox):
                if k == "default_format":
                    shown = FORMAT_ITEMS[FORMAT_KEYS.index(v)]
                elif k == "default_mode":
                    shown = MODE_ITEMS[MODE_KEYS.index(v)]
                else:
                    shown = str(v)
                w.setCurrentText(shown)
            else:
                w.setText(_display_filename(str(v)) if k == "default_filename" else str(v))
        self.status_cb("就绪", 0, "已恢复默认设置（未保存）")

    def _save(self):
        for k, w in self.edits.items():
            v = w.isChecked() if isinstance(w, QCheckBox) else (
                w.currentText() if isinstance(w, QComboBox) else w.text())
            d = config.DEFAULTS[k]
            if k == "default_format":
                self.cfg[k] = FORMAT_KEYS[FORMAT_ITEMS.index(v)]
            elif k == "default_mode":
                self.cfg[k] = MODE_KEYS[MODE_ITEMS.index(v)]
            elif k == "default_filename":
                self.cfg[k] = _store_filename(v)
            elif isinstance(d, bool):
                self.cfg[k] = v
            elif isinstance(d, int):
                self.cfg[k] = int(float(v))
            elif isinstance(d, float):
                self.cfg[k] = float(v)
            else:
                self.cfg[k] = v
        p = config.save(self.cfg)
        self.status_cb("就绪", 0, "设置已保存：%s" % p)


HELP_TEXT = """<div style="font-size:14px; line-height:1.25; color:#243040;">
<a name="top"></a>
<h1 style="font-size:12pt; color:#1B2430; font-weight:700; line-height:1.25;">通信批量站距、站轨距计算工具（NearSiteTool）V2.0</h1>
<a name="sec1"></a><h2 style="color:#1B2430; font-size:12pt; font-weight:700; line-height:1.25;">一、软件简介</h2>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">这是一款用于工程规划建设中站点与站点、站点与线路最近距离批量匹配的工具，例如，通信基站的站间距、站轨距匹配，以及坐标格式转换等功能，软件主要特点为「快」「准」「稳」，2万×2万 级匹配实测1分钟以内，10万×10万 级设计目标 5 分钟内；站轨距和坐标转换支持 Excel / CSV 站点清单，邻站使用 Excel。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">解决的是海量站点两两算距离太慢、人工逐条量距易出错的问题。</p>
<a name="sec2"></a><h2 style="color:#1B2430; font-size:12pt; font-weight:700; line-height:1.25;">二、主要功能及特点</h2>
<ol style="font-size:14px; line-height:1.25;">
<li>批量邻站计算：匹配最小站距、范围距离、最近 N 站、共站匹配四种搜索模式。</li>
<li>批量站轨距计算：站点清单加线场景图层，求站点到线路的最近距离。</li>
<li>批量坐标转换：WGS84 / GCJ-02 / BD-09 互转及度分秒转十进制度。</li>
<li>模板与输出：一键下载模板、字段自动映射、结果默认存桌面「批量站距计算」文件夹、Excel / CSV 双格式、附运行日志。</li>
</ol>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">「快」「准」「稳」的关键参数如下。</p>
<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse; border:1px solid #E2E8F0; font-size:13px;">
<tr style="background:#F4F7FB;"><th align="left">维度</th><th align="left">口径</th><th align="left">状态</th></tr>
<tr><td>快</td><td>2万×2万 实测约 1.3 s（1 分钟以内）；10万×10万 设计目标 5 分钟内</td><td>前者已实测，后者为设计目标</td></tr>
<tr><td>准</td><td>精算按 WGS84 椭球测距，1 km 量级与主流 GIS 测距偏差 ≤1 m；速算与精算相差 1.6~4.1 m</td><td>1 m 为验收指标，差值为实测</td></tr>
<tr><td>稳</td><td>连续 3 次全流程无崩溃、取消 2 s 内响应、异常数据跳过并记日志、只新建不覆盖不删除</td><td>前两项已实测</td></tr>
</table>
<a name="sec3"></a><h2 style="color:#1B2430; font-size:12pt; font-weight:700; line-height:1.25;">三、数据准备</h2>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">批量邻站的站点清单只支持 Excel（.xlsx / .xls）；批量站轨距和坐标转换支持 Excel（.xlsx / .xls）及 CSV（.csv）。Excel 可含多个工作表，CSV 按单表读取且首行为字段名；点「浏览」旁「模板」可下载 Excel 模板。导入后确认站名、经度、纬度映射，模板一致时自动选好；三项为必填，其余列原样透传，度分秒自动转十进制度。</p>
<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse; border:1px solid #E2E8F0; font-size:13px;">
<tr style="background:#F4F7FB;"><th align="left">功能</th><th align="left">模板与工作表</th><th align="left">必填列</th><th align="left">说明</th></tr>
<tr><td>批量邻站计算</td><td>站点清单（输入站址 / 搜索站址）</td><td>站名、经度、纬度</td><td>两张工作表分别放待匹配站点与源站址库</td></tr>
<tr><td>批量站轨距计算</td><td>站轨距站点（Excel 工作簿或 CSV 单表） / 图层点串</td><td>站名、经度、纬度</td><td>另需线场景图层：KML / KMZ / SHP / GeoJSON / CSV 点串 / MIF</td></tr>
<tr><td>批量坐标转换</td><td>站点清单（Excel 工作簿或 CSV 单表）</td><td>站名、经度、纬度</td><td>选源、目标坐标系，或选度分秒转换</td></tr>
</table>
<h3 style="font-size:10.5pt; color:#1B2430; font-weight:700; line-height:1.25;">输入模板示例（工作表：输入站址）</h3>
<table border="1" cellspacing="0" cellpadding="6" style="border-collapse:collapse; border:1px solid #E2E8F0; font-size:13px;">
<tr style="background:#F4F7FB;"><th align="left">输入站址(需匹配)</th><th align="left">站点经度</th><th align="left">站点纬度</th><th align="left">其他1</th><th align="left">其他2</th></tr>
<tr><td>A点</td><td>108.37041</td><td>22.87723</td><td>示例</td><td>示例</td></tr>
</table>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">另一工作表「搜索站址」列头相同。结果表列为：输入站点名称、距离(米)、附近站点名称、附近站点经度、附近站点纬度及透传列。</p>
<a name="sec4"></a><h2 style="color:#1B2430; font-size:12pt; font-weight:700; line-height:1.25;">四、核心算法</h2>
<p style="font-size:14px; line-height:1.25; text-indent:28px;"><b>一句话原理</b>：以经纬度偏差框与有序索引把全量两两比较压缩为局部候选比较，再用整批读写消除逐格读写开销。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;"><b>1、范围剪枝</b>：按经纬度偏差框剔除不满足距离上限的点对，结果集合不变、比较量由平方级降为局部级。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;"><b>2、有序索引</b>：按纬度排序并二分定位邻近区间，候选检索不做全表扫描。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;"><b>3、批量读写</b>：一次读入、一次写出；判距用等价的轻量比较替代反三角与开方，仅输出时换算为米。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">距离模型两种：速算为球面模型，适合摸底与批量筛查；精算为 WGS84 椭球模型，用于正式核对与落图验收。1 km 量级两者相差 1.6~4.1 m，属模型差异；导出坐标统一 WGS84。</p>
<a name="sec5"></a><h2 style="color:#1B2430; font-size:12pt; font-weight:700; line-height:1.25;">五、操作步骤</h2>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">先下载模板，填好数据，再导入，选参数点击计算。运行结果默认存放在电脑桌面。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">点击「开始计算」即在桌面创建「批量站距计算」文件夹，批量邻站计算、批量站轨距计算、批量坐标转换三类结果表与运行日志统一存放于此；也可在「基本设置」中用「浏览」另选文件夹。线场景图层支持 SHP、KML、KMZ、GeoJSON、CSV 点串与 MIF。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">1、批量邻站计算：浏览导入 Excel → 确认工作表与字段映射 → 选搜索模式、距离上限、计算模式 → 开始计算 → 打开文件夹。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">2、批量站轨距计算：导入站点清单与线场景图层 → 确认字段映射 → 设置最近距离上限与计算模式 → 开始计算。</p>
<p style="font-size:14px; line-height:1.25; text-indent:28px;">3、批量坐标转换：导入 Excel 或 CSV 站点清单 → 选源坐标系、目标坐标系（或度分秒转换）→ 开始计算。</p>
</div>"""

HELP_SECTIONS = [
    ("一、软件简介", "sec1"), ("二、主要功能及特点", "sec2"), ("三、数据准备", "sec3"),
    ("四、核心算法", "sec4"), ("五、操作步骤", "sec5"),
]


class HelpTab(QWidget):
    """左侧目录 + 右侧内容 + 底部二维码联系作者区；右侧 8px 方形滑块滚动条。"""
    def __init__(self, status_cb):
        super().__init__()
        self.status_cb = status_cb
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 14, 10)
        root.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(10)
        self.toc = QListWidget()
        self.toc.setFixedWidth(180)
        self.toc.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.toc.addItems([n for n, _ in HELP_SECTIONS])
        self.toc.setCurrentRow(0)
        self.view = QTextBrowser()
        self.view.setHtml(HELP_TEXT)
        self.view.setOpenExternalLinks(True)
        self.view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        top.addWidget(self.toc)
        top.addWidget(self.view, 1)
        root.addLayout(top, 1)

        foot = QFrame()
        foot.setObjectName("helpFoot")
        foot.setStyleSheet("QFrame#helpFoot { background:#F5F7FA; border:1px solid #E2E8F0; border-radius:6px; }")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(14, 8, 14, 8)
        fl.setSpacing(14)
        self.qr_label = QLabel()
        self.qr_label.setFixedSize(120, 120)  # 五行联系信息需 120px 才不被裁
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setStyleSheet("background:#FFFFFF; border:1px solid #E2E8F0; border-radius:4px;")
        pm = qr_pixmap(112)
        if not pm.isNull():
            self.qr_label.setPixmap(pm)
        fl.addWidget(self.qr_label)
        self.info = QLabel(
            '<div style="font-size:13px; line-height:1.25;">'
            '<b style="font-size:14px; color:#1B2430;">联系作者</b><br>'
            '作者：通信民工<br>'
            '微信公众号：通信民工(Comdesigner)<br>'
            '博客：<a href="http://www.txmg.com" style="color:#0D84E8;">http://www.txmg.com</a><br>'
            'QQ：853665220 (@qq.com)'
            '</div>')
        self.info.setStyleSheet("font-weight:400;")
        self.info.setOpenExternalLinks(True)  # 点击网址直接跳浏览器看博客
        self.info.setFixedHeight(120)  # 与左侧二维码等高，且容得下五行信息
        self.info.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.info.setWordWrap(False)
        fl.addWidget(self.info, 1)
        root.addWidget(foot)
        self.toc.currentRowChanged.connect(self._goto)

    def _goto(self, row):
        if 0 <= row < len(HELP_SECTIONS):
            self.view.scrollToAnchor(HELP_SECTIONS[row][1])
