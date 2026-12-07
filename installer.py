# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""自安装 / 卸载逻辑。

单文件 exe 首次运行时把自己复制到安装目录（默认 %LOCALAPPDATA%\\MumuClicker，
可在安装向导里改），建快捷方式、注册卸载项；--uninstall 时反向清理。
安装位置记在 HKCU\\Software\\MumuClicker，供后续启动和卸载读取。
"""
import os
import shutil
import subprocess
import sys
import winreg

APP_NAME = "MumuClicker"
APP_TITLE = "模拟器连点器"
APP_VERSION = "1.0.3"
EXE_NAME = "MumuClicker.exe"

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
DEFAULT_DIR = os.path.join(LOCALAPPDATA, APP_NAME)
# 测试用覆盖
INSTALL_DIR = os.environ.get("MUMUCLICKER_DIR") or DEFAULT_DIR
INSTALL_EXE = os.path.join(INSTALL_DIR, EXE_NAME)

UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
CFG_KEY = rf"Software\{APP_NAME}"


# ---------------------------------------------------------------- 基础
def is_frozen():
    return getattr(sys, "frozen", False)


def running_exe():
    if is_frozen():
        return os.path.abspath(sys.argv[0])
    return os.path.abspath(sys.executable)


def _ps(cmd):
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return 1, str(e)


# ---------------------------------------------------------------- 安装位置
def saved_install_dir():
    """读取已记录的安装目录（注册表优先，其次环境变量/默认）。"""
    if os.environ.get("MUMUCLICKER_DIR"):
        return os.environ["MUMUCLICKER_DIR"]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CFG_KEY) as k:
            v, _ = winreg.QueryValueEx(k, "InstallDir")
            if v:
                return v
    except Exception:
        pass
    return DEFAULT_DIR


def exe_path(install_dir=None):
    return os.path.join(install_dir or saved_install_dir(), EXE_NAME)


def is_installed():
    d = saved_install_dir()
    return os.path.isfile(os.path.join(d, ".installed")) and os.path.isfile(os.path.join(d, EXE_NAME))


def is_running_installed():
    try:
        return os.path.normcase(os.path.abspath(running_exe())) == os.path.normcase(os.path.abspath(exe_path()))
    except Exception:
        return False


# ---------------------------------------------------------------- 快捷方式
def make_shortcut(lnk_path, target, workdir, args=""):
    lnk = lnk_path.replace("'", "''")
    cmd = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{lnk}'); "
        f"$s.TargetPath = '{target}'; "
        f"$s.WorkingDirectory = '{workdir}'; "
        f"$s.IconLocation = '{target},0'; "
        f"$s.Description = '{APP_TITLE}'; "
        + (f"$s.Arguments = '{args}'; " if args else "")
        + "$s.Save()"
    )
    return _ps(cmd)


def desktop_dir():
    code, out = _ps("[Environment]::GetFolderPath('Desktop')")
    return out.strip() or os.path.join(os.path.expanduser("~"), "Desktop")


def start_menu_dir():
    base = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.join(base, "Microsoft", "Windows", "Start Menu", "Programs")


# ---------------------------------------------------------------- 安装
def install(src_exe=None, install_dir=None, desktop_shortcut=True, start_menu=True,
            autostart=False, log=print):
    """安装到 install_dir（默认 DEFAULT_DIR），返回安装后的 exe 路径。"""
    target_dir = os.path.abspath(install_dir or DEFAULT_DIR)
    target_exe = os.path.join(target_dir, EXE_NAME)
    marker = os.path.join(target_dir, ".installed")

    src = os.path.abspath(src_exe or running_exe())
    os.makedirs(target_dir, exist_ok=True)

    if os.path.normcase(src) != os.path.normcase(target_exe):
        log(f"复制到 {target_dir}")
        shutil.copy2(src, target_exe)

    with open(marker, "w", encoding="utf-8") as f:
        f.write(APP_VERSION)

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CFG_KEY) as k:
            winreg.SetValueEx(k, "InstallDir", 0, winreg.REG_SZ, target_dir)
    except Exception as e:
        log(f"记录安装路径失败: {e}")

    if desktop_shortcut:
        lnk = os.path.join(desktop_dir(), f"{APP_TITLE}.lnk")
        c, o = make_shortcut(lnk, target_exe, target_dir)
        log(("桌面快捷方式已创建" if c == 0 else "桌面快捷方式失败: " + o.strip()[:80]))

    if start_menu:
        folder = os.path.join(start_menu_dir(), APP_TITLE)
        os.makedirs(folder, exist_ok=True)
        lnk = os.path.join(folder, f"{APP_TITLE}.lnk")
        c, o = make_shortcut(lnk, target_exe, target_dir)
        log(("开始菜单项已创建" if c == 0 else "开始菜单失败: " + o.strip()[:80]))

    set_autostart(autostart, target_exe)

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_TITLE)
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, target_dir)
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, target_exe)
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "Azcfh")
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{target_exe}" --uninstall')
        log("已注册卸载项")
    except Exception as e:
        log(f"注册卸载项失败: {e}")

    log("安装完成")
    return target_exe


# ---------------------------------------------------------------- 自启
def set_autostart(on, target_exe=None):
    exe = target_exe or exe_path()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{exe}" --tray')
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except Exception:
        return False


# ---------------------------------------------------------------- 卸载
def uninstall(log=print):
    target_dir = saved_install_dir()
    set_autostart(False)

    for lnk in (
        os.path.join(desktop_dir(), f"{APP_TITLE}.lnk"),
        os.path.join(start_menu_dir(), APP_TITLE, f"{APP_TITLE}.lnk"),
    ):
        try:
            if os.path.exists(lnk):
                os.remove(lnk)
                log(f"删除 {lnk}")
        except Exception:
            pass
    try:
        os.rmdir(os.path.join(start_menu_dir(), APP_TITLE))
    except Exception:
        pass

    for key in (UNINSTALL_KEY, CFG_KEY):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            log(f"删除注册表 {key}")
        except Exception:
            pass

    bat = os.path.join(os.environ.get("TEMP", "."), "_mumuclicker_uninstall.bat")
    with open(bat, "w", encoding="gbk") as f:
        f.write("@echo off\r\n")
        f.write("timeout /t 2 /nobreak >nul\r\n")
        f.write(f'rmdir /s /q "{target_dir}"\r\n')
        f.write(f'del /f /q "{bat}"\r\n')
    subprocess.Popen(["cmd", "/c", "start", "/min", "", bat],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                     close_fds=True)
    log("卸载任务已排队")
