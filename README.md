# 模拟器连点器

MuMu 模拟器自动化点击工具集。支持后台 adb 点击（不抢焦点）、真实键盘映射、序列循环、自定义频率。

## 文件说明

| 文件 | 说明 |
|---|---|
| `mumu_gui.py` | **图形界面**（推荐），序列/频率/校准/实时状态 |
| `mumu_seq.py` | 命令行版，序列循环 + 热更新 |
| `mumu_keys.py` | 命令行版，按键循环 |
| `mumu_keys_i.py` | 交互式 REPL，按单键即发 |
| `mumu_click.py` | 多实例轮转点击 |
| `mumu_common.py` | 共享配置：自动探测 MuMu 安装路径 / adb |
| `aola/` | 奥拉星手游 OCR 自动化机器人 |

## 环境要求

- Windows
- Python 3.8+
- MuMu 模拟器（已安装并启动至少一个实例）
- adb（`C:\Android\adb.exe` 或加入 PATH）

依赖（仅 `aola/` 用）：`opencv-python`、`rapidocr-onnxruntime`。连点器本身只用标准库 + tkinter。

## 安装（推荐）

下载 `MumuClicker.exe`，双击运行：

1. 弹出安装向导：可**自定义安装位置**（默认 `%LOCALAPPDATA%\MumuClicker`），选择桌面快捷方式 / 开机自启
2. 自动复制、建快捷方式、注册卸载项
3. 安装完成后自动启动

> exe 约 12 MB：内嵌 Python 运行时 + Tk（GUI）+ Pillow（图标），已排除 numpy 等无关依赖。

启动后：
- 关闭窗口 = 收进**系统托盘**，双击托盘图标重新打开
- **Ctrl+Shift+M** 全局热键唤起/隐藏（可在设置页换组合）
- 托盘右键菜单：显示窗口 / 开始停止 / 打开安装目录 / 退出
- **多套配置方案**：顶部下拉切换，保存 / 另存为 / 删除
- **时间轴模式**：每步单独指定间隔，例如 `1 200` / `2:150` / `3`
- MuMu 未启动时弹窗提示，可一键拉起
- 卸载：控制面板「应用和功能」里找到「模拟器连点器」

## 从源码运行

```bash
pip install -r requirements.txt
python mumu_app.py      # 启动器 + 托盘

# 或者只跑界面
python mumu_gui.py

# 命令行一次性运行
python mumu_seq.py --seq 123321 --hz 6 --round 1
```

## 打包 exe

```bash
python build.py --clean
# 产物: dist/MumuClicker.exe
```

## 环境配置（换电脑不用改代码）

脚本会自动探测 MuMu 安装路径和 adb。探测不到时用下面任一方式：

**方式一：环境变量**

```bash
set MUMU_MANAGER="D:\Program Files\Netease\MuMu\nx_main\MuMuManager.exe"
```

**方式二：本地配置**

新建 `mumu_local.json`（已在 `.gitignore` 中，不会上传）：

```json
{
  "mumu_manager": "D:\\Program Files\\Netease\\MuMu\\nx_main\\MuMuManager.exe",
  "adb": "C:\\Android\\adb.exe"
}
```

运行 `python mumu_common.py` 可查看探测结果。

## 两种点击模式

- **adb（默认）**：直接注入触摸事件，不抢焦点，模拟器可最小化
- **key**：发送键盘事件走 MuMu 键鼠映射，需窗口在前台

坐标从 MuMu 键鼠映射配置自动读取，也可用 GUI 的「校准坐标」手动指定。
校准结果存在 `tap_coords.json`（已 gitignore）。

## adb 端口规则

MuMu 实例的 adb 端口为 `16384 + 实例编号 × 32`：
实例 0 → 16384，实例 2 → 16448。

## aola/ 子目录

奥拉星手游自动化机器人（OCR + 状态机），依赖 `opencv-python`、`rapidocr-onnxruntime`。

## 许可证

本项目采用 **GNU General Public License v3.0**（GPL-3.0-only）。

Copyright (C) 2026 **Azcfh**

完整条款见 [LICENSE](LICENSE)。分发或修改本软件时需保留版权声明，并以相同许可证开源。

程序内「关于」页会显示许可证、版权信息和构建标记（`mumu-clicker-build-7f3a9c21-Azcfh`），
可用于识别基于本项目的衍生版本。

## 兼容性说明

适配多种 MuMu 安装情况：

| 情况 | 处理方式 |
|---|---|
| MuMu 12 / Nx（`MuMuNxMain.exe`） | 自动识别 |
| 旧版 MuMu / MuMu Player（`MuMuPlayer.exe`） | 自动识别 |
| 装在任意盘符 | 注册表 + 常见路径 + 浅层搜索 |
| 非常规目录 | 设置页「定位 MuMu…」手动指定，写入 `mumu_local.json` |
| 系统 adb 不在 PATH | 自动使用 MuMu 自带的 adb |
| 中文/英文系统输出编码不同 | 自动尝试 UTF-8 / GBK |

「启动 MuMu」会同时拉起主程序和上次使用的实例；没有记录时，
按各实例 `data.vdi` 大小推测哪个装了游戏（通常就是你在用的那个）。
