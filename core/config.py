"""基本设置持久化：用户目录 JSON，不含任何运营商映射与业务口径。

界面只暴露 13 项「看得懂、必须用户选」的设置；其余算法内部参数在此固化为实测最优值，
不再出现在基本设置页（论文做法对应速算，精算/站轨距/坐标转换均无需用户填参数）。
"""
from __future__ import annotations

import json
import os

DEFAULTS = {
    # 界面可见：1. 文件与输出
    "default_dir": "",
    "default_filename": "{tab}_计算结果_{date}",
    "default_format": "xlsx",
    "gen_log": True,
    # 界面可见：2. 计算口径
    "default_mode": "速算",
    "default_search_mode": "匹配最小站距",
    "default_limit": 20000,
    # 站轨距页「最近距离上限(米)」独立默认：线路两侧 1 km 缓冲内的站点才参与计算。
    # 与邻站页 default_limit(20 km) 分属两条口径，互不牵连；第十三轮起进入基本设置可见项。
    "rail_limit": 1000,
    "dedup": True,
    "exclude_self": True,
    # 界面可见：3. 界面与启动
    "font_px": 13,
    "default_tab": "批量邻站计算",
    "show_result_dialog": True,
    # 以下为固化的最优算法参数，不显示在基本设置
    "chunk_size": 20000,
    "workers": 1,
    "grid_bucket": False,
    "thin_m": 0.0,          # 第九轮：关闭 Douglas-Peucker 抽稀（50m 容差实测引入最大 41m 误差与假结果）
    "dense_m": 200.0,
    "k_nearest": 8,
    "great_circle_check": False,
    "desktop_root": "",
    "hygiene_all": True,
    "scrollbar_px": 8,
    "interval_near": 50.0,
    "interval_far": 500.0,
    "precise_mode": False,
}

CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".nearsitetool_v2", "settings.json")

# 仅这 13 项是用户可在「基本设置」里改的；其余为固化的算法参数，不落盘、不被旧配置锁死。
VISIBLE_KEYS = frozenset((
    "default_dir", "default_filename", "default_format", "gen_log",
    "default_mode", "default_search_mode", "default_limit", "rail_limit",
    "dedup", "exclude_self", "font_px", "default_tab", "show_result_dialog",
))


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return cfg
    # 第九轮：旧 settings.json 里若存有固化参数（如 thin_m=50），不得覆盖新版 DEFAULTS，
    # 否则算法升级被陈旧配置锁死，用户永远用不上修正后的口径。
    cfg.update({k: v for k, v in saved.items() if k in VISIBLE_KEYS})
    return cfg


def save(cfg):
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in cfg.items() if k in VISIBLE_KEYS}, f,
                  ensure_ascii=False, indent=2)
    return CONFIG_PATH
