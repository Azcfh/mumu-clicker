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

## 快速开始

```bash
# 启动图形界面
python mumu_gui.py

# 命令行一次性运行
python mumu_seq.py --seq 123321 --hz 6 --round 1
```

## 两种点击模式

- **adb（默认）**：直接注入触摸事件，不抢焦点，模拟器可最小化
- **key**：发送键盘事件走 MuMu 键鼠映射，需窗口在前台

坐标从 MuMu 键鼠映射配置自动读取，也可用 GUI 校准功能手动指定。

## aola/ 子目录

奥拉星手游自动化机器人（OCR + 状态机），依赖 `opencv-python`、`rapidocr-onnxruntime`。
