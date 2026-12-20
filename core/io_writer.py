"""结果输出：桌面统一结果文件夹（第九轮），xlsx/CSV 双格式，运行日志 8 行概要。"""
from __future__ import annotations

import csv
import os
from datetime import datetime

from openpyxl import Workbook

from .templates import _unique_path

RESULT_HEADER = ["输入站点名称", "距离(米)", "附近站点名称", "附近站点经度", "附近站点纬度"]

# 第九轮：三类结果统一放桌面同一个文件夹，点击开始计算时同步创建。
RESULT_FOLDER = "批量站距计算"


def desktop_dir(tab_name=None):
    """返回统一结果文件夹；tab_name 保留仅为兼容旧调用，不再按选项卡分目录。"""
    return os.path.join(os.path.expanduser("~"), "Desktop", RESULT_FOLDER)


def make_log_lines(app_name, tab_name, started, ended, input_desc, hygiene_desc,
                   result_desc, out_desc, conclusion, errors=None):
    """固定 8 行概要；仅错误时追加错误明细。"""
    lines = [
        "1  软件与版本：%s V2.0" % app_name,
        "2  运行时间：%s → %s（%.1f 秒）" % (started, ended, (ended - started).total_seconds()),
        "3  功能模式：%s" % tab_name,
        "4  输入：%s" % input_desc,
        "5  数据体检：%s" % hygiene_desc,
        "6  运行结果：%s" % result_desc,
        "7  输出：%s" % out_desc,
        "8  结论：%s" % conclusion,
    ]
    if errors:
        lines.append("错误明细：")
        lines += ["  " + e for e in errors]
    return lines


def _write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_result(out_dir, filename, columns, rows, fmt="xlsx", log_lines=None, extra_sheets=None):
    """fmt: xlsx / csv / both；返回产出文件列表。只新建不覆盖。"""
    os.makedirs(out_dir, exist_ok=True)
    base = _unique_path(os.path.join(out_dir, filename))
    stem, _ = os.path.splitext(base)
    produced = []
    sheets = {"计算结果": (columns, rows)}
    if extra_sheets:
        sheets.update(extra_sheets)
    if fmt in ("xlsx", "both"):
        p = stem + ".xlsx"
        wb = Workbook(write_only=True)
        for name, (h, r) in sheets.items():
            ws = wb.create_sheet(name)
            ws.append(list(h))
            for row in r:
                ws.append(list(row))
        if log_lines:
            ws = wb.create_sheet("运行日志")
            for line in log_lines:
                ws.append([line])
        wb.save(p)
        produced.append(p)
    if fmt in ("csv", "both"):
        for name, (h, r) in sheets.items():
            p = _unique_path(os.path.join(out_dir, "%s_%s.csv" % (os.path.basename(stem), name)))
            _write_csv(p, h, r)
            produced.append(p)
        if log_lines:
            p = _unique_path(os.path.join(out_dir, "%s_运行日志.csv" % os.path.basename(stem)))
            _write_csv(p, ["运行日志"], [[x] for x in log_lines])
            produced.append(p)
    return produced


def default_filename(tab_name):
    return "%s_计算结果_%s" % (tab_name, datetime.now().strftime("%Y%m%d_%H%M%S"))
