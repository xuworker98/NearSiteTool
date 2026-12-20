"""core 层端到端冒烟：不依赖 PySide6，可直接 `python tests/smoke_core.py` 运行。

覆盖：模板生成 → 读入与自动映射 → 数据体检 → 内核计算 → 写出 → 运行日志，
以及坐标转换、图层解析、站轨距几何。
"""
from __future__ import annotations

import csv
import os
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

from core import io_reader, io_writer, templates, hygiene, coord, layers
from core.geometry import RailEngine, thin_polyline, densify_polyline
from core.kernel import NeighborKernel

OK = []


def check(name, cond, detail=""):
    assert cond, "%s FAILED %s" % (name, detail)
    OK.append(name)
    print("[PASS] %s %s" % (name, detail))


def main():
    base = tempfile.mkdtemp(prefix="nearsite_smoke_")
    print("临时目录：", base)

    # 1 模板下载（含不覆盖）
    p = templates.download_template("站点清单", base)
    p2 = templates.download_template("站点清单", base)
    check("模板生成+不覆盖", os.path.exists(p) and p != p2, os.path.basename(p))
    csvp = templates.download_template("图层点串", base)
    check("CSV 点串模板", os.path.exists(csvp))

    # 2 读入与自动映射
    t = io_reader.read_table(p, "输入站址")
    m = io_reader.auto_map(t["header"])
    check("自动映射", m["complete"] and m["letters"] == {"name": "A", "lon": "B", "lat": "C"}, str(m["letters"]))
    n, lo, la, ex_h, ex_r = io_reader.extract_columns(t, m["map"])
    check("扩展列", ex_h == ["其他1", "其他2"])

    # 3 数据体检：度分秒自动转换、全角清洗
    nm2, lo2, la2, keep, rep = hygiene.clean_records(
        ["A点", "B点", "坏行"], ["108°22'12.00\"E", "108.37041", "abc"],
        ["22°52'38.00\"N", "22.87723", "??"])
    check("度分秒自动转换", len(nm2) == 2 and rep.fixed["dms"] == 1, rep.summary())
    check("坏行跳过", len(rep.skipped) == 1, str(rep.skipped))

    # 4 内核：速算/精算双模式
    rng = np.random.default_rng(42)
    slo, sla = 108 + rng.random(300) * 0.4, 22.6 + rng.random(300) * 0.4
    plo, pla = 108 + rng.random(50) * 0.4, 22.6 + rng.random(50) * 0.4
    k = NeighborKernel(slo, sla, chunk_size=100)
    a, b, d, st = k.query(plo, pla, 100000, "nearest1", precise=False)
    e, f, g, st2 = k.query(plo, pla, 100000, "nearest1", precise=True)
    check("速算最近站", len(a) == 50, "rows=%d t=%.3fs" % (len(a), st["seconds"]))
    check("精算最近站", len(e) == 50, "rows=%d t=%.3fs" % (len(e), st2["seconds"]))
    check("两模式结果非空", np.isfinite(d).all() and np.isfinite(g).all())

    # 5 写出：xlsx + CSV + 运行日志 8 行
    now = datetime.now()
    lines = io_writer.make_log_lines("NearSiteTool", "批量邻站计算", now, now + timedelta(seconds=1),
                                     "输入 50 行", rep.summary(), "输出 50 行", base, "成功，无报错")
    check("日志 8 行", len(lines) == 8 and lines[-1].startswith("8  结论"))
    cols = list(io_writer.RESULT_HEADER) + ex_h
    rows = [["P%d" % i, round(float(d[i]), 2), "S", 108.3, 22.8, "x", "y"] for i in range(50)]
    files = io_writer.write_result(base, "冒烟结果", cols, rows, "both", lines)
    check("双格式输出", len(files) >= 3 and any(f.endswith(".xlsx") for f in files)
          and any(f.endswith(".csv") for f in files), str([os.path.basename(f) for f in files]))
    log_csv = [f for f in files if "运行日志" in f]
    with open(log_csv[0], "r", encoding="utf-8-sig") as fh:
        body = [r[0] for r in list(csv.reader(fh))[1:] if r]
    check("日志落盘 8 行", len(body) == 8)

    # 6 坐标转换往返
    x, y, oc = coord.convert(np.array([108.37041]), np.array([22.87723]), "WGS84", "GCJ-02")
    x2, y2, _ = coord.convert(x, y, "GCJ-02", "WGS84")
    check("坐标往返", abs(x2[0] - 108.37041) < 1e-7 and abs(y2[0] - 22.87723) < 1e-7)

    # 7 图层解析 + 站轨距几何
    ls = layers.load_layer(csvp)
    check("图层解析", ls["line_count"] == 1 and ls["vertex_count"] == 3, str(ls["line_count"]))
    eng = RailEngine(ls["lines"], thin_m=50, dense_m=200, k_nearest=8, max_dist_m=20000)
    out = eng.query(["测试站"], np.array([108.37000]), np.array([22.87700]))
    check("站轨距计算", len(out["站点名称"]) == 1 and out["站轨距(米)"][0] >= 0,
          "d=%.2f m" % out["站轨距(米)"][0])
    pts = np.array([[108.36, 22.87], [108.37, 22.87], [108.38, 22.87]], dtype=float)
    check("抽稀/插值", len(thin_polyline(pts, 1e-6)) <= 3 and len(densify_polyline(pts, 50)) >= 3)

    print("\n合计 %d 项通过；临时产物保留于 %s（未清理、未删除任何既有文件）" % (len(OK), base))
    return 0


if __name__ == "__main__":
    sys.exit(main())
