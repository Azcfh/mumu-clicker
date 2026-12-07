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

## 快速开始

```bash
# 启动图形界面
python mumu_gui.py

# 命令行一次性运行
python mumu_seq.py --seq 123321 --hz 6 --round 1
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
