"""站轨距几何：点到折线的最短距离（垂足投影），含抽稀/插值预处理。

关键约束：不能只找最近顶点，必须对最近顶点前后线段做投影，否则弯曲处系统性高估距离。
"""
from __future__ import annotations

import math

import numpy as np

from .ellipsoid import vincenty_distance_m

R = 6371000.0


def local_xy(lon, lat, lon0, lat0):
    """以 (lon0, lat0) 为原点的局部等距圆柱投影，返回米制 (x, y)。"""
    return (np.deg2rad(np.asarray(lon) - lon0) * R * math.cos(math.radians(lat0)),
            np.deg2rad(np.asarray(lat) - lat0) * R)


def xy_to_lonlat(x, y, lon0, lat0):
    return (np.asarray(x) / (R * math.cos(math.radians(lat0))) * 180.0 / math.pi + lon0,
            np.asarray(y) / R * 180.0 / math.pi + lat0)


def thin_polyline(pts, tol_m):
    """Douglas-Peucker 抽稀：删除近似直线段上的冗余点。"""
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) <= 2 or tol_m <= 0:
        return pts
    a, b = pts[0], pts[-1]
    d = b - a
    denom = float(d @ d)
    if denom == 0:
        t = np.zeros(len(pts))
    else:
        t = ((pts - a) @ d) / denom
    proj = a + np.outer(t, d)
    dist = np.sqrt(((pts - proj) ** 2).sum(axis=1))
    i = int(np.argmax(dist))
    if dist[i] <= tol_m:
        return np.vstack([a, b])
    return np.vstack([thin_polyline(pts[:i + 1], tol_m)[:-1], thin_polyline(pts[i:], tol_m)])


