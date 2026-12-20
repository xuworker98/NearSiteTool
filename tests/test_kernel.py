"""内核自测：仅依赖 numpy + 标准库，可直接 `python tests/test_kernel.py` 运行。

真值一律来自独立实现的朴素基线，绝不用中间产物当真值。
"""
from __future__ import annotations

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.ellipsoid import vincenty_distance_m
from core.kernel import NeighborKernel, CancelledError

R = 6371000.0


def brute_haversine(lon1, lat1, lon2, lat2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(min(1.0, max(0.0, h))))


def scalar_vincenty(lon1, lat1, lon2, lat2):
    """独立标量实现，用于验证向量化 Vincenty。"""
    a, f = 6378137.0, 1 / 298.257223563
    b = a * (1 - f)
    u1, u2 = math.atan((1 - f) * math.tan(math.radians(lat1))), math.atan((1 - f) * math.tan(math.radians(lat2)))
    su1, cu1, su2, cu2 = math.sin(u1), math.cos(u1), math.sin(u2), math.cos(u2)
    L, lam = math.radians(lon2 - lon1), math.radians(lon2 - lon1)
    for _ in range(200):
        sl, cl = math.sin(lam), math.cos(lam)
        ss = math.sqrt((cu2 * sl) ** 2 + (cu1 * su2 - su1 * cu2 * cl) ** 2)
        cs = su1 * su2 + cu1 * cu2 * cl
        sg = math.atan2(ss, cs)
        sa = cu1 * cu2 * sl / ss if ss else 0.0
        c2a = 1 - sa ** 2
        c2sm = cs - 2 * su1 * su2 / c2a if c2a else 0.0
        C = f / 16 * c2a * (4 + f * (4 - 3 * c2a))
        new = L + (1 - C) * f * sa * (sg + C * ss * (c2sm + C * cs * (-1 + 2 * c2sm ** 2)))
        if abs(new - lam) < 1e-12:
            lam = new
            break
        lam = new
    ss = math.sqrt((cu2 * math.sin(lam)) ** 2 + (cu1 * su2 - su1 * cu2 * math.cos(lam)) ** 2)
    cs = su1 * su2 + cu1 * cu2 * math.cos(lam)
    sg = math.atan2(ss, cs)
    sa = cu1 * cu2 * math.sin(lam) / ss if ss else 0.0
    c2a = 1 - sa ** 2
    c2sm = cs - 2 * su1 * su2 / c2a if c2a else 0.0
    u2v = c2a * (a ** 2 - b ** 2) / b ** 2
    A = 1 + u2v / 16384 * (4096 + u2v * (-768 + u2v * (320 - 175 * u2v)))
    B = u2v / 1024 * (256 + u2v * (-128 + u2v * (74 - 47 * u2v)))
    ds = B * ss * (c2sm + B / 4 * (cs * (-1 + 2 * c2sm ** 2) - B / 6 * c2sm * (-3 + 4 * ss ** 2) * (-3 + 4 * c2sm ** 2)))
    return b * A * (sg - ds)


class TestEllipsoid(unittest.TestCase):
    def test_matches_scalar_implementation(self):
        rng = np.random.default_rng(20261216)
        lo1 = 105 + rng.random(200) * 8
        la1 = 20 + rng.random(200) * 8
        lo2, la2 = lo1 + rng.uniform(-0.3, 0.3, 200), la1 + rng.uniform(-0.3, 0.3, 200)
        got, n_fb = vincenty_distance_m(lo1, la1, lo2, la2)
        self.assertEqual(n_fb, 0)
        for i in range(200):
            self.assertAlmostEqual(got[i], scalar_vincenty(lo1[i], la1[i], lo2[i], la2[i]), delta=1e-6)

    def test_zero_and_fallback_count(self):
        d, n = vincenty_distance_m(108.3, 22.8, 108.3, 22.8)
        self.assertAlmostEqual(float(d), 0.0, delta=1e-6)
        self.assertEqual(n, 0)


