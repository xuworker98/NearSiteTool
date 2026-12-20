"""坐标系转换：WGS84 / GCJ-02 / BD-09 两两互转，纯本地向量化，不调用在线 API。

BD-09 与其它坐标系之间一律经 GCJ-02 中转；境外坐标不偏移、只提醒。
"""
from __future__ import annotations

import numpy as np

A = 6378245.0
EE = 0.00669342162296594323
X_PI = 3.14159265358979323846 * 3000.0 / 180.0
SUPPORTED = ("WGS84", "GCJ-02", "BD-09")


def _out_of_china(lon, lat):
    return (lon < 72.004) | (lon > 137.8347) | (lat < 0.8293) | (lat > 55.8271)


def _transform_lat(x, y):
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * np.sqrt(np.abs(x))
    ret += (20.0 * np.sin(6.0 * x * np.pi) + 20.0 * np.sin(2.0 * x * np.pi)) * 2.0 / 3.0
    ret += (20.0 * np.sin(y * np.pi) + 40.0 * np.sin(y / 3.0 * np.pi)) * 2.0 / 3.0
    ret += (160.0 * np.sin(y / 12.0 * np.pi) + 320.0 * np.sin(y * np.pi / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x, y):
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * np.sqrt(np.abs(x))
    ret += (20.0 * np.sin(6.0 * x * np.pi) + 20.0 * np.sin(2.0 * x * np.pi)) * 2.0 / 3.0
    ret += (20.0 * np.sin(x * np.pi) + 40.0 * np.sin(x / 3.0 * np.pi)) * 2.0 / 3.0
    ret += (150.0 * np.sin(x / 12.0 * np.pi) + 300.0 * np.sin(x / 30.0 * np.pi)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(lon, lat):
    lon, lat = np.asarray(lon, dtype=np.float64), np.asarray(lat, dtype=np.float64)
    dlat, dlon = _transform_lat(lon - 105.0, lat - 35.0), _transform_lon(lon - 105.0, lat - 35.0)
    rad = np.deg2rad(lat)
    magic = 1.0 - EE * np.sin(rad) ** 2
    sqrtm = np.sqrt(magic)
    dlat = (dlat * 180.0) / ((A * (1.0 - EE)) / (magic * sqrtm) * np.pi)
    dlon = (dlon * 180.0) / (A / sqrtm * np.cos(rad) * np.pi)
    out_lon, out_lat = lon + dlon, lat + dlat
    oc = _out_of_china(lon, lat)
    return np.where(oc, lon, out_lon), np.where(oc, lat, out_lat), oc


def gcj02_to_wgs84(lon, lat):
    """迭代反解：一次迭代残差约 5e-6 度（≈0.5 m），逼近 1 米判据边界；
    3 次迭代后残差降到 1e-9 度以下（<0.1 mm）。"""
    lon, lat = np.asarray(lon, dtype=np.float64), np.asarray(lat, dtype=np.float64)
    oc = _out_of_china(lon, lat)
    w_lon, w_lat = lon.copy(), lat.copy()
    for _ in range(3):
        g_lon, g_lat, _ = wgs84_to_gcj02(w_lon, w_lat)
        w_lon = w_lon + (lon - g_lon)
        w_lat = w_lat + (lat - g_lat)
    return np.where(oc, lon, w_lon), np.where(oc, lat, w_lat), oc


def gcj02_to_bd09(lon, lat):
    lon, lat = np.asarray(lon, dtype=np.float64), np.asarray(lat, dtype=np.float64)
    z = np.sqrt(lon * lon + lat * lat) + 0.00002 * np.sin(lat * X_PI)
    th = np.arctan2(lat, lon) + 0.000003 * np.cos(lon * X_PI)
    return z * np.cos(th) + 0.0065, z * np.sin(th) + 0.006


def bd09_to_gcj02(lon, lat):
    lon, lat = np.asarray(lon, dtype=np.float64), np.asarray(lat, dtype=np.float64)
    x, y = lon - 0.0065, lat - 0.006
    z = np.sqrt(x * x + y * y) - 0.00002 * np.sin(y * X_PI)
    th = np.arctan2(y, x) - 0.000003 * np.cos(x * X_PI)
    return z * np.cos(th), z * np.sin(th)


def convert(lon, lat, src, dst):
    """返回 (新经度, 新纬度, 境外数量)。"""
    if src not in SUPPORTED or dst not in SUPPORTED:
        raise ValueError("unsupported CRS: %s -> %s" % (src, dst))
    lon, lat = np.asarray(lon, dtype=np.float64), np.asarray(lat, dtype=np.float64)
    oc = _out_of_china(lon, lat)
    if src == dst:
        return lon.copy(), lat.copy(), int(oc.sum())

    def to_gcj(l, a):
        if src == "WGS84":
            x, y, _ = wgs84_to_gcj02(l, a)
            return x, y
        if src == "BD-09":
            return bd09_to_gcj02(l, a)
        return l, a

    def from_gcj(l, a):
        if dst == "WGS84":
            x, y, _ = gcj02_to_wgs84(l, a)
            return x, y
        if dst == "BD-09":
            return gcj02_to_bd09(l, a)
        return l, a

    g_lon, g_lat = to_gcj(lon, lat)
    o_lon, o_lat = from_gcj(g_lon, g_lat)
    return np.where(oc, lon, o_lon), np.where(oc, lat, o_lat), int(oc.sum())