def densify_polyline(pts, spacing_m):
    """给过稀折线补点，防止漏掉中间最近路段。"""
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) < 2 or spacing_m <= 0:
        return pts
    out = [pts[0]]
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        L = float(np.linalg.norm(b - a))
        n = int(L // spacing_m)
        for j in range(1, n + 1):
            out.append(a + (b - a) * (j * spacing_m / L))
        out.append(b)
    return np.asarray(out, dtype=np.float64)


class RailEngine:
    def __init__(self, lines, thin_m=50.0, dense_m=200.0, k_nearest=8, max_dist_m=20000.0):
        """lines: list of dict(name, points=[(lon,lat), ...])"""
        self.lines = []
        vx, vy, vlon, vlat, vline, vmile = [], [], [], [], [], []
        self.origin_lon = float(lines[0]["points"][0][0])
        self.origin_lat = float(lines[0]["points"][0][1])
        for li, line in enumerate(lines):
            raw = np.asarray(line["points"], dtype=np.float64)
            # 第九轮量纲修复：thin_m/dense_m 是米，DP 与插值必须在局部米制 xy 上做，
            # 绝不能直接跑经纬度（度）——否则 50 米容差被当成 50 度，整条线被压成两点。
            x_raw, y_raw = local_xy(raw[:, 0], raw[:, 1], self.origin_lon, self.origin_lat)
            thin = thin_polyline(np.column_stack((x_raw, y_raw)), thin_m)
            pts = densify_polyline(thin, dense_m)
            x, y = pts[:, 0], pts[:, 1]
            lon, lat = xy_to_lonlat(x, y, self.origin_lon, self.origin_lat)
            seg = np.sqrt(np.diff(x) ** 2 + np.diff(y) ** 2)
            mile = np.r_[0.0, np.cumsum(seg)]
            self.lines.append({"name": line.get("name", "线路%d" % (li + 1)),
                               "lon": lon, "lat": lat, "x": x, "y": y, "mile": mile})
            vx.append(x); vy.append(y); vlon.append(lon); vlat.append(lat)
            vline.append(np.full(len(x), li, dtype=np.int64)); vmile.append(mile)
        if not vx:
            raise ValueError("线图层为空：未解析到任何折线顶点")
        self.x = np.concatenate(vx); self.y = np.concatenate(vy)
        self.lon = np.concatenate(vlon); self.lat = np.concatenate(vlat)
        self.line_idx = np.concatenate(vline); self.mile = np.concatenate(vmile)
        self.vstart = np.r_[0, np.cumsum([len(v) for v in vx])]
        self.phi_sorted = np.deg2rad(self.lat)
        order = np.argsort(self.phi_sorted, kind="stable")
        self.order = order
        self.phi_s = self.phi_sorted[order]
        self.k = int(k_nearest)
        self.max_dist = float(max_dist_m)
        self.thin_m, self.dense_m = thin_m, dense_m

    @property
    def vertex_count(self):
        return len(self.x)

    def _project_segment(self, px, py, li, j):
        """点到第 li 条线第 j 段的最短距离与垂足。"""
        L = self.lines[li]
        ax, ay, bx, by = L["x"][j], L["y"][j], L["x"][j + 1], L["y"][j + 1]
        dx, dy = bx - ax, by - ay
        den = dx * dx + dy * dy
        t = 0.0 if den == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
        qx, qy = ax + t * dx, ay + t * dy
        return math.hypot(px - qx, py - qy), qx, qy, L["mile"][j] + t * math.sqrt(den), j

    def _preselect(self, lons, lats):
        """第七轮：进入几何循环之前做 O(N) 向量化矩形粗筛，范围外站点不参加运算。

        轴对齐包围盒比真实缓冲区略宽，故循环内仍保留 d <= max_dist 精滤；
        SAFE_MARGIN 兼容精算椭球与球面剪枝口径差。
        """
        deg = 180.0 / math.pi
        band_lat = self.max_dist / R * 1.005 * deg
        lat_ref = min(abs(float(self.lat.min())), abs(float(self.lat.max())))
        band_lon = band_lat / max(0.2, math.cos(math.radians(lat_ref)))
        mask = ((lons >= float(self.lon.min()) - band_lon) &
                (lons <= float(self.lon.max()) + band_lon) &
                (lats >= float(self.lat.min()) - band_lat) &
                (lats <= float(self.lat.max()) + band_lat))
        return np.nonzero(mask)[0]

    def query(self, names, lons, lats, precise=False, interval=(50.0, 500.0), progress=None,
              cancelled=None, return_index=False):
        """返回列字典（return_index=True 时附加入选站点原始下标 sel_idx）。"""
        names = list(names)
        lons, lats = np.asarray(lons, dtype=np.float64), np.asarray(lats, dtype=np.float64)
        out = {c: [] for c in ("站点名称", "站轨距(米)", "最近轨道点经度", "最近轨道点纬度",
                               "所属线路", "区间判定")}
        sel_idx = []
        band = self.max_dist / R
        site_idx = self._preselect(lons, lats)
        for i in site_idx:
            phi = math.radians(lats[i])
            lo = np.searchsorted(self.phi_s, phi - band, side="left")
            hi = np.searchsorted(self.phi_s, phi + band, side="right")
            cand = self.order[lo:hi]
            if cand.size == 0:
                continue
            gx, gy = local_xy(lons[i], lats[i], self.origin_lon, self.origin_lat)
            dl = np.hypot(self.x[cand] - gx, self.y[cand] - gy)
            near = cand[np.argsort(dl)[:self.k]]
            best = None
            for v in near:
                li = int(self.line_idx[v])
                start = int(self.vstart[li])
                j0 = int(v) - start
                L = self.lines[li]
                for j in range(max(0, j0 - 2), min(len(L["x"]) - 1, j0 + 2)):
                    r = self._project_segment(gx, gy, li, j)
                    if best is None or r[0] < best[0]:
                        best = (r[0], r[1], r[2], r[3], li, j)
            if best is None:
                continue
            d, qx, qy, mile, li, j = best
            qlon, qlat = xy_to_lonlat(qx, qy, self.origin_lon, self.origin_lat)
            if precise:
                dv, _ = vincenty_distance_m(lons[i], lats[i], float(qlon), float(qlat))
                d = float(dv)
            if d > self.max_dist:
                continue
            tag = "过近" if d < interval[0] else ("过远" if d > interval[1] else "正常")
            # 内部 mile（垂足处累计线路里程）仍由 _project_segment 返回，不改函数签名与循环解包；
            # 按用户决定不再输出到结果表，避免牵动已验收的几何内核。
            out["站点名称"].append(names[i])
            out["站轨距(米)"].append(round(d, 2))
            out["最近轨道点经度"].append(round(float(qlon), 7))
            out["最近轨道点纬度"].append(round(float(qlat), 7))
            out["所属线路"].append(self.lines[li]["name"])
            out["区间判定"].append(tag)
            sel_idx.append(int(i))
            if progress and i % 1000 == 0:
                progress(i)
            if cancelled and cancelled():
                from .kernel import CancelledError
                raise CancelledError()
        return (out, sel_idx) if return_index else out
