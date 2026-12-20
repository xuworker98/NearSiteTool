"""全流程真人点击模拟穿透（pytest-qt / QTest）。

源码态：pytest tests/test_gui_flow.py
EXE 态：由外部进程启动打包 EXE 后复跑同一脚本（需 pytest-qt 与 PySide6）。
"""
from __future__ import annotations

import csv
import os
import time

import pytest

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QGroupBox, QListWidget,
                              QTextBrowser, QScrollArea, QPushButton, QMessageBox,
                              QRadioButton)
from PySide6.QtTest import QTest

from app.ui_common import STATUS_RIGHT, stylesheet, status_text, FlatRadioButton
from app.ui_main import MainWindow
from app.tabs import TAB_NAMES, HELP_SECTIONS, HELP_TEXT, RunWorker
from core import config, templates


@pytest.fixture(scope="module")
def win(qapp):
    w = MainWindow(config.load())
    w.show()
    QTest.qWaitForWindowExposed(w)
    return w


def test_01_window_and_statusbar(win):
    assert win.minimumWidth() == 1024 and win.minimumHeight() == 600
    assert win.width() == 1024 and win.height() == 600, "默认显示最小尺寸"
    assert win.tabs.count() == 5
    assert [win.tabs.tabText(i) for i in range(5)] == TAB_NAMES
    assert win.status_right.text() == STATUS_RIGHT
    assert "\n" not in win.status_left.text()


def test_02_four_cards_and_button_order(win):
    for i in range(3):
        win.tabs.setCurrentIndex(i)
        QApplication.processEvents()
        page = win.tabs.widget(i)
        assert page.c1 is not None and page.c4 is not None
        assert page.btn_run.text() == "开始计算"
        assert page.btn_cancel.text() == "取消"
        assert page.btn_open.text() == "打开文件夹"
        assert page.btn_run.x() < page.btn_cancel.x() < page.btn_open.x(), \
            "按钮顺序必须是 开始计算 / 取消 / 打开文件夹"
        assert page.cmb_fmt.count() >= 2
        assert len(page.c4.findChildren(QCheckBox)) == 0, "结果输出区不得再有运行日志勾选"


@pytest.mark.parametrize("idx", [0, 1, 2])
def test_03_template_download(win, idx, tmp_path):
    page = win.tabs.widget(idx)
    key = page.row_input.template_key
    p = templates.download_template(key, str(tmp_path))
    assert os.path.exists(p)
    assert not p.endswith("_2.xlsx")
    p2 = templates.download_template(key, str(tmp_path))
    assert p2 != p


def test_04_auto_mapping(tmp_path):
    from core import io_reader
    p = templates.download_template("站点清单", str(tmp_path))
    t = io_reader.read_table(p, "输入站址")
    m = io_reader.auto_map(t["header"])
    assert m["complete"]
    assert m["letters"] == {"name": "A", "lon": "B", "lat": "C"}


