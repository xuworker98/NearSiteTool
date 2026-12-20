"""论文零依赖最近邻内核：距离因子 M + 偏差框剪枝 + 分块向量化。

速算模式（默认）：全链路球面 R=6371000，与论文算法、V1.0 工具口径一致。
精算模式：剪枝仍用 M（阈值加安全余量），最终距离改 WGS84 椭球测地线，对齐 QGIS 测距。

复杂度：预处理 O(n log n) 一次；检索 O(m log n + 总候选数)；不做逐行 I/O。
"""
from __future__ import annotations

import math
import time

import numpy as np

from .ellipsoid import vincenty_distance_m, haversine_m

R = 6371000.0
SAFE_MARGIN = 1.005
TWO_PI = 2.0 * math.pi
MODES = ("nearest1", "range", "topn", "cosite")


class CancelledError(Exception):
    """用户点击取消后由工作线程在分块边界抛出。"""


def _precompute(lon, lat):
    phi = np.deg2rad(np.asarray(lat, dtype=np.float64))
    lam = np.deg2rad(np.asarray(lon, dtype=np.float64))
    return np.sin(phi), np.cos(phi), np.sin(lam), np.cos(lam), phi, lam


def sphere_distance_from_m(M):
    return R * np.arccos(np.clip(M, -1.0, 1.0))


