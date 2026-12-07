# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""共享配置：自动探测 MuMu 安装位置、adb 端口规则、依赖命令。

优先级：
  1. 环境变量 MUMU_MANAGER / MUMU_PATH
  2. ../mumu_local.json 里的 {"mumu_manager": "...", "adb": "..."}
  3. 常见安装路径自动探测
本地私有配置 mumu_local.json 已在 .gitignore 中忽略，不会推到 GitHub。
"""
import glob
import json
import os
import shutil
import sys

# 构建标记：用于识别基于本项目的衍生版本（见 LICENSE）
BUILD_TAG = "mumu-clicker-build-7f3a9c21-Azcfh"

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_CFG = os.path.join(HERE, "mumu_local.json")


def is_frozen():
    return getattr(sys, "frozen", False)


def data_dir():
    """运行时可写目录：打包后放 %APPDATA%\\MumuClicker，源码模式放项目目录。"""
    if is_frozen():
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "MumuClicker")
    else:
        d = HERE
    os.makedirs(d, exist_ok=True)
    return d


def resource_path(rel):
    """只读资源（图标等）：打包后从 sys._MEIPASS 取。"""
    base = getattr(sys, "_MEIPASS", HERE)
    return os.path.join(base, rel)


def _local_cfg_paths():
    p = [LOCAL_CFG]
    if is_frozen():
        p.append(os.path.join(data_dir(), "mumu_local.json"))
    return p


def _candidates():
    out = []
    env = os.environ.get("MUMU_MANAGER") or os.environ.get("MUMU_PATH")
    if env:
        out.append(env if env.lower().endswith("mumumanager.exe") else os.path.join(env, "nx_main", "MuMuManager.exe"))
    for cfg_path in _local_cfg_paths():
        if os.path.exists(cfg_path):
            try:
                cfg = json.load(open(cfg_path, encoding="utf-8"))
                p = cfg.get("mumu_manager") or cfg.get("path")
                if p:
                    out.append(p if p.lower().endswith("exe") else os.path.join(p, "nx_main", "MuMuManager.exe"))
            except Exception:
                pass
    pf = [
        os.environ.get("ProgramFiles", "C:\\Program Files"),
        os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)"),
        "D:\\Program Files", "C:\\Program Files", "D:\\", "C:\\",
    ]
    for root in pf:
        out.append(os.path.join(root, "Netease", "MuMu", "nx_main", "MuMuManager.exe"))
    # 再宽松搜一下（只搜一层，避免慢）
    for root in pf:
        out += glob.glob(os.path.join(root, "*", "Netease", "MuMu", "nx_main", "MuMuManager.exe"))
    return out


def find_manager():
    for p in _candidates():
        if p and os.path.isfile(p):
            return p
    return None


def adb_cmd():
    if os.path.exists(LOCAL_CFG):
        try:
            p = json.load(open(LOCAL_CFG, encoding="utf-8")).get("adb")
            if p:
                return p
        except Exception:
            pass
    return shutil.which("adb") or "adb"


def adb_port(idx):
    return 16384 + int(idx) * 32


MUMU_MANAGER = find_manager()
ADB = adb_cmd()


def find_launcher():
    """MuMu 启动器（用于模拟器没开时拉起）。"""
    if MUMU_MANAGER:
        p = os.path.join(os.path.dirname(MUMU_MANAGER), "MuMuNxLauncher.exe")
        if os.path.isfile(p):
            return p
    return None

if __name__ == "__main__":
    print("MUMU_MANAGER =", MUMU_MANAGER or "(未找到，请设环境变量或写 mumu_local.json)")
    print("ADB          =", ADB)
