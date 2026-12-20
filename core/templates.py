"""内嵌模板生成：浏览按钮后的「下载模板」，不随 EXE 附带外部模板文件。"""
from __future__ import annotations

import csv
import os
from datetime import datetime

from openpyxl import Workbook

TEMPLATES = {
    "站点清单": {
        "file": "模板_站点清单.xlsx",
        "sheets": {
            "输入站址": [["输入站址(需匹配)", "站点经度", "站点纬度", "其他1", "其他2"],
                       ["A点", 108.37041, 22.87723, "示例", "示例"]],
            "搜索站址": [["搜索站址(源站址库)", "站点经度", "站点纬度", "其他1", "其他2"],
                       ["B点", 108.37120, 22.87810, "示例", "示例"]],
            "填写说明": [["字段", "含义", "示例", "是否必填"],
                       ["站名", "站点唯一名称", "A点", "是"],
                       ["经度", "十进制度或度分秒", "108.37041", "是"],
                       ["纬度", "十进制度或度分秒", "22.87723", "是"]],
        },
    },
    "站轨距站点": {
        "file": "模板_站点清单_站轨距.xlsx",
        "sheets": {"站点清单": [["站名", "经度", "纬度", "其他1"], ["A点", 108.37041, 22.87723, "示例"]]},
    },
    "图层点串": {
        "file": "模板_图层点串.csv",
        "csv": [["线路名称", "序号", "经度", "纬度"],
                ["示例线路", 1, 108.36000, 22.87000],
                ["示例线路", 2, 108.37000, 22.87500],
                ["示例线路", 3, 108.38000, 22.88000]],
    },
    "坐标转换": {
        "file": "模板_坐标转换.xlsx",
        "sheets": {"站点清单": [["站名", "经度", "纬度", "坐标系", "其他1"],
                            ["A点", 108.37041, 22.87723, "WGS84", "示例"]]},
    },
}


def _unique_path(path):
    """只新建、不覆盖：重名追加 _YYYYMMDD_HHMMSS 或序号。"""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    cand = stem + "_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ext
    k = 2
    while os.path.exists(cand):
        cand = "%s_%d%s" % (stem, k, ext)
        k += 1
    return cand


def download_template(key, out_dir):
    """生成模板到 out_dir，返回实际文件路径。"""
    if key not in TEMPLATES:
        raise ValueError("未知模板：%s" % key)
    t = TEMPLATES[key]
    os.makedirs(out_dir, exist_ok=True)
    path = _unique_path(os.path.join(out_dir, t["file"]))
    if "csv" in t:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(t["csv"])
    else:
        wb = Workbook()
        wb.remove(wb.active)
        for name, rows in t["sheets"].items():
            ws = wb.create_sheet(name)
            for r in rows:
                ws.append(r)
        wb.save(path)
    return path
