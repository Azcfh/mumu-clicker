# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""共享配置：自动探测 MuMu 安装位置、adb、实例信息。

适配范围：
  * MuMu 12 / Nx（MuMuNxMain.exe + nx_main\\MuMuManager.exe）
  * 旧版 MuMu / MuMu Player（MuMuPlayer.exe + 根目录 MuMuManager.exe）
  * 任意盘符/目录（环境变量、本地配置、注册表、常见路径、浅层搜索）
  * 中英文系统（输出编码 utf-8 / gbk 自动兼容）
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

# 构建标记：用于识别基于本项目的衍生版本（见 LICENSE）
BUILD_TAG = "mumu-clicker-build-7f3a9c21-Azcfh"

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_CFG = os.path.join(HERE, "mumu_local.json")

MAIN_NAMES = ("MuMuNxMain.exe", "MuMuPlayer.exe", "MuMuNxLauncher.exe")
ADB_NAMES = ("adb.exe", "adb")


def is_frozen():
    return getattr(sys, "frozen", False)


def data_dir():
    """运行时可写目录：打包后放 %APPDATA%\\MumuClicker，源码模式放项目目录。"""
    if is_frozen():
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "MumuClicker")
    else:
        d = HERE
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", HERE)
    return os.path.join(base, rel)


# ---------------------------------------------------------------- 解码
def decode_bytes(b):
    """MuMu 各版本输出编码不一致（UTF-8 / GBK 兜底）。"""
    if not b:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gbk", "cp936"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", "ignore")


def run_cmd(args, timeout=25, cwd=None):
    """跑命令并返回 (code, stdout, stderr)，不抛异常。"""
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode, decode_bytes(p.stdout), decode_bytes(p.stderr)
    except Exception as e:
        return -1, "", str(e)


# ---------------------------------------------------------------- 本地配置
def _local_cfg_paths():
    p = [LOCAL_CFG]
    if is_frozen():
        p.append(os.path.join(data_dir(), "mumu_local.json"))
    return p


def read_local_cfg():
    for p in _local_cfg_paths():
        if os.path.exists(p):
            try:
                return json.load(open(p, encoding="utf-8"))
            except Exception:
                pass
    return {}