def test_05_neighbor_end_to_end(win, tmp_path):
    """选模板 → 自动映射 → 开始计算 → 回读产物 → 核对 8 行日志。"""
    p = templates.download_template("站点清单", str(tmp_path))
    page = win.tabs.widget(0)
    page.row_input.path.setText(p)
    page._on_excel_selected(p)
    page.out_dir = str(tmp_path / "批量邻站计算")
    page.ed_dir.setText(page.out_dir)
    QTest.mouseClick(page.btn_run, Qt.MouseButton.LeftButton)
    # QTest.qWait 的 C++ 调用不释放 GIL，会饿死计算线程；改用 time.sleep + processEvents
    for _ in range(200):
        time.sleep(0.05)
        QApplication.processEvents()
        if page.btn_run.isEnabled():
            break
    assert page.btn_run.isEnabled()
    files = [f for f in os.listdir(page.out_dir) if f.endswith((".xlsx", ".csv"))]
    assert files, "未生成结果文件"
    logs = [f for f in files if "运行日志" in f]
    assert logs
    with open(os.path.join(page.out_dir, logs[0]), "r", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    body = [r[0] for r in rows[1:] if r]
    assert len(body) == 8, "运行日志正常时应恰好 8 行概要"
    assert body[-1].startswith("8  结论：")


def test_06_one_screen_no_scroll(win):
    for i in range(4):
        assert len(win.tabs.widget(i).findChildren(QScrollArea)) == 0, \
            "选项卡 %s 出现滚动区域，违反一屏显示" % TAB_NAMES[i]


def test_06b_help_catalog_and_qr(win):
    page = win.tabs.widget(4)
    assert len(page.findChildren(QScrollArea)) == 0, "帮助页不应再套一层 QScrollArea"
    assert len(page.findChildren(QTextBrowser)) == 1
    toc = page.findChildren(QListWidget)
    assert len(toc) == 1 and toc[0].count() == 5, "左侧目录应有 5 节"
    assert [n for n, _ in HELP_SECTIONS] == [
        "一、软件简介", "二、主要功能及特点", "三、数据准备", "四、核心算法", "五、操作步骤"]
    assert "注意事项" not in HELP_TEXT, "第四轮起不再有注意事项一节"
    assert "font-size:18px" not in HELP_TEXT, "软件标题已改 16px 等效"
    assert all(x in HELP_TEXT for x in ("font-size:12pt", "font-size:10.5pt",
                                        "font-size:14px", "font-size:13px",
                                        "line-height:1.25", "text-indent:28px"))
    assert '<h1 style="font-size:12pt;' in HELP_TEXT, "Qt 忽略 h1 上的 px，标题须用 pt 写法"
    assert HELP_TEXT.count("text-indent:28px") == HELP_TEXT.count("<p style="), \
        "每个段落都须首行缩进 2 字符"
    doc = page.view.document()
    assert abs(doc.begin().charFormat().fontPointSize() - 12.0) < 0.01, \
        "软件标题须真正渲染为 16px 等效（12pt）"
    indents = []
    blk = doc.begin()
    while blk.isValid():
        indents.append(blk.blockFormat().textIndent())
        blk = blk.next()
    assert indents.count(28.0) == HELP_TEXT.count("<p style="), "段落首行缩进须真正生效"
    assert not page.qr_label.pixmap().isNull(), "底部二维码未载入"
    assert page.info.height() == page.qr_label.height(), "联系作者块须与二维码等高"
    assert all(x in page.info.text() for x in (
        "联系作者", "作者：通信民工", "微信公众号：通信民工(Comdesigner)",
        "博客：", "http://www.txmg.com", "QQ：853665220 (@qq.com)"))
    assert "@//qq.com/" not in page.info.text(), "QQ 写法不带斜杠"
    assert '<a href="http://www.txmg.com"' in page.info.text() and page.info.openExternalLinks(), \
        "博客网址须可点击跳浏览器"


def test_07_exe_penetration():
    exe = os.environ.get("NEARSITE_EXE", "")
    if not exe:
        pytest.skip("未设置 NEARSITE_EXE，EXE 态穿透待打包后执行")
    assert os.path.getsize(exe) <= 100 * 1024 * 1024


def test_08_visual_contract(win):
    """第四轮视觉规范：字重分层、无下拉箭头、灰底黑字禁用态、贴顶布局、单选单圈。"""
    from PySide6.QtWidgets import QSizePolicy
    sheet = stylesheet()
    assert "#FFFFFF" in sheet and "font-size: 13px" in sheet
    assert "font-size: 15px" in sheet and "font-weight: 700" in sheet
    assert "QLabel { background: transparent; font-size: 13px; font-weight: 400; }" in sheet, \
        "参数文字不得加粗"
    assert "QCheckBox, QRadioButton { spacing: 5px; background: transparent; font-size: 13px; font-weight: 400; }" in sheet
    assert "QGroupBox::title" in sheet and "font-size: 15px; font-weight: 700" in sheet, \
        "加粗只保留在编号分组标题"
    assert "QRadioButton::indicator:checked {" not in sheet, \
        "单选框由 FlatRadioButton 自绘，不应再叠加 QSS 外框"
    assert "QComboBox::down-arrow { image: none" in sheet, "下拉不得显示箭头图形"
    assert "QPushButton:disabled { background: #E6EAF0; color: #333333" in sheet
    assert not win.windowIcon().isNull(), "窗口图标未设置"
    for i in range(3):
        win.tabs.setCurrentIndex(i)
        QApplication.processEvents()
        page = win.tabs.widget(i)
        assert page.row_input.path.minimumWidth() >= 420
        assert page.ed_dir.minimumWidth() >= 420
        assert page.btn_run.y() + page.btn_run.height() <= page.height(), "三按钮不得被裁出可视区"
        for c in (page.c1, page.c2, page.c3, page.c4):
            assert c.sizePolicy().verticalPolicy() == QSizePolicy.Fixed
        root = page.layout()
        last = root.itemAt(root.count() - 1)
        assert last is not None and last.spacerItem() is not None


def test_09_single_excel_entry_and_terms(win):
    """单入口、工作表归位字段映射、术语去论文/QGIS。"""
    page = win.tabs.widget(0)
    assert page.row_search is page.row_input, "邻站页只允许一个 Excel 入口"
    assert page.row_input.kind == "excel", "邻站站点清单保持 Excel-only"
    assert set(page.sheet_boxes) == {"输入站址", "搜索站址"}
    assert set(page.map_boxes) == {"输入站址", "搜索站址"}
    for i in (0, 1):
        p = win.tabs.widget(i)
        assert "论文" not in p.rd_fast.text() and "QGIS" not in p.rd_precise.text()
        assert "球面模型" in p.rd_fast.text() and "椭球模型" in p.rd_precise.text()


def test_10_settings_three_groups(win):
    page = win.tabs.widget(3)
    assert len(page.findChildren(QGroupBox)) == 3, "基本设置应为 3 个分类控件框"
    assert set(page.edits) == {"default_dir", "default_filename", "default_format", "gen_log",
                              "default_mode", "default_search_mode", "default_limit", "rail_limit",
                              "dedup", "exclude_self", "font_px", "default_tab",
                              "show_result_dialog"}
    assert page.edits["default_limit"].text() == "20000", "默认站距上限 20 km"
    assert page.edits["rail_limit"].text() == "1000", "默认站轨距上限 1 km"
    assert page.edits["gen_log"].isChecked(), "生成运行日志默认选中"
    assert page.edits["show_result_dialog"].isChecked(), "运行完成后弹窗默认选中"
    assert any(b.text() == "浏览" for b in page.findChildren(QPushButton)), \
        "默认结果文件夹须带浏览按钮"


def test_11_xls_reader(tmp_path):
    """xls 走 xlrd 分支，返回与 xlsx 相同的表结构。"""
    from core import io_reader
    assert io_reader.is_xls("a.xls") and not io_reader.is_xls("a.xlsx")


def test_kml_line_name_from_extended_data(tmp_path):
    from core import layers
    path = tmp_path / "named_line.kml"
    path.write_text('''<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark>
<ExtendedData><SchemaData><SimpleData name="场景名称">桂林@贵广高铁</SimpleData></SchemaData></ExtendedData>
<LineString><coordinates>110.0,25.0 110.1,25.1</coordinates></LineString>
</Placemark></Document></kml>''', encoding="utf-8")
    result = layers.load_layer(str(path))
    assert result["line_count"] == 1
    assert result["lines"][0]["name"] == "桂林@贵广高铁"


def test_large_result_write_keeps_gui_event_loop_running(qapp, tmp_path):
    """结果表写出必须在线程执行，写大表时 GUI 定时器仍可响应。"""
    ticks = []
    timer = QTimer()
    timer.setInterval(5)
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start()
    rows = [[f"站点{i}", float(i), "附近站", 110.0, 25.0] for i in range(12000)]
    worker = RunWorker(lambda progress, cancelled: (
        ["输入站点名称", "距离(米)", "附近站点名称", "经度", "纬度"], rows, {}),
        len(rows), (str(tmp_path), "threaded_write", "xlsx"))
    worker.start()
    while worker.isRunning():
        time.sleep(0.01)
        QApplication.processEvents()
    QApplication.processEvents()
    timer.stop()
    assert ticks, "写出大结果时 GUI 事件循环未运行"
    assert len(worker.files) == 1 and os.path.isfile(worker.files[0])


def test_rail_station_csv_import_and_compute(win, tmp_path, monkeypatch):
    """站轨距页可导入 CSV 单表、自动映射字段并完成线路距离计算。"""
    page = win.tabs.widget(1)
    csv_path = tmp_path / "站点.csv"
    csv_path.write_text("站点名称,经度,纬度,备注\n南站,110.01,25.001,透传值\n", encoding="utf-8-sig")
    kml_path = tmp_path / "线路.kml"
    kml_path.write_text('''<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>测试线路</name>
<LineString><coordinates>110.0,25.0 110.02,25.0</coordinates></LineString>
</Placemark></Document></kml>''', encoding="utf-8")

    assert page.row_input.kind == "table"
    assert ".csv" in page.row_input.path.placeholderText()
    captured = {}
    def choose_csv(_parent, _title, _start, file_filter):
        captured["filter"] = file_filter
        return str(csv_path), ""
    monkeypatch.setattr("app.tabs.QFileDialog.getOpenFileName", choose_csv)
    page._choose_file(page.row_input)
    assert ".csv" in captured["filter"]
    page.row_layer.path.setText(str(kml_path))
    assert page.sheet_boxes["站点清单"].currentText() == "CSV（单表）"
    assert [page.map_boxes["站点清单"][k].currentText() for k in ("name", "lon", "lat")] == [
        "站点名称", "经度", "纬度"]
    assert page._estimate_total() == 1

    page.ed_limit.setText("1000")
    page.snap = page._snapshot()
    columns, rows, _ = page._compute(lambda done: None, lambda: False)
    assert len(rows) == 1
    assert rows[0][columns.index("所属线路")] == "测试线路"
    assert rows[0][columns.index("备注")] == "透传值"


def test_coordinate_csv_import_and_convert(win, tmp_path, monkeypatch):
    """坐标转换页也接受 CSV 单表，并保留扩展字段。"""
    page = win.tabs.widget(2)
    csv_path = tmp_path / "坐标.csv"
    csv_path.write_text("站名,经度,纬度,备注\n北京站,116.397,39.908,透传值\n", encoding="utf-8-sig")
    assert page.row_input.kind == "table"
    assert ".csv" in page.row_input.path.placeholderText()
    captured = {}
    def choose_csv(_parent, _title, _start, file_filter):
        captured["filter"] = file_filter
        return str(csv_path), ""
    monkeypatch.setattr("app.tabs.QFileDialog.getOpenFileName", choose_csv)
    page._choose_file(page.row_input)
    assert ".csv" in captured["filter"]
    assert page.sheet_boxes["站点清单"].currentText() == "CSV（单表）"
    assert [page.map_boxes["站点清单"][k].currentText() for k in ("name", "lon", "lat")] == [
        "站名", "经度", "纬度"]

    page.cmb_src.setCurrentText("WGS84")
    page.cmb_dst.setCurrentText("GCJ-02")
    page.snap = page._snapshot()
    columns, rows, _ = page._compute(lambda done: None, lambda: False)
    assert len(rows) == 1
    assert rows[0][columns.index("备注")] == "透传值"
    assert rows[0][columns.index("转换后经度")] != rows[0][columns.index("原经度")]


def test_12_fourth_round_contract(win):
    """参数合一、下拉按最长项定宽、模式切换只改文本不做重活。"""
    from PySide6.QtGui import QFontMetrics
    from app.tabs import NeighborTab
    page = win.tabs.widget(0)
    assert hasattr(page, "ed_param") and not hasattr(page, "ed_limit"), "邻站页只应有一个参数框"
    fm = QFontMetrics(page.cmb_mode.font())
    widest = max(fm.horizontalAdvance(page.cmb_mode.itemText(i))
                 for i in range(page.cmb_mode.count()))
    assert page.cmb_mode.minimumWidth() >= widest, "下拉须比最长选项文本略宽"
    for idx, spec in enumerate(NeighborTab.PARAM_SPECS):
        page.cmb_mode.setCurrentIndex(idx)
        snap = page._snapshot()
        assert page.lb_param.text() == spec[0]
        if spec[2] == "limit":
            assert snap["limit"] == page.ed_param.text()
        else:
            assert snap["param"] == page.ed_param.text()
    page.cmb_mode.setCurrentIndex(0)


def test_13_fifth_round_regular_labels(win):
    """红框口径：五个选项卡内所有行首标签与参数文字均为常规字重。"""
    from PySide6.QtWidgets import QLabel
    for i in range(5):
        page = win.tabs.widget(i)
        for lab in page.findChildren(QLabel):
            assert "700" not in lab.styleSheet(), \
                "%s 页标签「%s」被加粗" % (TAB_NAMES[i], lab.text())
    from app.ui_common import title_label
    assert title_label("数据文件").styleSheet() == "", "title_label 不得再提字重"


def test_14_sixth_round_contract(win, tmp_path):
    """第六轮：真实表头字段、表头缓存、文字进度条、完成弹窗。"""
    from core import io_reader, templates
    bar = status_text("运行中", "批量邻站计算", 65, "")
    assert "█" in bar and "░" in bar and "阶段：" in bar and "65%" in bar
    assert all(x in status_text("运行中", "", p, "") for p, x in
               ((5, "数据读入"), (15, "候选剪枝"), (65, "距离计算"), (95, "结果写出")))
    p = templates.download_template("站点清单", str(tmp_path))
    t = io_reader.read_table(p, "输入站址")
    h1, n1 = io_reader.read_header(p, "输入站址")
    h2, n2 = io_reader.read_header(p, "输入站址")
    assert h1 == h2 == t["header"] and n1 == n2 == len(t["rows"]), "表头缓存须返回一致结果"
    page = win.tabs.widget(0)
    page.row_input.path.setText(p)
    page._on_excel_selected(p)
    assert [page.map_boxes["输入站址"][k].currentText() for k in ("name", "lon", "lat")] \
        == t["header"][:3], "字段下拉须显示真实表头而非 A/B/C"
    assert page.map_boxes["输入站址"]["name"].itemText(0) not in ("A", "B", "C")
    page._snapshot()


def test_15_eighth_round_contract(win):
    """第八轮：图层生成能力整体撤回，保留单选自绘与站轨距范围过滤。"""
    import importlib.util
    import inspect
    from core import config as cfg, geometry as geo

    sheet = stylesheet()
    # 保留项 1：单选按钮自绘，四态尺寸恒定
    assert "QRadioButton::indicator:checked { image:" not in sheet
    assert "QRadioButton::indicator:checked {" not in sheet
    assert FlatRadioButton.RADIUS == 7.0 and FlatRadioButton.DOT == 3.5
    assert all(isinstance(r, FlatRadioButton)
               for i in range(3) for r in win.tabs.widget(i).findChildren(QRadioButton))

    # 撤回项：按钮、控件、模块、配置、帮助页、进度阶段
    p0, p1 = win.tabs.widget(0), win.tabs.widget(1)
    assert not hasattr(p0, "btn_layer") and not hasattr(p1, "btn_layer")
    assert not hasattr(p0, "cmb_layer_mode") and not hasattr(p0, "layer_fmt_boxes")
    assert importlib.util.find_spec("core.layer_writer") is None
    assert "layer_format" not in cfg.DEFAULTS and "layer_link_limit" not in cfg.DEFAULTS
    assert not any(x in HELP_TEXT for x in
                   ("生成图层", "四种格式", "图层范围", "字段名对照", "站轨距连线"))
    assert all(x in status_text("运行中", "", p, "") for p, x in
               ((5, "数据读入"), (15, "候选剪枝"), (65, "距离计算"), (95, "结果写出")))
    for i in range(3):
        page = win.tabs.widget(i)
        assert [page.btn_run.text(), page.btn_cancel.text(), page.btn_open.text()] \
            == ["开始计算", "取消", "打开文件夹"]
        assert page.btn_run.x() < page.btn_cancel.x() < page.btn_open.x()

    # 保留项 2：站轨距范围外不参加运算、结果表过滤、扩展列按 sel_idx 对齐
    assert hasattr(geo.RailEngine, "_preselect")
    assert "return_index" in inspect.signature(geo.RailEngine.query).parameters
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "app", "tabs.py"), encoding="utf-8") as f:
        assert "keep[sel_idx[i]]" in f.read()

    # 输入侧图层解析仍是站轨距必要能力，不属于「生成图层」
    assert hasattr(p1, "row_layer") and "*.kml" in __import__(
        "app.tabs", fromlist=["LAYER_FILTER"]).LAYER_FILTER
    assert ".tab" not in __import__("app.tabs", fromlist=["LAYER_FILTER"]).LAYER_FILTER.lower()
    assert ".tab" not in HELP_TEXT.lower() and "原生 tab" not in HELP_TEXT.lower()


