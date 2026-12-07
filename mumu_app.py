# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""模拟器连点器 — 启动器 / 托盘主程序。

行为：
  * 单文件 exe 首次运行 -> 安装向导 -> 复制到 %LOCALAPPDATA%\\MumuClicker -> 启动
  * 已安装 -> 直接运行，关闭窗口收进托盘
  * --tray    启动后直接最小化到托盘（开机自启用）
  * --uninstall 卸载
"""
import ctypes
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk

import installer
import mumu_gui
from mumu_common import resource_path

APP_VERSION = installer.APP_VERSION


# ---------------------------------------------------------------- 单实例
def acquire_single_instance():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateMutexW(None, False, "Global\\MumuClicker_SingleInstance")
    if kernel32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS
        return None
    return handle


# ---------------------------------------------------------------- 安装向导
class InstallWindow:
    def __init__(self, root, updating=False):
        self.root = root
        self.done = False
        self.updating = updating
        root.title(f"{installer.APP_TITLE} {'更新' if updating else '安装'}")
        root.resizable(False, False)
        try:
            root.iconbitmap(resource_path("assets/icon.ico"))
        except Exception:
            pass

        frm = ttk.Frame(root, padding=18)
        frm.grid()

        ttk.Label(frm, text=installer.APP_TITLE,
                  font=("Microsoft YaHei UI", 16, "bold")).grid(row=0, column=0, sticky="w")
        subtitle = (f"更新到 {APP_VERSION}（覆盖现有安装）" if updating
                    else f"版本 {APP_VERSION}   ·   安装到本机")
        ttk.Label(frm, text=subtitle, foreground="#666").grid(row=1, column=0, sticky="w", pady=(2, 12))

        ttk.Label(frm, text="安装位置").grid(row=2, column=0, sticky="w")
        self.var_path = tk.StringVar(value=installer.saved_install_dir() if updating else installer.DEFAULT_DIR)
        path_row = ttk.Frame(frm)
        path_row.grid(row=3, column=0, sticky="we", pady=(2, 12))
        e = ttk.Entry(path_row, textvariable=self.var_path, width=48)
        e.grid(row=0, column=0, sticky="we")
        path_row.columnconfigure(0, weight=1)
        ttk.Button(path_row, text="浏览…", width=8, command=self.browse).grid(row=0, column=1, padx=(6, 0))

        box = ttk.LabelFrame(frm, text="选项", padding=8)
        box.grid(row=4, column=0, sticky="we")
        self.var_desktop = tk.BooleanVar(value=True)
        self.var_menu = tk.BooleanVar(value=True)
        self.var_auto = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="创建桌面快捷方式", variable=self.var_desktop).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(box, text="创建开始菜单项", variable=self.var_menu).grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(box, text="开机自动启动（最小化到托盘）", variable=self.var_auto).grid(row=2, column=0, sticky="w")

        self.lbl = ttk.Label(frm, text="", foreground="#1a7f37")
        self.lbl.grid(row=5, column=0, sticky="w", pady=(10, 0))

        btns = ttk.Frame(frm)
        btns.grid(row=6, column=0, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="取消", command=self.cancel).grid(row=0, column=0, padx=(0, 8))
        self.btn = ttk.Button(btns, text="更新" if updating else "安装", command=self.do_install)
        self.btn.grid(row=0, column=1)

    def browse(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="选择安装位置", initialdir=self.var_path.get() or installer.DEFAULT_DIR)
        if d:
            # 统一用反斜杠，避免路径混用
            self.var_path.set(os.path.normpath(d))

    def do_install(self):
        target = (self.var_path.get() or "").strip()
        if not target:
            self.lbl.configure(text="请填写安装位置", foreground="#c00")
            return
        target = os.path.normpath(os.path.abspath(target))
        try:
            os.makedirs(target, exist_ok=True)
            probe = os.path.join(target, ".write_test")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
        except Exception as e:
            self.lbl.configure(text=f"该位置不可写: {e}", foreground="#c00")
            return

        self.btn.configure(state="disabled")
        self.lbl.configure(text="正在安装…", foreground="#1a7f37")
        self.root.update_idletasks()

        def work():
            try:
                exe = installer.install(
                    install_dir=target,
                    desktop_shortcut=self.var_desktop.get(),
                    start_menu=self.var_menu.get(),
                    autostart=self.var_auto.get(),
                    log=lambda m: self.root.after(0, self.lbl.configure, {"text": m}),
                )
                self.root.after(0, self.finish, exe)
            except Exception as e:
                self.root.after(0, self.fail, str(e))

        threading.Thread(target=work, daemon=True).start()

    def finish(self, exe):
        self.lbl.configure(text="安装完成，正在启动…")
        self.root.update_idletasks()
        try:
            subprocess.Popen([exe], close_fds=True)
        except Exception:
            pass
        self.done = True
        self.root.destroy()

    def fail(self, msg):
        self.btn.configure(state="normal")
        self.lbl.configure(text=f"安装失败: {msg}", foreground="#c00")

    def cancel(self):
        self.root.destroy()


# ---------------------------------------------------------------- 主界面 + 托盘
class Launcher(mumu_gui.App):
    def __init__(self, root):
        super().__init__(root)
        self.root.title(f"{installer.APP_TITLE}  v{APP_VERSION}")
        try:
            self.root.iconbitmap(resource_path("assets/icon.ico"))
        except Exception:
            pass
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.tray = None
        self._make_tray()
        self.log(f"{installer.APP_TITLE} v{APP_VERSION} 已启动")
        if installer.is_frozen():
            self.log(f"安装目录: {installer.saved_install_dir()}")

    # ---------- 托盘 ----------
    def _make_tray(self):
        try:
            import pystray
            from PIL import Image
            img = Image.open(resource_path("assets/icon.png"))

            def show():
                self.root.after(0, self.show_window)

            def toggle_run():
                self.root.after(0, self._tray_toggle)

            def open_dir():
                os.startfile(installer.saved_install_dir() if installer.is_installed() else os.path.dirname(os.path.abspath(__file__)))

            def quit_app():
                self.root.after(0, self.quit_all)

            menu = pystray.Menu(
                pystray.MenuItem("显示窗口", lambda *_: show(), default=True),
                pystray.MenuItem("开始 / 停止", lambda *_: toggle_run()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("打开安装目录", lambda *_: open_dir()),
                pystray.MenuItem("退出", lambda *_: quit_app()),
            )
            self.tray = pystray.Icon("mumu_clicker", img, installer.APP_TITLE, menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception as e:
            self.tray = None
            self.log(f"托盘不可用: {e}")

    def _tray_toggle(self):
        if self.eng.running:
            self.on_stop()
        else:
            self.on_start()

    def hide_to_tray(self):
        self.save_settings()
        self.root.withdraw()
        if self.tray:
            try:
                self.tray.notify("已最小化到托盘，双击图标可重新打开", installer.APP_TITLE)
            except Exception:
                pass

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit_all(self):
        self.eng.stop()
        self.save_settings()
        self.profiles.save()
        if self.hotkey:
            try:
                self.hotkey.stop()
            except Exception:
                pass
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()


# ---------------------------------------------------------------- 入口
def main():
    if "--uninstall" in sys.argv:
        root = tk.Tk()
        root.title(installer.APP_TITLE)
        root.geometry("360x140")
        ttk.Label(root, text="正在卸载…", font=("Microsoft YaHei UI", 12)).pack(pady=40)
        root.update()
        installer.uninstall()
        root.after(800, root.destroy)
        root.mainloop()
        return

    guard = acquire_single_instance()
    if guard is None:
        # 已有实例：把焦点还给已有窗口（简单起见提示后退出）
        try:
            ctypes.windll.user32.MessageBoxW(0, "连点器已经在运行了（见托盘图标）。", installer.APP_TITLE, 0x40)
        except Exception:
            pass
        return

    # 未安装，或从别处运行已安装版本 -> 走安装/更新流程
    if installer.is_frozen() and (not installer.is_installed() or not installer.is_running_installed()):
        root = tk.Tk()
        InstallWindow(root, updating=installer.is_installed())
        root.mainloop()
        return

    root = tk.Tk()
    app = Launcher(root)
    if "--tray" in sys.argv:
        root.after(300, app.hide_to_tray)
    root.mainloop()


if __name__ == "__main__":
    main()
