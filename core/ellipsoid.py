"""WGS84 椭球测地线距离（Vincenty 反算，向量化）。

用途：精算模式的最终距离口径，对齐 QGIS「EPSG:4326 + Ellipsoid=WGS84」测距。
只作用于入选结果，不参与候选剪枝，因此额外耗时可忽略。
"""
from __future__ import annotations

import numpy as np

A = 6378137.0
F = 1.0 / 298.257223563
B = A * (1.0 - F)
R_SPHERE = 6371000.0
MAX_ITER = 200
TOL = 1e-12


def haversine_m(lon1, lat1, lon2, lat2):
    """球面距离，作为 Vincenty 不收敛时的兜底。"""
    p1, p2 = np.deg2rad(lat1), np.deg2rad(lat2)
    dp = p2 - p1
    dl = np.deg2rad(lon2) - np.deg2rad(lon1)
    h = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2.0 * R_SPHERE * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def vincenty_distance_m(lon1, lat1, lon2, lat2):
    """WGS84 椭球测地线距离（米）。支持标量或等长 numpy 数组。

    返回 (距离数组, 不收敛数量)。不收敛点回退球面距离并计数，绝不静默吞掉。
    """
    lon1, lat1, lon2, lat2 = (np.asarray(v, dtype=np.float64) for v in (lon1, lat1, lon2, lat2))
    scalar_input = all(v.ndim == 0 for v in (lon1, lat1, lon2, lat2))
    shape = np.broadcast_shapes(lon1.shape, lat1.shape, lon2.shape, lat2.shape)
    lon1, lat1, lon2, lat2 = (np.broadcast_to(v, shape).ravel().copy() for v in (lon1, lat1, lon2, lat2))
    shape = (lon1.size,)

    p1, p2 = np.deg2rad(lat1), np.deg2rad(lat2)
    u1, u2 = np.arctan((1.0 - F) * np.tan(p1)), np.arctan((1.0 - F) * np.tan(p2))
    su1, cu1 = np.sin(u1), np.cos(u1)
    su2, cu2 = np.sin(u2), np.cos(u2)
    L = np.deg2rad(lon2 - lon1)
    lam = L.copy()
    done = np.zeros(shape, dtype=bool)
    sigma = np.zeros(shape, dtype=np.float64)
    sinsigma = np.zeros(shape, dtype=np.float64)
    cossigma = np.zeros(shape, dtype=np.float64)
    cos2alpha = np.ones(shape, dtype=np.float64)
    cos2sigmam = np.zeros(shape, dtype=np.float64)

    for _ in range(MAX_ITER):
        active = ~done
        if not active.any():
            break
        sl, cl = np.sin(lam[active]), np.cos(lam[active])
        ss = np.sqrt((cu2[active] * sl) ** 2 + (cu1[active] * su2[active] - su1[active] * cu2[active] * cl) ** 2)
        cs = su1[active] * su2[active] + cu1[active] * cu2[active] * cl
        sg = np.arctan2(ss, cs)
        sa = cu1[active] * cu2[active] * sl / np.where(ss == 0, 1.0, ss)
        c2a = 1.0 - sa ** 2
        c2sm = np.where(c2a != 0, cs - 2.0 * su1[active] * su2[active] / np.where(c2a == 0, 1.0, c2a), 0.0)
        C = F / 16.0 * c2a * (4.0 + F * (4.0 - 3.0 * c2a))
        lam_new = L[active] + (1.0 - C) * F * sa * (sg + C * ss * (c2sm + C * cs * (-1.0 + 2.0 * c2sm ** 2)))
        converged = np.abs(lam_new - lam[active]) < TOL
        idx = np.flatnonzero(active)
        sigma.flat[idx] = sg
        sinsigma.flat[idx] = ss
        cossigma.flat[idx] = cs
        cos2alpha.flat[idx] = c2a
        cos2sigmam.flat[idx] = c2sm
        lam.flat[idx] = lam_new
        done.flat[idx[converged]] = True

    # 收敛后用最终 lambda 重算一次球面量，消除末次迭代的 1e-6 m 级残差
    sl, cl = np.sin(lam), np.cos(lam)
    sinsigma = np.sqrt((cu2 * sl) ** 2 + (cu1 * su2 - su1 * cu2 * cl) ** 2)
    cossigma = su1 * su2 + cu1 * cu2 * cl
    sigma = np.arctan2(sinsigma, cossigma)
    sinalpha = cu1 * cu2 * sl / np.where(sinsigma == 0, 1.0, sinsigma)
    cos2alpha = 1.0 - sinalpha ** 2
    cos2sigmam = np.where(cos2alpha != 0,
                          cossigma - 2.0 * su1 * su2 / np.where(cos2alpha == 0, 1.0, cos2alpha), 0.0)

    u2v = cos2alpha * (A ** 2 - B ** 2) / (B ** 2)
    AA = 1.0 + u2v / 16384.0 * (4096.0 + u2v * (-768.0 + u2v * (320.0 - 175.0 * u2v)))
    BB = u2v / 1024.0 * (256.0 + u2v * (-128.0 + u2v * (74.0 - 47.0 * u2v)))
    ds = BB * sinsigma * (
        cos2sigmam + BB / 4.0 * (
            cossigma * (-1.0 + 2.0 * cos2sigmam ** 2)
            - BB / 6.0 * cos2sigmam * (-3.0 + 4.0 * sinsigma ** 2) * (-3.0 + 4.0 * cos2sigmam ** 2)
        )
    )
    dist = B * AA * (sigma - ds)
    fallback = ~done | ~np.isfinite(dist) | (dist < 0)
    n_fallback = int(fallback.sum())
    if n_fallback:
        dist[fallback] = haversine_m(lon1[fallback], lat1[fallback], lon2[fallback], lat2[fallback])
    return (float(dist[0]) if scalar_input else dist), n_fallback