class NeighborKernel:
    def __init__(self, lon_s, lat_s, chunk_size=20000):
        lon_s = np.asarray(lon_s, dtype=np.float64)
        lat_s = np.asarray(lat_s, dtype=np.float64)
        order = np.argsort(lat_s, kind="stable")
        self.lon_s = lon_s[order]
        self.lat_s = lat_s[order]
        self.orig_idx = order
        sp, cp, sl, cl, phi, lam = _precompute(self.lon_s, self.lat_s)
        self.sphi, self.cphi, self.slam, self.clam = sp, cp, sl, cl
        self.phi_sorted, self.lam_sorted = phi, lam
        self.chunk_size = int(chunk_size)
        self.n = len(self.lon_s)

    def _candidate_mask(self, i, a, b, sp_i, cp_i, sl_i, cl_i, phi_i, lam_i, r, precise):
        """偏差框 + 距离因子 M：本函数内不做任何超越函数逐对计算。"""
        q = slice(a, b)
        M = sp_i * self.sphi[q] + cp_i * self.cphi[q] * (sl_i * self.slam[q] + cl_i * self.clam[q])
        r_eff = r * SAFE_MARGIN if precise else r
        mask = M >= math.cos(r_eff / R)
        if not mask.any():
            return None, None
        # 经度带：|Δλ| ≤ arcsin(sin(r/R)/cos φ)，极区放宽全经度，跨 180° 取短弧
        denom = max(abs(math.cos(phi_i)), 1e-6)
        ratio = min(1.0, math.sin(r_eff / R) / denom)
        dlam_max = math.asin(ratio) if ratio < 1.0 else math.pi
        dl = np.abs(self.lam_sorted[q] - lam_i)
        dl = np.minimum(dl, TWO_PI - dl)
        mask &= dl <= dlam_max
        return M, mask

    def _search_chunk(self, lon_c, lat_c, p_offset, r, mode, n, precise, stats, progress, cancelled):
        sp, cp, sl, cl, phi, lam = _precompute(lon_c, lat_c)
        lo = np.searchsorted(self.phi_sorted, phi - r / R, side="left")
        hi = np.searchsorted(self.phi_sorted, phi + r / R, side="right")
        out_p, out_q, out_M = [], [], []
        for i in range(len(lon_c)):
            a, b = int(lo[i]), int(hi[i])
            if a >= b:
                continue
            M, mask = self._candidate_mask(i, a, b, sp[i], cp[i], sl[i], cl[i], phi[i], lam[i], r, precise)
            if M is None:
                continue
            idx = np.flatnonzero(mask)
            stats["candidates"] += int(idx.size)
            if idx.size == 0:
                continue
            qlocal = a + idx
            Mv = M[idx]
            if mode in ("nearest1", "topn") and idx.size > max(n, 1) * 4:
                pick = np.argpartition(Mv, -max(n, 1) * 4)[-max(n, 1) * 4:]
                qlocal, Mv = qlocal[pick], Mv[pick]
            out_p.append(np.full(qlocal.size, p_offset + i, dtype=np.int64))
            out_q.append(qlocal)
            out_M.append(Mv)
            if progress and i % 2000 == 0:
                progress(p_offset + i)
            if cancelled and cancelled():
                raise CancelledError()
        if not out_p:
            return np.array([], dtype=np.int64), np.array([], dtype=np.int64), np.array([], dtype=np.float64)
        return np.concatenate(out_p), np.concatenate(out_q), np.concatenate(out_M)

    def _resolve(self, p_idx, q_idx, M, mode, n, r, precise, lon_p, lat_p, stats):
        """按模式挑最终结果，并给出最终距离（速算球面 / 精算椭球）。"""
        if p_idx.size == 0:
            return p_idx, q_idx, np.array([], dtype=np.float64)
        # M 只用于剪枝与排序；最终输出距离用数值更稳定的 Haversine，
        # 避免 arccos(M) 在小角度时的舍入放大，与朴素基线完全同口径。
        d = haversine_m(lon_p[p_idx], lat_p[p_idx], self.lon_s[q_idx], self.lat_s[q_idx])
        if precise:
            dv, n_fb = vincenty_distance_m(
                lon_p[p_idx], lat_p[p_idx], self.lon_s[q_idx], self.lat_s[q_idx]
            )
            stats["fallback"] += n_fb
            d = dv
        order = np.lexsort((q_idx, d, p_idx))
        p_idx, q_idx, d = p_idx[order], q_idx[order], d[order]
        if mode in ("range", "cosite"):
            keep = d <= r
            p_idx, q_idx, d = p_idx[keep], q_idx[keep], d[keep]
        else:
            k = 1 if mode == "nearest1" else max(1, n)
            _, first = np.unique(p_idx, return_index=True)
            ends = np.r_[first[1:], p_idx.size]
            keep = np.concatenate([np.arange(first[j], min(ends[j], first[j] + k)) for j in range(first.size)])
            p_idx, q_idx, d = p_idx[keep], q_idx[keep], d[keep]
        return p_idx, q_idx, d

    def query(self, lon_p, lat_p, radius_m=20000.0, mode="nearest1", n=1, precise=False,
              progress=None, cancelled=None):
        """仅返回 radius_m 范围内结果；范围外站点没有匹配项。"""
        if mode not in MODES:
            raise ValueError("mode must be one of %s" % (MODES,))
        lon_p = np.asarray(lon_p, dtype=np.float64)
        lat_p = np.asarray(lat_p, dtype=np.float64)
        t0 = time.perf_counter()
        stats = {"candidates": 0, "fallback": 0, "expand": 0, "seconds": 0.0,
                 "mode": mode, "precise": precise, "radius": float(radius_m)}
        r = float(radius_m)
        total = len(lon_p)
        def run(subset_idx):
            lp, la = lon_p[subset_idx], lat_p[subset_idx]
            P, Q, D = [], [], []
            for s in range(0, len(lp), self.chunk_size):
                e = min(s + self.chunk_size, len(lp))
                p, q, M = self._search_chunk(lp[s:e], la[s:e], s, r, mode, n, precise,
                                             stats, progress, cancelled)
                if p.size:
                    p = subset_idx[p]
                    pi, qi, di = self._resolve(p, q, M, mode, n, r, precise, lon_p, lat_p, stats)
                    P.append(pi); Q.append(qi); D.append(di)
                if progress:
                    progress(min(s + e, total))
            if not P:
                return np.array([], dtype=np.int64), np.array([], dtype=np.int64), np.array([], dtype=np.float64)
            return np.concatenate(P), np.concatenate(Q), np.concatenate(D)

        idx0 = np.arange(total, dtype=np.int64)
        p, q, d = run(idx0)
        order = np.lexsort((d, p))
        p, q, d = p[order], q[order], d[order]
        stats["seconds"] = time.perf_counter() - t0
        stats["rows"] = int(p.size)
        return p, q, d, stats

    def original_index(self, q_idx):
        return self.orig_idx[q_idx]