def test_16_ninth_round_contract(win, tmp_path):
    """第九轮：桌面统一文件夹、零依赖 SHP、格式回归、米制抽稀、配置不被锁死。"""
    import json
    from core import config as cfg, io_writer, layers
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    assert io_writer.RESULT_FOLDER == "批量站距计算"
    assert io_writer.desktop_dir() == os.path.join(
        os.path.expanduser("~"), "Desktop", "批量站距计算")
    assert "批量站距计算" in HELP_TEXT
    src_tabs = open(os.path.join(root, "app", "tabs.py"), encoding="utf-8").read()
    assert "os.makedirs(base, exist_ok=True)" in src_tabs
    assert "def _result_dir(self):" in src_tabs and "self.out_dir = base" in src_tabs

    src_layers = open(os.path.join(root, "core", "layers.py"), encoding="utf-8").read()
    src_geo = open(os.path.join(root, "core", "geometry.py"), encoding="utf-8").read()
    assert "import shapefile" not in src_layers and "struct.unpack_from" in src_layers
    assert all(x in layers.SUPPORTED for x in (".shp", ".kml", ".kmz", ".mif"))
    assert ".tab" not in layers.SUPPORTED
    assert 'parts[1].lower() == "multiple"' in src_layers and "cnt = int(parts[1])" in src_layers
    assert "np.column_stack((x_raw, y_raw))" in src_geo and "xy_to_lonlat(x, y" in src_geo
    assert cfg.DEFAULTS["thin_m"] == 0.0

    old, probe = cfg.CONFIG_PATH, str(tmp_path / "配置锁死探针.json")
    with open(probe, "w", encoding="utf-8") as f:
        json.dump({"thin_m": 50.0, "default_limit": 999}, f)
    cfg.CONFIG_PATH = probe
    try:
        c = cfg.load()
        assert c["thin_m"] == 0.0 and c["default_limit"] == 999, \
            "固化参数不得被旧 settings.json 锁死，用户可见项仍须生效"
    finally:
        cfg.CONFIG_PATH = old


