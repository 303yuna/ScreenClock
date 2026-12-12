"""
ScreenClock 守护（独立程序，普通权限）

它只干一件事：发现时钟不在了，就用 shell 把它拉起来。

为什么单独做成一个 exe：时钟带 uiAccess 权限，而 uiAccess 进程之间
用 CreateProcess 互相启动会被系统拒绝（740），只有走 shell 才行。
守护保持普通权限，反而能正常拉起带权限的时钟。
"""

import os
import sys
import time

# 打包后同目录；开发模式下是本文件所在目录
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app_config import APP_DIR, log          # noqa: E402
import app_guard                             # noqa: E402


def main():
    log("===== 守护进程启动 pid=%d =====" % os.getpid())

    if app_guard.guard_running():
        log("已有守护在跑，本次退出")
        return

    if not app_guard.clock_alive():
        ok = app_guard.launch_clock()
        log("拉起时钟: 调用%s" % ("成功" if ok else "失败"))
        time.sleep(5)
        log("5 秒后时钟: %s" % ("在跑" if app_guard.clock_alive() else "没起来"))

    miss = 0
    while True:
        try:
            if not app_guard.clock_alive():
                miss += 1
                log("检测到时钟不在了（第 %d 次），重新拉起" % miss)
                app_guard.launch_clock()
                time.sleep(6)
        except Exception as e:
            log("守护循环异常: %r" % (e,))
        time.sleep(2)


if __name__ == "__main__":
    main()
