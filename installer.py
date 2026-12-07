"""自安装 / 卸载逻辑。

单文件 exe 首次运行时把自己复制到 %LOCALAPPDATA%\\MumuClicker，
建快捷方式、注册卸载项；--uninstall 时反向清理。
"""
import os
import shutil
import subprocess
import sys
import winreg

APP_NAME = "MumuClicker"
APP_TITLE = "模拟器连点器"
APP_VERSION = "1.0.0"
EXE_NAME = "MumuClicker.exe"

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
# 测试用：MUMUCLICKER_DIR 可覆盖安装目录
INSTALL_DIR = os.environ.get("MUMUCLICKER_DIR") or os.path.join(LOCALAPPDATA, APP_NAME)
INSTALL_EXE = os.path.join(INSTALL_DIR, EXE_NAME)
MARKER = os.path.join(INSTALL_DIR, ".installed")
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_frozen():
    return getattr(sys, "frozen", False)


def running_exe():
    """当前可执行文件路径（打包后指向原始 exe）。"""
    if is_frozen():
        return os.path.abspath(sys.argv[0])
    return os.path.abspath(sys.executable)


def is_installed():
    return os.path.isfile(MARKER) and os.path.isfile(INSTALL_EXE)


def is_running_installed():
    try:
        return os.path.normcase(os.path.abspath(running_exe())) == os.path.normcase(os.path.abspath(INSTALL_EXE))
    except Exception:
        return False


def _ps(cmd):
    """跑一段 PowerShell，返回 (code, out)。"""
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return 1, str(e)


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


def install(src_exe=None, desktop_shortcut=True, start_menu=True, autostart=False, log=print):
    """把自身安装到 INSTALL_DIR。返回安装后的 exe 路径。"""
    src = src_exe or running_exe()
    os.makedirs(INSTALL_DIR, exist_ok=True)

    if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(INSTALL_EXE)):
        log(f"复制 {src} -> {INSTALL_EXE}")
        shutil.copy2(src, INSTALL_EXE)

    with open(MARKER, "w", encoding="utf-8") as f:
        f.write(APP_VERSION)

    if desktop_shortcut:
        lnk = os.path.join(desktop_dir(), f"{APP_TITLE}.lnk")
        c, o = make_shortcut(lnk, INSTALL_EXE, INSTALL_DIR)
        log(("桌面快捷方式: " if c == 0 else "桌面快捷方式失败: ") + o.strip()[:80])

    if start_menu:
        folder = os.path.join(start_menu_dir(), APP_TITLE)
        os.makedirs(folder, exist_ok=True)
        lnk = os.path.join(folder, f"{APP_TITLE}.lnk")
        c, o = make_shortcut(lnk, INSTALL_EXE, INSTALL_DIR)
        log(("开始菜单: " if c == 0 else "开始菜单失败: ") + o.strip()[:80])

    set_autostart(autostart)

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_TITLE)
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, INSTALL_DIR)
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, INSTALL_EXE)
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "Azcfh")
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{INSTALL_EXE}" --uninstall')
        log("已注册卸载项")
    except Exception as e:
        log(f"注册卸载项失败: {e}")

    log("安装完成")
    return INSTALL_EXE


def set_autostart(on):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{INSTALL_EXE}" --tray')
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


def uninstall(log=print):
    """清理安装目录、快捷方式、注册表。删自身用延迟 cmd。"""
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

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        log("删除卸载注册项")
    except Exception:
        pass

    # 延迟删除目录（当前进程可能正占用）
    bat = os.path.join(os.environ.get("TEMP", "."), "_mumuclicker_uninstall.bat")
    with open(bat, "w", encoding="gbk") as f:
        f.write("@echo off\r\n")
        f.write("timeout /t 2 /nobreak >nul\r\n")
        f.write(f'rmdir /s /q "{INSTALL_DIR}"\r\n')
        f.write(f'del /f /q "{bat}"\r\n')
    subprocess.Popen(["cmd", "/c", "start", "/min", "", bat],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                     close_fds=True)
    log("卸载任务已排队")
