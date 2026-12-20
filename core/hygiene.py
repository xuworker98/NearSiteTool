"""数据体检：A 类自动修正 / B 类只提醒 / C 类业务口径由用户拍板。

原则：有唯一客观答案的直接改；有歧义的只提醒，禁止自行取值。
"""
from __future__ import annotations

import math
import re
import unicodedata

import numpy as np

DMS_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*[°度]\s*(\d+(?:\.\d+)?)\s*['′分]\s*(\d+(?:\.\d+)?)\s*[\"″秒]?\s*([EeWwNnSs东南西北])?\s*$")
CHINA_LON = (73.0, 135.0)
CHINA_LAT = (18.0, 54.0)


def _normalize_text(v):
    if v is None:
        return ""
    s = unicodedata.normalize("NFKC", str(v))
    return re.sub(r"\s+", " ", s.replace("\u200b", "").replace("\ufeff", "")).strip()


def parse_dms(s):
    """度分秒 → 十进制度；无法解析返回 None。"""
    t = _normalize_text(s)
    m = DMS_RE.match(t)
    if not m:
        return None
    d, mi, se, hemi = float(m.group(1)), float(m.group(2)), float(m.group(3)), (m.group(4) or "").upper()
    val = abs(d) + mi / 60.0 + se / 3600.0
    if d < 0 or hemi in ("W", "S", "西", "南"):
        val = -val
    return val


def parse_number(s, kind="lon"):
    """数值/度分秒统一解析；返回 (值或 None, 是否度分秒转换)。"""
    t = _normalize_text(s)
    if not t:
        return None, False
    if DMS_RE.match(t):
        return parse_dms(t), True
    try:
        v = float(t.replace(",", ""))
    except ValueError:
        return None, False
    if not math.isfinite(v):
        return None, False
    limit = 180.0 if kind == "lon" else 90.0
    if abs(v) > limit:
        return None, False
    return v, False


class HygieneReport:
    def __init__(self):
        self.fixed = {"dms": 0, "fullwidth": 0, "swap": 0, "name": 0, "dedup": 0}
        self.warnings = []
        self.skipped = []

    def summary(self):
        n = sum(self.fixed.values())
        return "自动修正 %d 行（度分秒 %d、全角空白 %d、列互换 %d、站名 %d、去重 %d）；提醒 %d 项；跳过 %d 行" % (
            n, self.fixed["dms"], self.fixed["fullwidth"], self.fixed["swap"],
            self.fixed["name"], self.fixed["dedup"], len(self.warnings), len(self.skipped))

    def detail_lines(self):
        out = ["[自动修正] " + self.summary()]
        out += ["[提醒] " + w for w in self.warnings]
        out += ["[跳过] " + w for w in self.skipped]
        return out


def clean_records(names, lons, lats, dedup=True, exclude_self=False, self_names=None):
    """返回 (names, lon_array, lat_array, keep_index, report)。keep_index 可回带扩展列。"""
    rep = HygieneReport()
    n = len(names)
    nm, lo, la, keep = [], [], [], []
    seen = set()
    for i in range(n):
        raw_n, raw_lo, raw_la = names[i], lons[i], lats[i]
        name = _normalize_text(raw_n)
        if name != str(raw_n or ""):
            rep.fixed["name"] += 1
        if _normalize_text(raw_lo) != str(raw_lo or "") or _normalize_text(raw_la) != str(raw_la or ""):
            rep.fixed["fullwidth"] += 1
        a, is_dms1 = parse_number(raw_lo, "lon")
        b, is_dms2 = parse_number(raw_la, "lat")
        if is_dms1 or is_dms2:
            rep.fixed["dms"] += 1
        if a is None or b is None:
            rep.skipped.append("第 %d 行：经纬度为空或非数值" % (i + 2))
            continue
        # 注意：经度本就可 >90°（如 108°E），单行级不得据 |lon|>90 判定"列写反"。
        # 整列写反只在映射层由 io_reader.detect_swap() 依统计判据处理。
        if not (CHINA_LON[0] <= a <= CHINA_LON[1] and CHINA_LAT[0] <= b <= CHINA_LAT[1]):
            rep.warnings.append("第 %d 行坐标 (%.5f, %.5f) 超出常用业务区域，仅提醒未修改" % (i + 2, a, b))
        if dedup and name in seen:
            rep.fixed["dedup"] += 1
            continue
        seen.add(name)
        if exclude_self and self_names and name in self_names:
            rep.fixed["dedup"] += 1
            continue
        nm.append(name)
        lo.append(a)
        la.append(b)
        keep.append(i)
    return (nm, np.asarray(lo, dtype=np.float64), np.asarray(la, dtype=np.float64),
            np.asarray(keep, dtype=np.int64), rep)


def detect_swap_columns(lons, lats):
    """整列写反检测：返回是否需要交换。判据缺输入时必须失效停手。"""
    lo = np.asarray(lons, dtype=np.float64)
    la = np.asarray(lats, dtype=np.float64)
    ok = np.isfinite(lo) & np.isfinite(la)
    if ok.sum() < 5:
        return False
    lo, la = lo[ok], la[ok]
    score_keep = np.mean((np.abs(lo) <= 180) & (np.abs(la) <= 90))
    score_swap = np.mean((np.abs(la) <= 180) & (np.abs(lo) <= 90))
    hit_keep = np.mean((lo >= CHINA_LON[0]) & (lo <= CHINA_LON[1]) & (la >= CHINA_LAT[0]) & (la <= CHINA_LAT[1]))
    hit_swap = np.mean((la >= CHINA_LON[0]) & (la <= CHINA_LON[1]) & (lo >= CHINA_LAT[0]) & (lo <= CHINA_LAT[1]))
    return (score_swap > score_keep) and (hit_swap > hit_keep + 0.2)
