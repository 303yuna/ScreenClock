"""
ScreenClock 时钟本体（带 UIAccess）
双击就是时钟；带参数时切换成设置/停止/卸载。

  ScreenClock.exe              时钟
  ScreenClock.exe --settings   设置面板
  ScreenClock.exe --stop       停掉
  ScreenClock.exe --uninstall  卸载

注意：守护不在这里。这个 exe 带 uiAccess，只能用 shell 方式启动，
进程之间互相 CreateProcess 会被系统拒绝，所以守护单独做成 ScreenClockGuard.exe。
"""

import sys

# 让打包工具能看见这些模块（运行时按需加载，这里只是依赖声明）
if False:  # pragma: no cover
    import app_clock
    import app_settings
    import app_guard
    import app_uninstall


def main():
    args = sys.argv[1:]

    if "--settings" in args:
        # 先保证时钟在跑，否则面板调了半天屏幕上没东西变
        try:
            from app_guard import ensure_clock
            ensure_clock()
        except Exception:
            pass
        from app_settings import run
    elif "--stop" in args:
        from app_uninstall import stop_all as run
    elif "--uninstall" in args:
        from app_uninstall import run
    else:
        # 无参数和 --clock 都当时钟
        from app_clock import run

    run()


if __name__ == "__main__":
    main()
