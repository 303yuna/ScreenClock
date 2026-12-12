# 屏幕时钟 ScreenClock

像 Windows 未激活水印那样，安静待在屏幕右下角显示时间。

没有窗口、没有底板、只有字。鼠标直接穿过，不挡点击，不进任务栏，不抢焦点。它会看背景颜色自动切换深浅字色，并且能压在全屏窗口上面——包括那些自己也设了「总在最前」的全屏软件。

界面支持简体中文、English、日本語，首次按系统语言自动选，可在设置面板里切换。

## 下载

到 [Releases](../../releases) 下载 `ScreenClock-Setup.exe`，双击安装即可。单个 exe，不联网、无外部依赖。

## 安装后

桌面上多两个快捷方式：

- **屏幕时钟** — 把时钟叫出来（后台有守护进程）
- **时钟设置** — 打开设置面板，改完立即生效

开机自动启动。设置面板可以调：位置、字号、是否显示秒/日期/12 小时制、深浅背景字色、不透明度、底板浓度、文字轮廓。

配置文件在安装目录的 `config.json`，手工改也行，约半秒生效。底部「恢复默认」一键还原。

## 为什么能压住全屏

靠的是 UIAccess 权限，窗口被放进比「置顶」更高一层的合成区——Windows 留给屏幕阅读器、放大镜这类辅助软件的通道。拿到它有三个硬条件，安装程序会自动办：

1. 程序有数字签名
2. 签名证书在「受信任的根证书颁发机构」里
3. 程序装在 Program Files 这类受保护目录

所以安装时会创建一张自签名证书（`CN=ScreenClock Root CA` + `CN=ScreenClock Code Signing`）、装进本机受信任根、给程序签名，再装到 `C:\Program Files\ScreenClock`。会弹一次管理员确认（UAC），这是必须的。**卸载时会自动清掉这张证书。**

> 自签名证书只用于本机的 UIAccess 签名，不仿冒任何第三方，也不联网。介意的话可以看完 `installer.py` 里的签名段再决定装不装。

安装界面可以改路径，但**离开 Program Files 就失去 UIAccess**，退回普通的「总在最前」，压不住全屏置顶窗口。想保住这个能力就别换。

批量静默安装：

```
屏幕时钟安装包.exe --silent --dir "C:\Program Files\ScreenClock"
```

## 卸载

Windows 设置 → 应用 → 已安装的应用 → 屏幕时钟 → 卸载；或开始菜单里的「卸载屏幕时钟」。会删程序、快捷方式、开机启动项、注册表项和那张自签名证书。

临时关掉：安装目录里运行 `ScreenClock.exe --stop`（开机还会起来）。

日志在安装目录的 `clock.log`，里面会写是否成功进入 UIAccess 合成层。

## 从源码构建

需要 Windows + Python 3.10+：

```
pip install PySide6 pyinstaller
python build.py
```

产出 `dist/屏幕时钟安装包.exe`。`build.py` 依次执行：

1. `ScreenClockShare.spec` — 时钟、守护、安装器、卸载器四个独立 exe，共用一套 `_internal`（必须四个独立 Analysis，共用一个会让入口错乱）
2. 把 `dist/ScreenClockBundle/` 整个压成 `dist/bundle.zip`
3. `屏幕时钟安装包.spec` — 极简引导器 `_bootstrap.py` 内嵌 zip，双击后解压到 `%LOCALAPPDATA%\ScreenClock\setup_files` 再启动安装器

## 源码结构

程序本体：

| 文件 | 作用 |
| --- | --- |
| `app.py` | 时钟入口，启动窗口 |
| `app_clock.py` | 时钟窗口本体：画时间、日期、采样背景亮度自动换深浅字色 |
| `app_settings.py` | 设置面板（位置/字号/配色/透明度，中/日/英三语可切换） |
| `app_config.py` | 配置读写，`config.json` 落在安装目录，改完约半秒生效 |
| `app_guard.py` | 守护逻辑：检测时钟是否还活着，没了就拉起，靠命名互斥体做单实例 |
| `guard_main.py` | 守护进程入口（开机自启跑的是它） |
| `win32_compat.py` | 纯 ctypes 抓屏算亮度，替代 pywin32，省掉 MFC 依赖 |
| `i18n.py` | 全部界面文案的中/日/英字典 + 系统语言检测 |

安装与卸载：

| 文件 | 作用 |
| --- | --- |
| `installer.py` | 安装器：解压 → 建自签名证书 → 签名 → 写快捷方式/注册表 → 启动 |
| `app_uninstall.py` | 卸载逻辑：清进程、目录、快捷方式、注册表、证书 |
| `uninstall_main.py` | 卸载 exe 入口，带确认框，双击即提权 |
| `_bootstrap.py` | 单文件安装包的引导器：解压 bundle.zip 再启动安装器 |

打包配置：

| 文件 | 作用 |
| --- | --- |
| `build.py` | 一键打包脚本，串起下面三步 |
| `ScreenClockShare.spec` | 时钟/守护/安装器/卸载器四个独立 exe，共用一套 `_internal` |
| `屏幕时钟安装包.spec` | 单文件引导器，内嵌 bundle.zip |
| `admin.manifest` | 安装器/卸载器的管理员提权清单 |
| `uiaccess.manifest` | 时钟的 UIAccess 清单（压全屏的关键） |
| `ScreenClock.spec` 等三个旧 spec | 早期单 exe 打包方案，已由 `ScreenClockShare.spec` 取代 |

`app.ico` 是图标，`装好之后.png` 是效果截图，`说明.txt` 是给最终用户的说明。

## 许可

MIT。自签名证书在用户本机生成、仅用于该机 UIAccess 签名，作者不持有也不分发任何私钥。