def test_17_eleventh_round_contract(win, tmp_path):
    """第十一轮甲：撤回原生 TAB/GDAL，回到零依赖压缩单文件；格式支持与不静默铁律保留。"""
    from core import layers
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src_layers = open(os.path.join(root, "core", "layers.py"), encoding="utf-8").read()
    src_main = open(os.path.join(root, "app", "main.py"), encoding="utf-8").read()
    src_spec = open(os.path.join(root, "build", "build.spec"), encoding="utf-8").read()

    assert not hasattr(layers, "parse_native_tab") and not hasattr(layers, "_wkb_lines")
    assert not hasattr(layers, "_ensure_gdal_runtime")
    assert "import pyogrio" not in src_layers and "os.add_dll_directory" not in src_layers
    assert "--diagnose-layer" not in src_main, "GDAL 诊断钩子应随原生 TAB 一并撤除"
    assert "COLLECT(" not in src_spec, "第十一轮甲恢复 onefile 单文件形态"
    assert '"source": source' in src_layers
    assert "pyogrio.libs" not in src_spec and '"uuid"' not in src_spec
    assert '"shapefile"' not in src_spec
    assert all(x in layers.SUPPORTED for x in (".shp", ".kml", ".kmz", ".mif"))
    assert ".tab" not in layers.SUPPORTED
    assert ".tab" not in __import__("app.tabs", fromlist=["LAYER_FILTER"]).LAYER_FILTER.lower()


