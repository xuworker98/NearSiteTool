"""批量读入与字段自动映射：一次性成数组，禁止逐行读写。

第六轮：新增 read_header() 只取首行字段名与行数，按 (路径, mtime_ns, size, sheet) 缓存；
字段映射与行数估算不再重复整表读取（7 万行级提速）。
"""
from __future__ import annotations

import csv
import os

from openpyxl import load_workbook

from .hygiene import detect_swap_columns

ALIASES = {
    "name": ("站名", "站点名称", "名称", "基站名称", "输入站址", "搜索站址", "输入站点名称", "站址", "站址名称"),
    "lon": ("经度", "站点经度", "lng", "lon", "longitude", "x"),
    "lat": ("纬度", "站点纬度", "lat", "latitude", "y"),
}

# 表头/行数缓存：只存轻量元数据，不缓存整表 rows，避免 7 万行级驻留内存。
_META_CACHE = {}
_META_LIMIT = 32


def is_csv(path):
    return os.path.splitext(path)[1].lower() == ".csv"


def is_xls(path):
    return os.path.splitext(path)[1].lower() == ".xls"


def _xls_rows(path, sheet=None):
    """旧版 .xls 走 xlrd，返回 (rows, sheetnames, used_sheet)，与 openpyxl 口径一致。"""
    import xlrd
    wb = xlrd.open_workbook(path)
    names = list(wb.sheet_names())
    ws = wb.sheet_by_name(sheet) if sheet and sheet in names else wb.sheet_by_index(0)
    rows = [list(ws.row_values(i)) for i in range(ws.nrows)]
    return rows, names, ws.name


def list_sheets(path):
    if is_csv(path):
        return []
    if is_xls(path):
        return _xls_rows(path)[1]
    wb = load_workbook(path, read_only=True, data_only=True)
    names = list(wb.sheetnames)
    wb.close()
    return names


def _read_csv(path, encoding=None):
    enc = encoding or "utf-8-sig"
    try:
        with open(path, "r", encoding=enc, newline="") as f:
            rows = list(csv.reader(f))
    except UnicodeDecodeError:
        with open(path, "r", encoding="gbk", newline="") as f:
            rows = list(csv.reader(f))
        enc = "gbk"
    if not rows:
        return {"header": [], "rows": [], "sheets": [], "sheet": None, "encoding": enc}
    return {"header": [str(x) for x in rows[0]], "rows": rows[1:],
            "sheets": [], "sheet": None, "encoding": enc}


def read_table(path, sheet=None):
    if is_csv(path):
        return _read_csv(path)
    if is_xls(path):
        rows, names, used = _xls_rows(path, sheet)
        if not rows:
            return {"header": [], "rows": [], "sheets": names, "sheet": used, "encoding": "xls"}
        return {"header": ["" if x is None else str(x) for x in rows[0]], "rows": rows[1:],
                "sheets": names, "sheet": used, "encoding": "xls"}
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb[wb.sheetnames[0]]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    if not rows:
        return {"header": [], "rows": [], "sheets": [], "sheet": ws.title, "encoding": "xlsx"}
    header = ["" if x is None else str(x) for x in rows[0]]
    return {"header": header, "rows": rows[1:], "sheets": list_sheets(path),
            "sheet": ws.title, "encoding": "xlsx"}


def _meta_key(path, sheet):
    st = os.stat(path)
    return (os.path.abspath(path), st.st_mtime_ns, st.st_size, sheet or "")


def _text(x):
    return "" if x is None else str(x)


def read_header(path, sheet=None):
    """只读首行字段名 + 行数，返回 (header, row_count)；带 mtime+size 缓存。

    xlsx 用 read_only 且只迭代第 1 行；xls 直接取 row_values(0)/nrows；
    CSV 用文本行计数不解析单元格。任何情况下都不构造整表 rows。
    """
    key = _meta_key(path, sheet)
    hit = _META_CACHE.get(key)
    if hit is not None:
        return list(hit[0]), hit[1]
    if is_csv(path):
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                first = next(csv.reader(f), [])
        except UnicodeDecodeError:
            with open(path, "r", encoding="gbk", newline="") as f:
                first = next(csv.reader(f), [])
        with open(path, "rb") as f:
            n = sum(1 for _ in f)
        header, count = [_text(x) for x in first], max(0, n - 1)
    elif is_xls(path):
        import xlrd
        wb = xlrd.open_workbook(path, on_demand=True)
        names = list(wb.sheet_names())
        ws = wb.sheet_by_name(sheet) if sheet and sheet in names else wb.sheet_by_index(0)
        header = [_text(x) for x in ws.row_values(0)] if ws.nrows else []
        count = max(0, ws.nrows - 1)
        wb.release_resources()
    else:
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb[wb.sheetnames[0]]
        row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
        header = [_text(x) for x in row]
        count = max(0, (ws.max_row or 1) - 1)
        wb.close()
    if len(_META_CACHE) >= _META_LIMIT:
        _META_CACHE.clear()
    _META_CACHE[key] = (tuple(header), count)
    return list(header), count


def auto_map(header):
    """表头语义唯一匹配 → 自动选取；歧义时返回候选，禁止任意性破平。"""
    norm = [h.strip().lower().replace(" ", "") for h in header]
    found, ambiguous = {}, {}
    for key, words in ALIASES.items():
        hits = [i for i, h in enumerate(norm) if any(w.lower() in h or h in w.lower() for w in words)]
        if len(hits) == 1:
            found[key] = hits[0]
        elif len(hits) > 1:
            ambiguous[key] = hits
            found[key] = hits[0]
    if "name" not in found and "lon" not in found and "lat" not in found and len(header) >= 3:
        found = {"name": 0, "lon": 1, "lat": 2}
    required = all(k in found for k in ("name", "lon", "lat"))
    return {"map": found, "ambiguous": ambiguous, "complete": required,
            "letters": {k: chr(65 + v) if v < 26 else str(v + 1) for k, v in found.items()}}


def extract_columns(table, mapping):
    """返回 (names, lons, lats, extra_header, extra_rows)。"""
    i_n, i_lo, i_la = mapping["name"], mapping["lon"], mapping["lat"]
    used = {i_n, i_lo, i_la}
    extra_idx = [i for i in range(len(table["header"])) if i not in used]
    extra_header = [table["header"][i] for i in extra_idx]
    names, lons, lats, extra_rows = [], [], [], []
    for r in table["rows"]:
        def get(i):
            return r[i] if i < len(r) else None
        names.append(get(i_n)); lons.append(get(i_lo)); lats.append(get(i_la))
        extra_rows.append([get(i) for i in extra_idx])
    return names, lons, lats, extra_header, extra_rows


def detect_swap(table, mapping, report):
    """整列写反时交换映射，并在体检报告留痕。"""
    import numpy as np
    from .hygiene import parse_number
    lo, la = [], []
    for r in table["rows"][:500]:
        a, _ = parse_number(r[mapping["lon"]] if mapping["lon"] < len(r) else None, "lon")
        b, _ = parse_number(r[mapping["lat"]] if mapping["lat"] < len(r) else None, "lat")
        if a is not None and b is not None:
            lo.append(a); la.append(b)
    if len(lo) >= 5 and detect_swap_columns(lo, la):
        mapping["lon"], mapping["lat"] = mapping["lat"], mapping["lon"]
        report.fixed["swap"] += len(lo)
        return True
    return False
