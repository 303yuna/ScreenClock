"""
ScreenClock 共享配置与路径
一个程序三种模式共用这一份：配置、日志、路径。
"""

import os
import sys
import json
import shutil
import datetime

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RUNTIME_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    RUNTIME_DIR = APP_DIR

# 装在 Program Files 里是没有写权限的，配置和日志得放用户目录
DATA_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "ScreenClock")
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except Exception:
    DATA_DIR = APP_DIR

CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
LOG_PATH = os.path.join(DATA_DIR, "clock.log")


def _migrate_old_config():
    """老版本把 config.json 放在安装目录，搬一份过来。"""
    if os.path.exists(CONFIG_PATH):
        return
    old = os.path.join(APP_DIR, "config.json")
    if os.path.isfile(old):
        try:
            shutil.copyfile(old, CONFIG_PATH)
        except Exception:
            pass

DEFAULT_CONFIG = {
    "language": "",               # "" = 跟随系统；zh / ja / en 手动指定
    "style": "panel",             # panel = 淡底板 / watermark = 纯文字（更像系统水印）
    "auto_contrast": True,        # 自动分辨背景明暗，浅底用深字、深底用白字
    "focus_mode": "auto",         # 对焦模式：auto 自动 / multi 多点 / center 中央重点 / spot 单点
    "position": "bottom-right",   # bottom-right / bottom-left / top-right / top-left / custom
    "custom_x": None,
    "custom_y": None,
    "margin_x": 26,
    "margin_y": 34,
    "opacity": 1.0,               # 整体不透明度 0.2 ~ 1.0
    "time_size": 32,              # 时间字号
    "date_size": 11,              # 日期字号
    "time_weight": "bold",        # 时间字重：thin/light/regular/medium/bold/black
    "date_weight": "regular",     # 日期字重：同上，对应鸿蒙字体的六档
    "show_seconds": True,
    "show_date": True,
    "hour12": False,
    "hidden": False,              # 暂时隐藏：进程还在、守护不拉起，只是不显示
    "bg": "#0E1116",              # 底板颜色
    "bg_alpha": 0,                # 底板透明度 0 ~ 255（0 = 完全透明）
    "fg": "#FFFFFF",              # 深色背景下的时间颜色
    "sub_fg": "#D2D8E2",          # 深色背景下的日期颜色
    "fg_light": "#171B22",        # 浅色背景下的时间颜色
    "sub_fg_light": "#474E5A",    # 浅色背景下的日期颜色
    "shadow_alpha": 105,          # 文字轮廓强度，底板越淡越靠它
    "outline_width": 0.9,         # 文字描边粗细（0 = 改用投影）
    "corner_radius": 16,
    "pad_x": 20,
    "pad_y": 12
}

WEEK_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def log(msg):
    try:
        # 超过 512KB 就换一份，免得长期运行把日志堆成几兆
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 512 * 1024:
            try:
                os.replace(LOG_PATH, LOG_PATH + ".old")
            except Exception:
                pass
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def load_config():
    _migrate_old_config()
    cfg = dict(DEFAULT_CONFIG)
    try:
        if os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                user = json.load(f)
            if isinstance(user, dict):
                for k, v in user.items():
                    if k in cfg:
                        cfg[k] = v
        else:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("配置读取失败，用默认值: %r" % (e,))
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        log("配置保存失败: %r" % (e,))
        return False
