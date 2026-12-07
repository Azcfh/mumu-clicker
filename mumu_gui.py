# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""MuMu 序列点击器 — 图形界面。

功能：
  * 多套配置方案切换（profiles.json）
  * 序列模式（统一频率）或时间轴模式（每步单独间隔）
  * adb 后台点击 / 真实按键
  * 全局热键 Ctrl+Alt+M 唤起或隐藏窗口
  * MuMu 未启动时提示并可一键拉起
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

import hotkey
import importlib

import mumu_common
from mumu_common import (MUMU_MANAGER, ADB, adb_port, data_dir, find_launcher,
                         BUILD_TAG, get_state, set_state, guess_instance,
                         list_instances, run_cmd, save_local_cfg)

PKG = "com.baitian.alx.alxsy.bt"
SCREEN = (1920, 1080)
HERE = os.path.dirname(os.path.abspath(__file__))
COORDS_FILE = os.path.join(data_dir(), "tap_coords.json")
SETTINGS_FILE = os.path.join(data_dir(), "gui_settings.json")
PROFILES_FILE = os.path.join(data_dir(), "profiles.json")
REPO_URL = "https://github.com/Azcfh/mumu-clicker"
APP_VERSION = "1.0.5"

user32 = ctypes.WinDLL("user32", use_last_error=True)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

VK = {
    "1": (0x31, 0x02), "2": (0x32, 0x03), "3": (0x33, 0x04),
    "4": (0x34, 0x05), "5": (0x35, 0x06), "6": (0x36, 0x07),
    "7": (0x37, 0x08), "8": (0x38, 0x09), "9": (0x39, 0x0A),
    "0": (0x30, 0x0B), "q": (0x51, 0x10), "e": (0x45, 0x12),
    "r": (0x52, 0x13), "f": (0x46, 0x21), "g": (0x47, 0x22),
    "space": (0x20, 0x39),
}

EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

HOTKEYS = {
    "Ctrl+Shift+M": (hotkey.MOD_CONTROL | hotkey.MOD_SHIFT | hotkey.MOD_NOREPEAT, 0x4D),
    "Ctrl+Shift+H": (hotkey.MOD_CONTROL | hotkey.MOD_SHIFT | hotkey.MOD_NOREPEAT, 0x48),
    "Ctrl+Shift+F9": (hotkey.MOD_CONTROL | hotkey.MOD_SHIFT | hotkey.MOD_NOREPEAT, 0x78),
    "Ctrl+Alt+M": (hotkey.MOD_CONTROL | hotkey.MOD_ALT | hotkey.MOD_NOREPEAT, 0x4D),
    "Ctrl+Alt+F9": (hotkey.MOD_CONTROL | hotkey.MOD_ALT | hotkey.MOD_NOREPEAT, 0x78),
}
HOTKEY_LABEL = "Ctrl+Shift+M"


def normalize(raw):
    out = []
    for ch in raw.lower():
        if ch in VK:
            out.append(ch)
        elif ch in (" ", "_"):
            out.append("space")
    return "".join(out)


def parse_timeline(text, default_ms):
    """每行：键 [毫秒]，例如 `1 200` / `2:150` / `3`。返回 [(key, ms)]。"""
    steps = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p for p in re.split(r"[\s,:;]+", line) if p]
        if not parts:
            continue
        key = normalize(parts[0])
        if not key:
            continue
        ms = default_ms
        if len(parts) > 1 and parts[1].replace(".", "").isdigit():
            v = float(parts[1])
            ms = int(v * 1000) if v < 20 else int(v)   # 0.2 视为秒
        steps.append((key[0], max(0, ms)))
    return steps


