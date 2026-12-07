"""MuMu 序列点击器 — 图形控制面板.

后台点击走 adb，不抢焦点、不弹窗口，模拟器可以丢在后台。
频率/序列运行中改也立即生效。
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import subprocess
import threading
import time

from mumu_common import MUMU_MANAGER, ADB, adb_port, data_dir
import tkinter as tk
from tkinter import ttk

PKG = "com.baitian.alx.alxsy.bt"
SCREEN = (1920, 1080)
HERE = os.path.dirname(os.path.abspath(__file__))
COORDS_FILE = os.path.join(data_dir(), "tap_coords.json")
SETTINGS_FILE = os.path.join(data_dir(), "gui_settings.json")

user32 = ctypes.WinDLL("user32", use_last_error=True)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

KEYS = {c: None for c in "1234567890"}
KEYS.update({c: None for c in "qerfg"})
KEYS["space"] = None

VK = {
    "1": (0x31, 0x02), "2": (0x32, 0x03), "3": (0x33, 0x04),
    "4": (0x34, 0x05), "5": (0x35, 0x06), "6": (0x36, 0x07),
    "7": (0x37, 0x08), "8": (0x38, 0x09), "9": (0x39, 0x0A),
    "0": (0x30, 0x0B), "q": (0x51, 0x10), "e": (0x45, 0x12),
    "r": (0x52, 0x13), "f": (0x46, 0x21), "g": (0x47, 0x22),
    "space": (0x20, 0x39),
}

EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def normalize(raw):
    out = []
    for ch in raw.lower():
        if ch in VK:
            out.append(ch)
        elif ch in (" ", "_"):
            out.append("space")
    return "".join(out)


class Engine:
    """Owns the worker thread; GUI only reads/writes plain attributes."""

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
        self._stop = threading.Event()
        self._thread = None
        self.started = 0.0
        self.paused = 0.0

    # ---------------- device ----------------
    def detect(self):
        if not MUMU_MANAGER:
            self.log("!! 没找到 MuMu，请设置 MUMU_MANAGER 或写 mumu_local.json")
            return False
        try:
            out = subprocess.run([MUMU_MANAGER, "info", "-v", "all"],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="ignore", timeout=25)
        except Exception as e:
            self.log(f"!! 调用 MuMuManager 失败: {e}")
            return False
        try:
            data = json.loads(out.stdout)
        except Exception:
            self.log("!! 读不到实例列表")
            return False
        insts = sorted((int(v.get("index", k)), v.get("name", ""))
                       for k, v in data.items() if v.get("is_process_started"))
        if not insts:
            self.log("!! 没有正在运行的实例")
            return False
        idx, name = insts[0]
        self.serial = f"127.0.0.1:{adb_port(idx)}"
        subprocess.run([ADB, "connect", self.serial], capture_output=True)
        hits = self._find_window(name or "MuMu安卓设备")
        if hits:
            self.hwnd, self.title = hits[0]
        self.log(f"实例 {idx}  adb={self.serial}  窗口={'已找到' if hits else '隐藏/托盘'}")
        return True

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

    # ---------------- coords ----------------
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

    # ---------------- input ----------------
    def tap(self, x, y):
        for _ in range(2):
            try:
                p = subprocess.run([ADB, "-s", self.serial, "shell",
                                    f"input touchscreen tap {int(x)} {int(y)}"],
                                   capture_output=True, text=True, timeout=15)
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
        if self.mode == "adb":
            xy = self.coords.get(ch)
            if xy and self.tap(*xy):
                self.sent += 1
                return True
        if self.key(ch):
            self.sent += 1
            return True
        return False

    # ---------------- loop ----------------
    def _worker(self):
        self.started = time.time()
        self.sent = 0
        self.rounds = 0
        self.paused = 0.0
        idx, last = 0, None
        while not self._stop.is_set():
            pat = self.pattern
            if pat != last:
                idx, last = 0, pat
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
        if self.running or not self.pattern:
            return
        self._stop = threading.Event()
        self.running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        self.log(f"[开始] {self.pattern}  {self.hz}次/秒  间隔{self.gap}s  模式={self.mode}")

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
        el = max(0.001, time.time() - self.started)
        return self.sent / el


class App:
    def __init__(self, root):
        self.root = root
        root.title("MuMu 序列点击器")
        root.resizable(False, False)
        root.attributes("-topmost", False)

        self.q = queue.Queue()
        self.eng = Engine(self.log)
        self.cal_key = tk.StringVar(value="1")
        self.countdown = 0

        self._build()
        self.eng.detect()
        self.eng.load_coords()
        self._load_settings()
        self._refresh_coords()
        self.root.after(200, self._tick)

    # ---------------- ui ----------------
    def _build(self):
        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(self.root, padding=10)
        frm.grid(row=0, column=0, sticky="nsew")

        self.var_pat = tk.StringVar(value="123321")
        self.var_hz = tk.StringVar(value="6")
        self.var_gap = tk.StringVar(value="1")
        self.var_mode = tk.StringVar(value="adb")

        ttk.Label(frm, text="序列").grid(row=0, column=0, sticky="w", **pad)
        e = ttk.Entry(frm, textvariable=self.var_pat, width=28, font=("Consolas", 12))
        e.grid(row=0, column=1, columnspan=2, sticky="we", **pad)
        self.var_pat.trace_add("write", self._on_pat)

        ttk.Label(frm, text="频率 (次/秒)").grid(row=1, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.var_hz, width=8).grid(row=1, column=1, sticky="w", **pad)
        ttk.Label(frm, text="轮间隔 (秒)").grid(row=1, column=2, sticky="e", **pad)
        ttk.Entry(frm, textvariable=self.var_gap, width=8).grid(row=1, column=3, sticky="w", **pad)
        self.var_hz.trace_add("write", self._on_num)
        self.var_gap.trace_add("write", self._on_num)

        box = ttk.LabelFrame(frm, text="点击方式", padding=6)
        box.grid(row=2, column=0, columnspan=4, sticky="we", padx=8, pady=6)
        ttk.Radiobutton(box, text="后台点击 (adb，不抢焦点)", value="adb",
                        variable=self.var_mode, command=self._on_mode).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(box, text="真实按键 (需要前台)", value="key",
                        variable=self.var_mode, command=self._on_mode).grid(row=0, column=1, sticky="w", padx=12)

        btns = ttk.Frame(frm)
        btns.grid(row=3, column=0, columnspan=4, sticky="we", padx=8, pady=2)
        self.btn_start = ttk.Button(btns, text="▶ 开始", command=self.on_start)
        self.btn_start.grid(row=0, column=0, padx=(0, 6))
        self.btn_stop = ttk.Button(btns, text="■ 停止", command=self.on_stop, state="disabled")
        self.btn_stop.grid(row=0, column=1, padx=6)
        ttk.Button(btns, text="测试一次", command=self.on_test).grid(row=0, column=2, padx=6)
        ttk.Button(btns, text="重新识别", command=self.on_detect).grid(row=0, column=3, padx=6)

        stat = ttk.LabelFrame(frm, text="状态", padding=6)
        stat.grid(row=4, column=0, columnspan=4, sticky="we", padx=8, pady=6)
        self.lbl_state = ttk.Label(stat, text="已停止", font=("Microsoft YaHei UI", 10, "bold"))
        self.lbl_state.grid(row=0, column=0, sticky="w")
        self.lbl_count = ttk.Label(stat, text="轮数 0   点击 0   0.0 次/秒", font=("Consolas", 10))
        self.lbl_count.grid(row=0, column=1, sticky="e", padx=20)

        cal = ttk.LabelFrame(frm, text="校准坐标（把映射点对准游戏按钮）", padding=6)
        cal.grid(row=5, column=0, columnspan=4, sticky="we", padx=8, pady=6)
        ttk.Label(cal, text="键").grid(row=0, column=0)
        ttk.Combobox(cal, textvariable=self.cal_key, values=sorted(V2 for V2 in VK),
                     width=5, state="readonly").grid(row=0, column=1, padx=6)
        ttk.Button(cal, text="3 秒计时校准", command=self.on_cal).grid(row=0, column=2, padx=6)
        self.lbl_cal = ttk.Label(cal, text="", foreground="#555")
        self.lbl_cal.grid(row=0, column=3, padx=8)
        self.lbl_coords = ttk.Label(cal, text="", font=("Consolas", 9), wraplength=520, justify="left")
        self.lbl_coords.grid(row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))

        logf = ttk.LabelFrame(frm, text="日志", padding=4)
        logf.grid(row=6, column=0, columnspan=4, sticky="nsew", padx=8, pady=(0, 4))
        self.txt = tk.Text(logf, height=7, width=72, font=("Consolas", 9), state="disabled")
        self.txt.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(logf, command=self.txt.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.txt.configure(yscrollcommand=sb.set)

    # ---------------- callbacks ----------------
    def _on_pat(self, *_):
        pat = normalize(self.var_pat.get())
        self.eng.pattern = pat
        if pat and pat != self.var_pat.get():
            self.lbl_cal.configure(text=f"归一化: {pat}")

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

    def on_start(self):
        self._on_pat()
        self._on_num()
        if not self.eng.pattern:
            self.log("!! 序列为空")
            return
        if self.eng.running:
            self.log(f"[更新] {self.eng.pattern} {self.eng.hz}次/秒 立即生效")
            return
        self.eng.start()
        self.btn_start.configure(text="▶ 应用修改", state="normal")
        self.btn_stop.configure(state="normal")

    def on_stop(self):
        self.eng.stop()
        self.btn_start.configure(text="▶ 开始")
        self.btn_stop.configure(state="disabled")

    def on_test(self):
        self._on_pat()
        ch = self.eng.pattern[0] if self.eng.pattern else "1"
        ok = self.eng.press(ch)
        self.log(f"测试 {ch} -> {'ok' if ok else '失败'}")

    def on_detect(self):
        self.eng.detect()
        self.eng.load_coords()
        self._refresh_coords()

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

    # ---------------- io ----------------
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
        st = "运行中" if self.eng.running else "已停止"
        self.lbl_state.configure(text=st, foreground="#1a7f37" if self.eng.running else "#a00")
        self.lbl_count.configure(
            text=f"轮数 {self.eng.rounds}   点击 {self.eng.sent}   {self.eng.rate():.1f} 次/秒")
        self.root.after(200, self._tick)

    def _load_settings(self):
        try:
            d = json.load(open(SETTINGS_FILE, encoding="utf-8"))
            self.var_pat.set(d.get("pattern", "123321"))
            self.var_hz.set(str(d.get("hz", 6)))
            self.var_gap.set(str(d.get("gap", 1)))
            self.var_mode.set(d.get("mode", "adb"))
            self._on_pat(); self._on_num(); self._on_mode()
        except Exception:
            pass

    def save_settings(self):
        try:
            json.dump({"pattern": self.var_pat.get(), "hz": self.var_hz.get(),
                       "gap": self.var_gap.get(), "mode": self.var_mode.get()},
                      open(SETTINGS_FILE, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass


def main():
    root = tk.Tk()
    app = App(root)

    def on_close():
        app.eng.stop()
        app.save_settings()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