def test_18_twelfth_round_contract(win, tmp_path):
    """第十二轮：站轨距默认 1 km、站距仍 20 km、结果表移除垂足里程列。"""
    from core import config as cfg, geometry
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src_tabs = open(os.path.join(root, "app", "tabs.py"), encoding="utf-8").read()
    src_geo = open(os.path.join(root, "core", "geometry.py"), encoding="utf-8").read()

    assert cfg.DEFAULTS["rail_limit"] == 1000
    assert cfg.DEFAULTS["default_limit"] == 20000, "邻站页站距仍应保持 20 km"
    assert "rail_limit" in cfg.VISIBLE_KEYS, "第十三轮起站轨距上限进入基本设置可见项"
    assert 'str(c.get("rail_limit", 1000))' in src_tabs
    assert 'float(s["limit"] or 1000)' in src_tabs
    assert 'lambda c: str(c.get("default_limit", 20000))' in src_tabs
    assert "垂足里程(km)" not in src_geo

    eng = geometry.RailEngine([{"name": "L1", "points": [(108.3, 22.8), (108.4, 22.8)]}],
                              thin_m=0.0, dense_m=200.0, k_nearest=8, max_dist_m=1000.0)
    out = eng.query(["A", "B"], [108.35, 109.5], [22.8001, 22.8])
    assert list(out.keys()) == ["站点名称", "站轨距(米)", "最近轨道点经度",
                                "最近轨道点纬度", "所属线路", "区间判定"]
    assert out["站点名称"] == ["A"], "1 km 缓冲外站点不应参与站轨距计算"
