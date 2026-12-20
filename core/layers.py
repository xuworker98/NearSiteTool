"""线场景图层解析：KML / KMZ / MIF / SHP / GeoJSON / CSV 点串 → 统一 LineSet。

全标准库零依赖（struct / zipfile / xml.etree / json / csv），不打包 GDAL。
"""
from __future__ import annotations

import csv
import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET

SUPPORTED = (".kml", ".kmz", ".mif", ".shp", ".geojson", ".json", ".csv")


class LayerError(Exception):
    pass


def _as_lines(items):
    lines = []
    for name, pts in items:
        pts = [(float(a), float(b)) for a, b in pts if a is not None and b is not None]
        if len(pts) >= 2:
            lines.append({"name": name or "未命名线路", "points": pts})
    if not lines:
        raise LayerError("图层文件未解析到任何折线（至少需要 2 个顶点的线段）")
    return lines


def parse_kml_bytes(data):
    root = ET.fromstring(data)
    ns = {"k": root.tag.split("}")[0].strip("{")} if "}" in root.tag else {}
    tag = lambda t: ("{%s}%s" % (ns["k"], t)) if ns else t
    out = []
    for pm in root.iter(tag("Placemark")):
        nm = pm.find(tag("name"))
        name = (nm.text or "").strip() if nm is not None else ""
        if not name:
            # GIS 导出的 KML 常把线路名放在 ExtendedData/SimpleData，而不是 Placemark/name。
            name_fields = ("场景名称", "线路名称", "线路名", "名称", "name", "Name")
            for node in pm.iter():
                local = node.tag.rsplit("}", 1)[-1]
                if local == "SimpleData" and node.attrib.get("name") in name_fields:
                    name = (node.text or "").strip()
                    if name:
                        break
                elif local == "Data" and node.attrib.get("name") in name_fields:
                    value = next((child for child in node if child.tag.rsplit("}", 1)[-1] == "value"), None)
                    name = (value.text or "").strip() if value is not None else ""
                    if name:
                        break
        for ls in pm.iter(tag("coordinates")):
            pts = []
            for tok in re.split(r"\s+", (ls.text or "").strip()):
                if not tok:
                    continue
                c = tok.split(",")
                if len(c) >= 2:
                    try:
                        pts.append((float(c[0]), float(c[1])))
                    except ValueError:
                        continue
            if len(pts) >= 2:
                out.append((name, pts))
    return _as_lines(out)


def parse_kml(path):
    with open(path, "rb") as f:
        data = f.read()
    if path.lower().endswith(".kmz"):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".kml")]
            if not names:
                raise LayerError("KMZ 内未找到 .kml 文件")
            data = z.read(names[0])
    return parse_kml_bytes(data)