# ---------------------------------------------------------------- Engine
class Engine:
    def __init__(self, log):
        self.log = log
        self.lock = threading.Lock()
        self.pattern = "123321"
        self.hz = 6.0
        self.gap = 1.0
        self.mode = "adb"
        self.coords = {}
        self.serial = None
        self.hwnd = None
        self.title = ""
        self.sent = 0
        self.rounds = 0
        self.running = False
        self.use_timeline = False
        self.timeline = []
        self._stop = threading.Event()
        self._thread = None
        self.started = 0.0
        self.paused = 0.0

    # ---------------- 设备 ----------------
    def detect(self):
        if not MUMU_MANAGER:
            self.log("!! 没找到 MuMu，请设置 MUMU_MANAGER 或写 mumu_local.json")
            return False
        insts = [(i, n) for (i, n, running) in list_instances() if running]
        if not insts:
            self.log("!! 没有正在运行的实例")
            return False
        idx, name = insts[0]
        self.serial = f"127.0.0.1:{adb_port(idx)}"
        subprocess.run([ADB, "connect", self.serial], capture_output=True)
        hits = self._find_window(name or "MuMu安卓设备")
        if hits:
            self.hwnd, self.title = hits[0]
        self.log(f"实例 {idx}  adb={self.serial}  窗口={'已找到' if hits else '隐藏/托盘（adb 模式照常可用）'}")
        set_state("last_instance", idx)
        return True

    def running_instances(self):
        return [i for (i, name, running) in list_instances() if running]

    def launch_mumu(self):
        exe = find_launcher()
        if not exe:
            self.log("!! 没找到 MuMu 主程序（MuMuNxMain.exe）")
            return False
        try:
            if not self._mumu_app_running():
                subprocess.Popen([exe, "--from-shortcut"],
                                 cwd=os.path.dirname(exe), close_fds=True)
                self.log("已启动 MuMu 主程序")
            idx = get_state("last_instance")
            if idx is None:
                idx = guess_instance()
            if idx is not None:
                self.log(f"正在启动模拟器实例 {idx}…")
                self._start_instance_async(int(idx))
            else:
                self.log("!! 没找到可用实例，请手动在 MuMu 里启动")
            return True
        except Exception as e:
            self.log(f"!! 启动 MuMu 失败: {e}")
            return False

    @staticmethod
    def _mumu_app_running():
        code, out, _ = run_cmd(["tasklist", "/FI", "IMAGENAME eq MuMuNxMain.exe"], timeout=10)
        if "MuMuNxMain.exe" in out:
            return True
        code, out, _ = run_cmd(["tasklist", "/FI", "IMAGENAME eq MuMuPlayer.exe"], timeout=10)
        return "MuMuPlayer.exe" in out

    def _start_instance_async(self, idx, tries=8):
        def work():
            for _ in range(tries):
                time.sleep(3)
                if not MUMU_MANAGER:
                    return
                run_cmd([MUMU_MANAGER, "control", "-v", str(idx), "launch"], timeout=30)
                if self.running_instances():
                    self.log(f"实例 {idx} 已启动")
                    return
            self.log(f"!! 实例 {idx} 启动超时")
        threading.Thread(target=work, daemon=True).start()

    def _find_window(self, prefix):
        hits = []

        def cb(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            b = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, b, 256)
            if b.value.startswith(prefix):
                r = wt.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                if r.right - r.left > 200 and r.bottom - r.top > 200:
                    hits.append((hwnd, b.value))
            return True

        user32.EnumWindows(EnumProc(cb), 0)
        return hits

    def window_rect(self):
        if not self.hwnd:
            hits = self._find_window(self.title or "MuMu安卓设备")
            if hits:
                self.hwnd, self.title = hits[0]
        if not self.hwnd:
            return None
        r = wt.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    # ---------------- 坐标 ----------------
    def load_coords(self):
        coords, scheme = {}, "?"
        base = os.path.join(os.environ.get("APPDATA", ""), "Netease", "MuMuPlayer", "data", "keymapConfig")
        try:
            meta = json.load(open(os.path.join(base, PKG + ".json"), encoding="utf-8"))
            cur = meta.get("Current") or {}
            scheme = list(cur)[0]
            data = json.load(open(cur[scheme]["path"], encoding="utf-8"))
            for m in data.get("keymaps", []):
                txt = (m.get("key") or {}).get("text", "").strip().lower()
                rp = (m.get("icon") or {}).get("rel_position") or {}
                if txt in VK and "rel_x" in rp:
                    coords[txt] = (int(rp["rel_x"] * SCREEN[0]), int(rp["rel_y"] * SCREEN[1]))
        except Exception as e:
            self.log(f"!! 读映射失败: {e}")
        if os.path.exists(COORDS_FILE):
            try:
                coords.update({k: tuple(v) for k, v in json.load(open(COORDS_FILE, encoding="utf-8")).items()})
            except Exception:
                pass
        self.coords = coords
        self.log(f"映射方案 {scheme}: " + "  ".join(f"{k}=({x},{y})" for k, (x, y) in sorted(coords.items())))

    def save_coord(self, key, xy):
        ov = {}
        if os.path.exists(COORDS_FILE):
            try:
                ov = json.load(open(COORDS_FILE, encoding="utf-8"))
            except Exception:
                ov = {}
        ov[key] = list(xy)
        json.dump(ov, open(COORDS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        self.coords[key] = xy

    # ---------------- 输入 ----------------
    def tap(self, x, y):
        for _ in range(2):
            try:
                p = subprocess.run([ADB, "-s", self.serial, "shell",
                                    f"input touchscreen tap {int(x)} {int(y)}"],
                                   capture_output=True, text=True, timeout=8)
            except subprocess.TimeoutExpired:
                p = None
            if p is not None and "not found" not in ((p.stdout or "") + (p.stderr or "")):
                return True
            subprocess.run([ADB, "connect", self.serial], capture_output=True)
        return False

    def key(self, ch):
        if not self.hwnd:
            self.hwnd = (self._find_window(self.title or "MuMu安卓设备") or [(None, "")])[0][0]
        if not self.hwnd:
            return False
        vk, sc = VK[ch]
        prev = user32.GetForegroundWindow()
        if prev != self.hwnd:
            user32.ShowWindow(self.hwnd, 9)
            user32.SetForegroundWindow(self.hwnd)
            time.sleep(0.05)
        user32.keybd_event(vk, sc, 0, 0)
        user32.keybd_event(vk, sc, 2, 0)
        if prev and prev != self.hwnd:
            user32.SetForegroundWindow(prev)
        return True

    def press(self, ch):
        if not self.serial:
            return False
        if self.mode == "adb":
            xy = self.coords.get(ch)
            if xy and self.tap(*xy):
                self.sent += 1
                return True
        if self.key(ch):
            self.sent += 1
            return True
        return False

    # ---------------- 循环 ----------------
    def _worker(self):
        self.started = time.time()
        self.sent = 0
        self.rounds = 0
        self.paused = 0.0
        idx, last_pat, last_tl = 0, None, None
        while not self._stop.is_set():
            if self.use_timeline:
                steps = list(self.timeline)
                if not steps:
                    if self._stop.wait(0.2):
                        break
                    continue
                for ch, ms in steps:
                    if self._stop.is_set():
                        break
                    t0 = time.time()
                    self.press(ch)
                    remain = ms / 1000.0 - (time.time() - t0)
                    if remain > 0 and self._stop.wait(remain):
                        break
                self.rounds += 1
                t1 = time.time()
                self._stop.wait(self.gap)
                self.paused += time.time() - t1
                continue

            pat = self.pattern
            if pat != last_pat:
                idx, last_pat = 0, pat
                if not pat:
                    self._stop.wait(0.2)
                    continue
            ch = pat[idx % len(pat)]
            t0 = time.time()
            self.press(ch)
            idx += 1
            if idx % len(pat) == 0:
                self.rounds += 1
                t1 = time.time()
                self._stop.wait(self.gap)
                self.paused += time.time() - t1
                continue
            interval = 1.0 / self.hz if self.hz > 0 else 0.0
            remain = interval - (time.time() - t0)
            if remain > 0:
                self._stop.wait(remain)
        self.running = False

    def start(self):
        if self.running:
            return
        if not (self.timeline if self.use_timeline else self.pattern):
            return
        self._stop = threading.Event()
        self.running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        desc = f"时间轴 {len(self.timeline)} 步" if self.use_timeline else f"{self.pattern}  {self.hz}次/秒"
        self.log(f"[开始] {desc}  轮间隔{self.gap}s  模式={self.mode}")

    def stop(self):
        if self.running:
            self._stop.set()
            self._thread.join(timeout=3)
            el = max(0.001, time.time() - self.started)
            active = max(0.001, el - self.paused)
            self.running = False
            self.log(f"[停止] {self.rounds}轮  {self.sent}次  按压期 {self.sent / active:.1f}/s")

    def rate(self):
        if not self.running:
            return 0.0
        return self.sent / max(0.001, time.time() - self.started)


# ---------------------------------------------------------------- 配置方案
DEFAULT_PROFILE = {
    "pattern": "123321", "hz": 6.0, "gap": 1.0, "mode": "adb",
    "use_timeline": False, "timeline": "1 200\n2 200\n3 200",
}


class ProfileStore:
    def __init__(self, path=PROFILES_FILE):
        self.path = path
        self.data = {"current": "默认", "profiles": {"默认": dict(DEFAULT_PROFILE)}}
        self.load()

    def load(self):
        try:
            d = json.load(open(self.path, encoding="utf-8"))
            if "profiles" in d and d["profiles"]:
                self.data = d
        except Exception:
            pass

    def save(self):
        try:
            json.dump(self.data, open(self.path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    @property
    def names(self):
        return list(self.data["profiles"].keys())

    @property
    def current(self):
        return self.data.get("current", self.names[0])

    def set_current(self, name):
        self.data["current"] = name

    def get(self, name):
        return dict(self.data["profiles"].get(name, DEFAULT_PROFILE))

    def put(self, name, cfg):
        self.data["profiles"][name] = dict(cfg)
        self.data["current"] = name
        self.save()

    def delete(self, name):
        if len(self.data["profiles"]) <= 1:
            return False
        self.data["profiles"].pop(name, None)
        self.data["current"] = self.names[0]
        self.save()
        return True


# ---------------------------------------------------------------- App
class App:
    def __init__(self, root):
        self.root = root
        root.title("MuMu 序列点击器")
        root.resizable(False, False)

        self.q = queue.Queue()          # 日志队列
        self.events = queue.Queue()     # 热键等跨线程事件
        self.eng = Engine(self.log)
        self.profiles = ProfileStore()
        self.cal_key = tk.StringVar(value="1")
        self.countdown = 0
        self.hotkey = None

        self._build()
        self.eng.detect()
        self.eng.load_coords()
        self._load_profile(self.profiles.current)
        self._refresh_coords()
        self._load_settings()
        self._start_hotkey()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(200, self._tick)

    # ---------------- 构建界面 ----------------
    def _build(self):
        pad = {"padx": 6, "pady": 3}
        outer = ttk.Frame(self.root, padding=10)
        outer.grid(row=0, column=0, sticky="nsew")

        # 方案行
        prof = ttk.Frame(outer)
        prof.grid(row=0, column=0, sticky="we", pady=(0, 6))
        ttk.Label(prof, text="配置方案").grid(row=0, column=0, padx=(0, 6))
        self.var_profile = tk.StringVar()
        self.cmb_profile = ttk.Combobox(prof, textvariable=self.var_profile,
                                        values=self.profiles.names, state="readonly", width=18)
        self.cmb_profile.grid(row=0, column=1)
        self.cmb_profile.bind("<<ComboboxSelected>>", self._on_profile_change)
        ttk.Button(prof, text="保存", width=6, command=self.on_save_profile).grid(row=0, column=2, padx=4)
        ttk.Button(prof, text="另存为", width=8, command=self.on_new_profile).grid(row=0, column=3, padx=4)
        ttk.Button(prof, text="删除", width=6, command=self.on_delete_profile).grid(row=0, column=4, padx=4)

        nb = ttk.Notebook(outer)
        nb.grid(row=1, column=0, sticky="nsew")
        self.nb = nb

        # --- 序列页 ---
        page1 = ttk.Frame(nb, padding=10)
        nb.add(page1, text="  序列  ")
        ttk.Label(page1, text="按键序列").grid(row=0, column=0, sticky="w", **pad)
        self.var_pat = tk.StringVar(value="123321")
        ttk.Entry(page1, textvariable=self.var_pat, width=40,
                  font=("Consolas", 12)).grid(row=0, column=1, columnspan=3, sticky="we", **pad)
        self.var_pat.trace_add("write", self._on_pat)

        ttk.Label(page1, text="频率").grid(row=1, column=0, sticky="w", **pad)
        self.var_hz = tk.StringVar(value="6")
        ttk.Entry(page1, textvariable=self.var_hz, width=8).grid(row=1, column=1, sticky="w", **pad)
        ttk.Label(page1, text="次/秒").grid(row=1, column=2, sticky="w")
        self.var_hz.trace_add("write", self._on_num)

        ttk.Label(page1, text="轮间隔").grid(row=2, column=0, sticky="w", **pad)
        self.var_gap = tk.StringVar(value="1")
        ttk.Entry(page1, textvariable=self.var_gap, width=8).grid(row=2, column=1, sticky="w", **pad)
        ttk.Label(page1, text="秒").grid(row=2, column=2, sticky="w")
        self.var_gap.trace_add("write", self._on_num)

        # --- 时间轴页 ---
        page2 = ttk.Frame(nb, padding=10)
        nb.add(page2, text="  时间轴  ")
        self.var_tl = tk.BooleanVar(value=False)
        ttk.Checkbutton(page2, text="启用时间轴（忽略上面的频率，按每步间隔执行）",
                        variable=self.var_tl, command=self._on_timeline_toggle).grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(page2, text="每行一步：键 [毫秒]，例如", foreground="#666").grid(
            row=1, column=0, sticky="w", pady=(8, 2))
        ttk.Label(page2, text="1 200      → 按 1，等 200ms\n2:150      → 按 2，等 150ms\n3          → 按 3，用默认间隔",
                  font=("Consolas", 9), foreground="#666", justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w")
        self.txt_tl = tk.Text(page2, width=46, height=8, font=("Consolas", 11))
        self.txt_tl.grid(row=3, column=0, columnspan=2, sticky="we", pady=(6, 0))
        self.txt_tl.bind("<KeyRelease>", lambda e: self._on_timeline_edit())

        # --- 坐标页 ---
        page3 = ttk.Frame(nb, padding=10)
        nb.add(page3, text="  坐标  ")
        ttk.Label(page3, text="键").grid(row=0, column=0, sticky="w")
        ttk.Combobox(page3, textvariable=self.cal_key, values=sorted(VK),
                     width=6, state="readonly").grid(row=0, column=1, padx=6)
        ttk.Button(page3, text="3 秒计时校准", command=self.on_cal).grid(row=0, column=2, padx=6)
        self.lbl_cal = ttk.Label(page3, text="", foreground="#555")
        self.lbl_cal.grid(row=0, column=3, sticky="w")
        self.lbl_coords = ttk.Label(page3, text="", font=("Consolas", 9),
                                    wraplength=430, justify="left")
        self.lbl_coords.grid(row=1, column=0, columnspan=4, sticky="w", pady=(10, 0))
        ttk.Label(page3, text="校准需先打开模拟器窗口；完成后坐标存入 tap_coords.json。",
                  foreground="#888").grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))

        # --- 设置页 ---
        page4 = ttk.Frame(nb, padding=10)
        nb.add(page4, text="  设置  ")
        ttk.Label(page4, text="全局热键（唤起 / 隐藏窗口）",
                  font=("Microsoft YaHei UI", 10)).grid(row=0, column=0, sticky="w")
        self.var_hotkey = tk.StringVar(value=HOTKEY_LABEL)
        cmb_hk = ttk.Combobox(page4, textvariable=self.var_hotkey, values=list(HOTKEYS),
                              state="readonly", width=16)
        cmb_hk.grid(row=0, column=1, sticky="w", padx=8)
        cmb_hk.bind("<<ComboboxSelected>>", lambda e: self._register_hotkey())
        self.lbl_hotkey = ttk.Label(page4, text="", foreground="#888")
        self.lbl_hotkey.grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 12))

        ttk.Label(page4, text="MuMu 状态").grid(row=2, column=0, sticky="w")
        self.lbl_mumu = ttk.Label(page4, text="检测中…", foreground="#888")
        self.lbl_mumu.grid(row=2, column=1, sticky="w", padx=8)
        ttk.Button(page4, text="重新检测", command=self.on_detect).grid(row=3, column=0, sticky="w", pady=4)
        ttk.Button(page4, text="启动 MuMu", command=self.on_launch_mumu).grid(row=3, column=1, sticky="w", padx=8)
        ttk.Button(page4, text="定位 MuMu…", command=self.on_locate_mumu).grid(row=3, column=2, sticky="w")

        # --- 关于页 ---
        page5 = ttk.Frame(nb, padding=12)
        nb.add(page5, text="  关于  ")
        ttk.Label(page5, text="模拟器连点器",
                  font=("Microsoft YaHei UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(page5, text=f"版本 {APP_VERSION}", foreground="#666").grid(
            row=1, column=0, sticky="w", pady=(0, 12))

        ttk.Label(page5, text="许可证").grid(row=2, column=0, sticky="w")
        ttk.Label(page5, text="GNU General Public License v3.0 (GPL-3.0-only)",
                  font=("Consolas", 9)).grid(row=2, column=1, sticky="w", padx=10)
        ttk.Label(page5, text="版权").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Label(page5, text="Copyright (C) 2026 Azcfh",
                  font=("Consolas", 9)).grid(row=3, column=1, sticky="w", padx=10)

        ttk.Label(page5, text="项目地址").grid(row=4, column=0, sticky="w", pady=4)
        link = ttk.Label(page5, text=REPO_URL, foreground="#0a66c2", cursor="hand2",
                         font=("Consolas", 9))
        link.grid(row=4, column=1, sticky="w", padx=10)
        link.bind("<Button-1>", lambda e: webbrowser.open(REPO_URL))

        ttk.Separator(page5, orient="horizontal").grid(
            row=5, column=0, columnspan=2, sticky="we", pady=12)
        ttk.Label(page5, text="构建标记", foreground="#888").grid(row=6, column=0, sticky="w")
        tag = tk.Entry(page5, width=40, font=("Consolas", 9), relief="flat",
                       readonlybackground="#f4f4f4")
        tag.insert(0, BUILD_TAG)
        tag.configure(state="readonly")
        tag.grid(row=6, column=1, sticky="w", padx=10)
        ttk.Label(page5, text="本软件以 GPL-3.0 发布：可自由使用、修改、分发，"
                             "但修改后分发必须以相同许可证开源，并保留版权声明。",
                  foreground="#666", justify="left").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(12, 0))

        # --- 点击方式 ---
        box = ttk.LabelFrame(outer, text="点击方式", padding=6)
        box.grid(row=2, column=0, sticky="we", pady=(8, 4))
        self.var_mode = tk.StringVar(value="adb")
        ttk.Radiobutton(box, text="后台点击 (adb，不抢焦点)", value="adb",
                        variable=self.var_mode, command=self._on_mode).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(box, text="真实按键 (需要前台)", value="key",
                        variable=self.var_mode, command=self._on_mode).grid(row=0, column=1, sticky="w", padx=14)

        # --- 按钮 ---
        btns = ttk.Frame(outer)
        btns.grid(row=3, column=0, sticky="we", pady=4)
        self.btn_start = ttk.Button(btns, text="▶ 开始", command=self.on_start)
        self.btn_start.grid(row=0, column=0, padx=(0, 6))
        self.btn_stop = ttk.Button(btns, text="■ 停止", command=self.on_stop, state="disabled")
        self.btn_stop.grid(row=0, column=1, padx=6)
        ttk.Button(btns, text="测试一次", command=self.on_test).grid(row=0, column=2, padx=6)

        # --- 状态 ---
        stat = ttk.LabelFrame(outer, text="状态", padding=6)
        stat.grid(row=4, column=0, sticky="we", pady=4)
        self.lbl_state = ttk.Label(stat, text="已停止", font=("Microsoft YaHei UI", 10, "bold"))
        self.lbl_state.grid(row=0, column=0, sticky="w")
        self.lbl_count = ttk.Label(stat, text="轮数 0   点击 0   0.0 次/秒", font=("Consolas", 10))
        self.lbl_count.grid(row=0, column=1, sticky="e", padx=20)

        # --- 日志 ---
        logf = ttk.LabelFrame(outer, text="日志", padding=4)
        logf.grid(row=5, column=0, sticky="nsew", pady=(4, 0))
        self.txt = tk.Text(logf, height=6, width=64, font=("Consolas", 9), state="disabled")
        self.txt.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(logf, command=self.txt.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.txt.configure(yscrollcommand=sb.set)

    # ---------------- 事件 ----------------
    def _on_pat(self, *_):
        self.eng.pattern = normalize(self.var_pat.get())

    def _on_num(self, *_):
        try:
            self.eng.hz = max(0.1, min(60.0, float(self.var_hz.get() or 0)))
        except ValueError:
            pass
        try:
            self.eng.gap = max(0.0, float(self.var_gap.get() or 0))
        except ValueError:
            pass

    def _on_mode(self):
        self.eng.mode = self.var_mode.get()
        self.log(f"模式: {self.eng.mode}" + ("（后台）" if self.eng.mode == "adb" else "（前台按键）"))

    def _on_timeline_toggle(self):
        self.eng.use_timeline = self.var_tl.get()
        self._on_timeline_edit()
        self.log(f"时间轴: {'启用' if self.eng.use_timeline else '关闭'}")

    def _on_timeline_edit(self):
        default_ms = int(1000 / max(0.1, self.eng.hz))
        self.eng.timeline = parse_timeline(self.txt_tl.get("1.0", "end"), default_ms)

    # ---------------- 方案 ----------------
    def _collect_config(self):
        return {
            "pattern": self.var_pat.get(),
            "hz": self.var_hz.get(),
            "gap": self.var_gap.get(),
            "mode": self.var_mode.get(),
            "use_timeline": self.var_tl.get(),
            "timeline": self.txt_tl.get("1.0", "end").rstrip("\n"),
        }

    def _load_profile(self, name):
        cfg = self.profiles.get(name)
        self.profiles.set_current(name)
        self.var_profile.set(name)
        self.cmb_profile.configure(values=self.profiles.names)
        self.var_pat.set(cfg.get("pattern", "123321"))
        self.var_hz.set(str(cfg.get("hz", 6)))
        self.var_gap.set(str(cfg.get("gap", 1)))
        self.var_mode.set(cfg.get("mode", "adb"))
        self.var_tl.set(bool(cfg.get("use_timeline", False)))
        self.txt_tl.delete("1.0", "end")
        self.txt_tl.insert("1.0", cfg.get("timeline", "1 200\n2 200\n3 200"))
        self._on_pat()
        self._on_num()
        self._on_mode()
        self.eng.use_timeline = self.var_tl.get()
        self._on_timeline_edit()
        self.log(f"载入方案: {name}")

    def _on_profile_change(self, *_):
        name = self.var_profile.get()
        if name and name != self.profiles.current:
            self._load_profile(name)

    def on_save_profile(self):
        name = self.profiles.current
        self.profiles.put(name, self._collect_config())
        self.cmb_profile.configure(values=self.profiles.names)
        self.log(f"方案已保存: {name}")

    def on_new_profile(self):
        from tkinter import simpledialog
        name = simpledialog.askstring("另存为", "方案名称：", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        self.profiles.put(name, self._collect_config())
        self._load_profile(name)
        self.log(f"新建方案: {name}")

    def on_delete_profile(self):
        name = self.profiles.current
        if len(self.profiles.names) <= 1:
            messagebox.showinfo("删除方案", "至少要保留一个方案")
            return
        if not messagebox.askyesno("删除方案", f"确定删除方案「{name}」？"):
            return
        self.profiles.delete(name)
        self._load_profile(self.profiles.current)
        self.log(f"已删除方案: {name}")

    # ---------------- 热键 ----------------
    def _start_hotkey(self):
        self._register_hotkey()

    def _register_hotkey(self):
        """按当前选择注册；失败则依次尝试其它组合。"""
        if self.hotkey:
            try:
                self.hotkey.stop()
            except Exception:
                pass
            self.hotkey = None
        preferred = self.var_hotkey.get() or HOTKEY_LABEL
        order = [preferred] + [k for k in HOTKEYS if k != preferred]
        for name in order:
            mods, vk = HOTKEYS[name]
            hk = hotkey.GlobalHotkey(lambda: self.events.put("toggle"), vk=vk, mods=mods)
            hk.start()
            time.sleep(0.12)
            if hk.ok:
                self.hotkey = hk
                self.var_hotkey.set(name)
                self.lbl_hotkey.configure(text=f"热键已注册：{name}", foreground="#1a7f37")
                self.log(f"热键: {name}")
                return
            hk.stop()
        self.lbl_hotkey.configure(text="热键全部被占用，可换一组试试", foreground="#c00")

    # ---------------- 操作 ----------------
    def on_start(self):
        self._on_pat()
        self._on_num()
        self._on_timeline_edit()

        if self.eng.running:
            self.log("[更新] 参数已即时生效")
            self.on_save_profile()
            return

        if self.var_tl.get() and not self.eng.timeline:
            messagebox.showwarning("时间轴", "时间轴内容为空或格式不对")
            return
        if not self.var_tl.get() and not self.eng.pattern:
            messagebox.showwarning("序列", "序列为空")
            return

        if not self.eng.running_instances():
            if messagebox.askyesno("MuMu 未启动",
                                   "没有检测到正在运行的 MuMu 实例。" + chr(10) + "是否现在启动模拟器？"):
                self._launch_and_wait(start_after=True)
            return

        self._do_start()

    def _do_start(self):
        self.eng.detect()
        self.eng.start()
        self.btn_start.configure(text="▶ 应用修改", state="normal")
        self.btn_stop.configure(state="normal")
        self.on_save_profile()

    def _launch_and_wait(self, start_after=False, left=25):
        """拉起 MuMu 并轮询等待实例就绪（每 2 秒一次，最多约 50 秒）。"""
        if left == 25:
            if not self.eng.launch_mumu():
                self.lbl_mumu.configure(text="启动失败", foreground="#c00")
                return
        if self.eng.running_instances():
            self.lbl_mumu.configure(text="运行中", foreground="#1a7f37")
            self.log("MuMu 已就绪")
            if start_after:
                self._do_start()
            return
        if left <= 0:
            self.lbl_mumu.configure(text="等待超时", foreground="#c00")
            self.log("!! 等待 MuMu 超时，可稍后手动点开始")
            return
        self.lbl_mumu.configure(text=f"启动中，等待就绪… ({left})", foreground="#b60")
        self.root.after(2000, self._launch_and_wait, start_after, left - 1)

    def on_stop(self):
        self.eng.stop()
        self.btn_start.configure(text="▶ 开始")
        self.btn_stop.configure(state="disabled")

    def on_test(self):
        self._on_pat()
        self._on_timeline_edit()
        ch = self.eng.timeline[0][0] if (self.var_tl.get() and self.eng.timeline) else (
            self.eng.pattern[0] if self.eng.pattern else "1")
        ok = self.eng.press(ch)
        self.log(f"测试 {ch} -> {'ok' if ok else '失败'}")

    def on_detect(self):
        ok = self.eng.detect()
        self.eng.load_coords()
        self._refresh_coords()
        self.lbl_mumu.configure(text="运行中" if ok else "未检测到运行中的实例",
                                foreground="#1a7f37" if ok else "#c00")

    def on_locate_mumu(self):
        """手动指定 MuMuManager.exe，适配非常规安装目录。"""
        from tkinter import filedialog
        p = filedialog.askopenfilename(
            title="选择 MuMuManager.exe（MuMu 安装目录下 nx_main 内）",
            filetypes=[("MuMuManager", "MuMuManager.exe"), ("可执行文件", "*.exe")])
        if not p:
            return
        if os.path.basename(p).lower() != "mumumanager.exe":
            messagebox.showwarning("定位 MuMu", "请选择名为 MuMuManager.exe 的文件")
            return
        if not save_local_cfg({"mumu_manager": p}):
            messagebox.showerror("定位 MuMu", "写入 mumu_local.json 失败，请检查目录权限")
            return
        importlib.reload(mumu_common)
        global MUMU_MANAGER, ADB
        MUMU_MANAGER = mumu_common.MUMU_MANAGER
        ADB = mumu_common.ADB
        self.log(f"已定位 MuMu：{p}")
        self.on_detect()
        self.eng.load_coords()
        self._refresh_coords()

    def on_launch_mumu(self):
        self._launch_and_wait(start_after=False)

    def on_cal(self):
        rect = self.eng.window_rect()
        if not rect:
            self.log("!! 找不到模拟器窗口，先打开它")
            return
        self.countdown = 3
        self.lbl_cal.configure(text="3 秒内把鼠标移到目标位置…")
        self._cal_rect = rect
        self._cal_tick()

    def _cal_tick(self):
        if self.countdown > 0:
            self.lbl_cal.configure(text=f"{self.countdown} 秒内把鼠标移到目标位置…")
            self.countdown -= 1
            self.root.after(1000, self._cal_tick)
            return
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        x0, y0, w, h = self._cal_rect
        fx, fy = (pt.x - x0) / w, (pt.y - y0) / h
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            self.lbl_cal.configure(text="鼠标不在模拟器窗口内，已取消")
            return
        key = self.cal_key.get()
        xy = (int(fx * SCREEN[0]), int(fy * SCREEN[1]))
        self.eng.save_coord(key, xy)
        self.lbl_cal.configure(text=f"{key} → {xy}")
        self.log(f"校准 {key} = {xy}")
        self._refresh_coords()

    def _refresh_coords(self):
        if not self.eng.coords:
            self.lbl_coords.configure(text="(没有坐标，先校准)")
            return
        self.lbl_coords.configure(
            text="  ".join(f"{k}=({x},{y})" for k, (x, y) in sorted(self.eng.coords.items())))

    # ---------------- 窗口 ----------------
    def on_close(self):
        self.quit_all()

    def quit_all(self):
        self.eng.stop()
        self.save_settings()
        self.profiles.save()
        if self.hotkey:
            self.hotkey.stop()
        self.root.destroy()

    # ---------------- 循环 ----------------
    def log(self, msg):
        self.q.put(msg)

    def _drain(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                break
            self.txt.configure(state="normal")
            self.txt.insert("end", msg + "\n")
            self.txt.see("end")
            self.txt.configure(state="disabled")

    def _tick(self):
        self._drain()
        # 热键事件
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                break
            if ev == "toggle":
                self.toggle_window()

        st = "运行中" if self.eng.running else "已停止"
        self.lbl_state.configure(text=st, foreground="#1a7f37" if self.eng.running else "#a00")
        self.lbl_count.configure(
            text=f"轮数 {self.eng.rounds}   点击 {self.eng.sent}   {self.eng.rate():.1f} 次/秒")
        self.root.after(200, self._tick)

    def toggle_window(self):
        try:
            if self.root.state() == "withdrawn" or not self.root.winfo_viewable():
                self.show_window()
            else:
                self.hide_to_tray()
        except Exception:
            pass

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_to_tray(self):
        self.save_settings()
        self.root.withdraw()

    # ---------------- 持久化 ----------------
    def _load_settings(self):
        try:
            d = json.load(open(SETTINGS_FILE, encoding="utf-8"))
            if d.get("hotkey") in HOTKEYS:
                self.var_hotkey.set(d["hotkey"])
        except Exception:
            pass

    def save_settings(self):
        try:
            data = {"config": self._collect_config(), "hotkey": self.var_hotkey.get()}
            json.dump(data, open(SETTINGS_FILE, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
        except Exception:
            pass


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