def save_local_cfg(cfg):
    """把用户手动定位的路径写进 mumu_local.json。"""
    target = _local_cfg_paths()[0]
    try:
        old = read_local_cfg()
        old.update(cfg)
        json.dump(old, open(target, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 路径探测
def _from_registry():
    """从卸载信息里找 MuMu 安装目录，覆盖任意盘符。"""
    result = []
    try:
        import winreg
    except Exception:
        return result

    locations = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, path in locations:
        try:
            with winreg.OpenKey(hive, path) as root:
                count = winreg.QueryInfoKey(root)[0]
                for i in range(count):
                    try:
                        name = winreg.EnumKey(root, i)
                        with winreg.OpenKey(root, name) as k:
                            try:
                                display, _ = winreg.QueryValueEx(k, "DisplayName")
                            except OSError:
                                continue
                            if "MuMu" not in str(display):
                                continue
                            for field in ("InstallLocation", "DisplayIcon"):
                                try:
                                    loc, _ = winreg.QueryValueEx(k, field)
                                except OSError:
                                    continue
                                loc = str(loc).strip().strip('"')
                                if loc.lower().endswith(".exe"):
                                    loc = os.path.dirname(loc)
                                if loc and os.path.isdir(loc):
                                    result.append(os.path.join(loc, "nx_main", "MuMuManager.exe"))
                                    result.append(os.path.join(loc, "MuMuManager.exe"))
                    except OSError:
                        continue
        except Exception:
            continue
    return result


def _candidates():
    out = []

    env = os.environ.get("MUMU_MANAGER") or os.environ.get("MUMU_PATH")
    if env:
        out.append(env if env.lower().endswith(".exe") else os.path.join(env, "nx_main", "MuMuManager.exe"))

    cfg = read_local_cfg()
    p = cfg.get("mumu_manager") or cfg.get("path")
    if p:
        out.append(p if p.lower().endswith(".exe") else os.path.join(p, "nx_main", "MuMuManager.exe"))

    out += _from_registry()

    roots = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        "D:\\Program Files", "E:\\Program Files", "F:\\Program Files",
        "D:\\", "E:\\", "F:\\",
    ]
    for root in roots:
        for sub in ("Netease", ""):
            base = os.path.join(root, sub) if sub else root
            out.append(os.path.join(base, "MuMu", "nx_main", "MuMuManager.exe"))
            out.append(os.path.join(base, "MuMu", "MuMuManager.exe"))
            out += glob.glob(os.path.join(base, "MuMu*", "nx_main", "MuMuManager.exe"))
            out += glob.glob(os.path.join(base, "MuMu*", "MuMuManager.exe"))
    return out


def find_manager():
    for p in _candidates():
        if p and os.path.isfile(p):
            return os.path.normpath(p)
    return None


def mumu_root():
    if not MUMU_MANAGER:
        return None
    d = os.path.dirname(MUMU_MANAGER)
    return os.path.dirname(d) if os.path.basename(d).lower() == "nx_main" else d


def find_launcher():
    """MuMu 主程序：新版 MuMuNxMain.exe，旧版 MuMuPlayer.exe。"""
    root = mumu_root()
    if not root:
        return None
    for d in (os.path.join(root, "nx_main"), root):
        for name in MAIN_NAMES:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
    return None


def find_adb():
    """优先系统 adb，其次 MuMu 自带 adb。"""
    cfg = read_local_cfg()
    if cfg.get("adb") and os.path.isfile(cfg["adb"]):
        return cfg["adb"]
    w = shutil.which("adb")
    if w:
        return w
    root = mumu_root()
    if root:
        for d in (os.path.join(root, "nx_main"), root, os.path.join(root, "shell")):
            for name in ADB_NAMES:
                p = os.path.join(d, name)
                if os.path.isfile(p):
                    return p
    return "adb"


def adb_port(idx):
    return 16384 + int(idx) * 32


def guess_instance():
    """按 VM 磁盘大小猜最可能装了游戏的实例编号。"""
    root = mumu_root()
    if not root:
        return None
    vms = os.path.join(root, "vms")
    best, best_size = None, -1
    try:
        for name in os.listdir(vms):
            m = re.search(r"-(\d+)$", name)
            if not m:
                continue
            vdi = os.path.join(vms, name, "data.vdi")
            size = os.path.getsize(vdi) if os.path.isfile(vdi) else 0
            if size > best_size:
                best, best_size = int(m.group(1)), size
    except Exception:
        return None
    return best


# ---------------------------------------------------------------- 状态
STATE_FILE = os.path.join(data_dir(), "state.json")


def get_state(key, default=None):
    try:
        return json.load(open(STATE_FILE, encoding="utf-8")).get(key, default)
    except Exception:
        return default


def set_state(key, value):
    try:
        d = {}
        if os.path.exists(STATE_FILE):
            d = json.load(open(STATE_FILE, encoding="utf-8"))
        d[key] = value
        json.dump(d, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass


# ---------------------------------------------------------------- MuMuManager
MUMU_MANAGER = find_manager()
ADB = find_adb()


def manager_json(args, timeout=25):
    """调用 MuMuManager 并解析 JSON；失败返回 None。"""
    if not MUMU_MANAGER:
        return None
    code, out, err = run_cmd([MUMU_MANAGER] + list(args), timeout=timeout)
    txt = (out or "").strip()
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        start = txt.find("{")
        if start >= 0:
            try:
                return json.loads(txt[start:])
            except Exception:
                return None
    return None


def list_instances():
    """返回 [(index, name, running)]，读不到时返回 []。"""
    data = manager_json(["info", "-v", "all"], timeout=20)
    if not isinstance(data, dict):
        return []
    out = []
    for k, v in data.items():
        if not isinstance(v, dict):
            continue
        try:
            idx = int(v.get("index", k))
        except Exception:
            continue
        out.append((idx, v.get("name", ""), bool(v.get("is_process_started"))))
    return sorted(out)


if __name__ == "__main__":
    print("MUMU_MANAGER =", MUMU_MANAGER or "(未找到，请在软件里手动定位)")
    print("ADB          =", ADB)
    print("launcher     =", find_launcher() or "(未找到)")
    print("instances    =", list_instances())
    print("guess        =", guess_instance())