def parse_geojson(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        obj = json.load(f)
    out = []

    def walk(o, name=None):
        if isinstance(o, dict):
            t = o.get("type")
            if t == "Feature":
                walk(o.get("geometry"), (o.get("properties") or {}).get("name") or name)
            elif t == "LineString":
                out.append((name, [tuple(p[:2]) for p in o.get("coordinates", [])]))
            elif t == "MultiLineString":
                for c in o.get("coordinates", []):
                    out.append((name, [tuple(p[:2]) for p in c]))
            elif t in ("FeatureCollection", "GeometryCollection"):
                for g in o.get("features", o.get("geometries", [])):
                    walk(g, name)
    walk(obj)
    return _as_lines(out)


def parse_mif(path):
    """MapInfo MIF/MID 明文交换格式：读 Pline 顶点，MID 取线路名。"""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        txt = f.read()
    lines = txt.splitlines()
    ncols = 0
    for i, ln in enumerate(lines):
        if ln.strip().lower().startswith("columns"):
            ncols = int(ln.split()[1])
            break
    mid = os.path.splitext(path)[0] + ".mid"
    mid_rows = []
    if os.path.exists(mid):
        with open(mid, "r", encoding="utf-8-sig", errors="replace") as f:
            mid_rows = [next(csv.reader([r]), []) for r in f]
    out = []
    i, obj = 0, 0

    def read_points(cnt):
        nonlocal i
        seg = []
        for _ in range(cnt):
            if i >= len(lines):
                raise LayerError("MIF 折线坐标行不足，文件可能被截断（不静默返回部分顶点）")
            xy = lines[i].strip().split()[:2]
            i += 1
            if len(xy) == 2:
                seg.append((float(xy[0]), float(xy[1])))
        return seg

    while i < len(lines):
        s = lines[i].strip()
        if s.lower().startswith("pline"):
            parts = s.split()
            multiple = len(parts) >= 2 and parts[1].lower() == "multiple"
            i += 1
            allpts = []
            if multiple:
                # 标准 MIF 多段：Pline Multiple <段数>，每段先一行 <点数> 再若干坐标行
                n = int(parts[2]) if len(parts) > 2 else 1
                for _ in range(n):
                    if i >= len(lines):
                        raise LayerError("MIF 多段点数行缺失，文件可能被截断")
                    cnt = int(lines[i].strip().split()[0]); i += 1
                    allpts.append(read_points(cnt))
            else:
                # 标准 MIF 单段：Pline <点数>，点数直接写在 Pline 行内
                cnt = int(parts[1]) if len(parts) > 1 else 0
                allpts.append(read_points(cnt))
            name = (mid_rows[obj][0] if obj < len(mid_rows) and mid_rows[obj] else "线路%d" % (obj + 1))
            for pts in allpts:
                out.append((name, pts))
            obj += 1
            continue
        i += 1
    return _as_lines(out)


def parse_shp(path):
    """零依赖读取 ESRI Shapefile 折线主体（仅标准库 struct，不需要 pyshp）。

    .shp 自身已含完整几何，故不依赖同目录的 .shx/.dbf；线路名按顺序编号，
    不读取 .dbf 属性表。支持 PolyLine(3) / PolyLineM(23) / PolyLineZ(13)，
    Z/M 值不参与距离计算。**按 NumParts 切分多段**，避免把不连续段连成一条直线。
    文件损坏或非线类型一律抛 LayerError，绝不静默返回部分顶点。
    """
    import struct
    with open(path, "rb") as f:
        head = f.read(100)
        if len(head) < 100:
            raise LayerError("SHP 文件头不足 100 字节，文件可能损坏")
        code, = struct.unpack_from(">i", head, 0)
        ver, file_type = struct.unpack_from("<ii", head, 28)
        if code != 9994 or ver != 1000:
            raise LayerError("不是有效的 ESRI Shapefile（file code=%s，version=%s）" % (code, ver))
        if file_type not in (3, 13, 23):
            raise LayerError("所选 SHP 不是线图层（文件头 shapeType=%s），请选择折线图层" % file_type)
        out, idx = [], 0
        while True:
            rh = f.read(8)
            if not rh:
                break
            if len(rh) < 8:
                raise LayerError("SHP 记录头被截断（第 %d 条）" % (idx + 1))
            _, clen = struct.unpack_from(">ii", rh)
            if clen < 4:
                continue
            body = f.read(clen * 2)
            if len(body) < clen * 2 or len(body) < 8:
                raise LayerError("SHP 记录内容被截断（第 %d 条）" % (idx + 1))
            idx += 1
            st, = struct.unpack_from("<i", body, 0)
            if st == 0:                       # Null Shape
                continue
            if st not in (3, 13, 23):
                raise LayerError("SHP 含非线类型对象（shapeType=%s），请选择线图层" % st)
            nparts, npoints = struct.unpack_from("<ii", body, 36)
            if nparts < 1 or npoints < 2:
                continue
            parts = list(struct.unpack_from("<%di" % nparts, body, 44))
            off = 44 + 4 * nparts
            if len(body) < off + 16 * npoints:
                raise LayerError("SHP 坐标区被截断（第 %d 条）" % idx)
            pts = [struct.unpack_from("<2d", body, off + 16 * k) for k in range(npoints)]
            for j, end in enumerate(parts[1:] + [npoints]):
                seg = pts[parts[j]:end]
                if len(seg) >= 2:
                    name = "线路%d" % idx if nparts == 1 else "线路%d-段%d" % (idx, j + 1)
                    out.append((name, seg))
    return _as_lines(out)


def parse_csv_points(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    need = {"线路名称", "序号", "经度", "纬度"}
    if not rows or not need.issubset(rows[0].keys()):
        raise LayerError("CSV 点串缺少必需列：线路名称 / 序号 / 经度 / 纬度，请用「下载模板」生成")
    groups = {}
    for r in rows:
        try:
            seq = int(float(r["序号"]))
        except (ValueError, TypeError):
            raise LayerError("CSV 点串序号非法：%s" % r.get("序号"))
        groups.setdefault(r["线路名称"], []).append((seq, float(r["经度"]), float(r["纬度"])))
    return _as_lines([(k, [(a, b) for _, a, b in sorted(v)]) for k, v in groups.items()])


def load_layer(path):
    """返回 LineSet（list of dict(name, points)），source 标出实际几何来源。"""
    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED:
        raise LayerError("不支持的图层格式 %s；支持 %s" % (ext, " / ".join(SUPPORTED)))
    source = path
    if ext in (".kml", ".kmz"):
        lines = parse_kml(path)
    elif ext == ".mif":
        lines = parse_mif(path)
    elif ext == ".shp":
        lines = parse_shp(path)
    elif ext in (".geojson", ".json"):
        lines = parse_geojson(path)
    else:
        lines = parse_csv_points(path)
    return {"path": path, "source": source, "format": ext, "lines": lines,
            "line_count": len(lines), "vertex_count": sum(len(x["points"]) for x in lines)}