class TestFastMode(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(7)
        self.lon_s = 108.0 + rng.random(400) * 0.6
        self.lat_s = 22.5 + rng.random(400) * 0.6
        self.lon_p = 108.0 + rng.random(120) * 0.6
        self.lat_p = 22.5 + rng.random(120) * 0.6

    def brute_nearest(self):
        out = []
        for i in range(len(self.lon_p)):
            ds = [brute_haversine(self.lon_p[i], self.lat_p[i], self.lon_s[j], self.lat_s[j])
                  for j in range(len(self.lon_s))]
            j = int(np.argmin(ds))
            out.append((j, ds[j]))
        return out

    def test_nearest_matches_bruteforce(self):
        k = NeighborKernel(self.lon_s, self.lat_s, chunk_size=50)
        p, q, d, st = k.query(self.lon_p, self.lat_p, radius_m=100000, mode="nearest1", precise=False)
        truth = self.brute_nearest()
        self.assertEqual(len(p), len(self.lon_p))
        got = {int(pi): (int(k.original_index(qi)), float(di)) for pi, qi, di in zip(p, q, d)}
        for i, (j, dd) in enumerate(truth):
            self.assertIn(i, got)
            self.assertEqual(got[i][0], j)
            self.assertAlmostEqual(got[i][1], dd, delta=1e-6)

    def test_range_and_topn(self):
        k = NeighborKernel(self.lon_s, self.lat_s, chunk_size=50)
        p, q, d, st = k.query(self.lon_p[:10], self.lat_p[:10], radius_m=20000, mode="range")
        self.assertTrue((d <= 20000).all())
        self.assertTrue((np.diff(p) >= 0).all())
        p2, q2, d2, _ = k.query(self.lon_p[:10], self.lat_p[:10], radius_m=100000, mode="topn", n=3)
        counts = np.unique(p2, return_counts=True)[1]
        self.assertTrue((counts <= 3).all())

    def test_nearest_radius_is_a_hard_limit(self):
        k = NeighborKernel([108.5], [22.0])
        p, q, d, stats = k.query([108.0], [22.0], radius_m=20000, mode="nearest1")
        self.assertEqual(len(p), 0)
        self.assertEqual(len(q), 0)
        self.assertEqual(len(d), 0)
        self.assertEqual(stats["expand"], 0)
        self.assertEqual(stats["radius"], 20000.0)

    def test_cancel_and_progress(self):
        k = NeighborKernel(self.lon_s, self.lat_s, chunk_size=30)
        self.assertRaises(CancelledError, k.query, self.lon_p, self.lat_p, 20000, "nearest1", 1, False,
                          None, lambda: True)
        seen = []
        k.query(self.lon_p, self.lat_p, 20000, "nearest1", 1, False, seen.append)
        self.assertGreater(len(seen), 0)


class TestPrecisionGap(unittest.TestCase):
    """速算与精算的理论偏差量级：给用户数字提供可复现实测佐证。"""

    def test_one_kilometre_north_south_and_east_west(self):
        lat0, lon0 = 23.0, 108.0
        # 用椭球 1 km 反推经纬度增量，分别构造南北向与东西向站对
        d_north = 1000.0 / 110700.0  # 子午向约 0.009033 度 ≈ 1 km
        d_east = 1000.0 / (111320.0 * math.cos(math.radians(lat0)))  # 卯酉向约 0.009765 度 ≈ 1 km
        cases = [("南北", lon0, lat0, lon0, lat0 + d_north),
                 ("东西", lon0, lat0, lon0 + d_east, lat0)]
        for name, a, b, c, d in cases:
            ell, _ = vincenty_distance_m(a, b, c, d)
            sph = brute_haversine(a, b, c, d)
            gap = abs(float(sph - ell))
            self.assertLess(gap, 6.0, "%s 向 1 km 偏差应在米级而非更大" % name)
            print("[实测] %s向 1 km：速算 %.3f m，精算 %.3f m，偏差 %.3f m" %
                  (name, sph, float(ell), gap))


if __name__ == "__main__":
    unittest.main(verbosity=2)
