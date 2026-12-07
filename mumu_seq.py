# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""Pattern key/tap driver for MuMu.

Default mode is 'adb': taps go straight into the emulator, so the MuMu window
never needs focus, never comes to the front, and can even stay minimised while
you do other things. Coordinates are read from the app's own 键鼠 mapping, so
1/2/3 land where you configured them.

Interactive:
    python mumu_seq.py
      123321            <- loops this pattern immediately
      :hz 8             <- 8 taps per second
      :mode key         <- fall back to real keystrokes (needs focus)

One-shot:
    python mumu_seq.py --seq 222331231 --hz 6 --round 1
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import threading
import time

from mumu_common import MUMU_MANAGER, ADB, adb_port

PKG = "com.baitian.alx.alxsy.bt"
SCREEN = (1920, 1080)          # landscape game surface

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

KEYS = {
    "1": (0x31, 0x02), "2": (0x32, 0x03), "3": (0x33, 0x04),
    "4": (0x34, 0x05), "5": (0x35, 0x06), "6": (0x36, 0x07),
    "7": (0x37, 0x08), "8": (0x38, 0x09), "9": (0x39, 0x0A),
    "0": (0x30, 0x0B),
    "q": (0x51, 0x10), "e": (0x45, 0x12), "r": (0x52, 0x13),
    "f": (0x46, 0x21), "g": (0x47, 0x22), "space": (0x20, 0x39),
}
SPACE_ALIAS = {" ": "space", "_": "space"}

EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
COORDS_OVERRIDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tap_coords.json")

S = {
    "hwnd": None,
    "title": None,
    "serial": None,
    "pattern": "123321",
    "hz": 6.0,
    "round_gap": 1.0,
    "mode": "adb",
    "running": False,
    "stop": threading.Event(),
    "thread": None,
    "lock": threading.Lock(),
    "sent": 0,
    "started": 0.0,
    "max_rounds": 0,
    "rounds_done": 0,
    "coords": {},
}


# ---------------------------------------------------------------- target
def instances():
    out = subprocess.run([MUMU_MANAGER, "info", "-v", "all"],
                         capture_output=True, text=True, encoding="utf-8", errors="ignore")
    try:
        data = json.loads(out.stdout)
    except Exception:
        return []
    return sorted((int(v.get("index", k)), v.get("name", ""))
                  for k, v in data.items() if v.get("is_process_started"))


def find_window(prefix):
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


def detect_target():
    insts = instances()
    if not insts:
        print("!! 没有正在运行的实例")
        return False
    idx, name = insts[0]
    S["serial"] = f"127.0.0.1:{adb_port(idx)}"
    subprocess.run([ADB, "connect", S["serial"]], capture_output=True)
    hits = find_window(name or "MuMu安卓设备")
    if hits:
        S["hwnd"], S["title"] = hits[0]
    print(f"实例 {idx}  adb={S['serial']}  窗口={'有' if hits else '已最小化/托盘（adb 模式照常可用）'}")
    load_coords()
    return True


# ---------------------------------------------------------------- coords
def load_coords():
    """Key -> (x, y) taken from the app's key mapping, plus local overrides."""
    coords, scheme = {}, "?"
    base = os.path.join(os.environ.get("APPDATA", ""), "Netease", "MuMuPlayer", "data", "keymapConfig")
    try:
        meta = json.load(open(os.path.join(base, PKG + ".json"), encoding="utf-8"))
        cur = meta.get("Current") or {}
        scheme = list(cur)[0]
        path = cur[scheme]["path"]
        data = json.load(open(path, encoding="utf-8"))
        for m in data.get("keymaps", []):
            txt = (m.get("key") or {}).get("text", "").strip().lower()
            rp = (m.get("icon") or {}).get("rel_position") or {}
            if not txt or "rel_x" not in rp:
                continue
            if txt not in KEYS:
                continue
            coords[txt] = (int(rp["rel_x"] * SCREEN[0]), int(rp["rel_y"] * SCREEN[1]))
    except Exception as e:
        print(f"!! 读取键鼠映射失败: {e}")

    if os.path.exists(COORDS_OVERRIDE):
        try:
            ov = json.load(open(COORDS_OVERRIDE, encoding="utf-8"))
            coords.update({k: tuple(v) for k, v in ov.items()})
        except Exception:
            pass

    S["coords"] = coords
    if coords:
        print(f"映射方案 {scheme}  坐标: " + "  ".join(f"{k}=({x},{y})" for k, (x, y) in sorted(coords.items())))
    else:
        print("!! 没有坐标，先用 :mode key 跑，或者 :cal 1 校准")
    return coords


def save_override(key, xy):
    ov = {}
    if os.path.exists(COORDS_OVERRIDE):
        try:
            ov = json.load(open(COORDS_OVERRIDE, encoding="utf-8"))
        except Exception:
            ov = {}
    ov[key] = list(xy)
    json.dump(ov, open(COORDS_OVERRIDE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    S["coords"][key] = xy


# ---------------------------------------------------------------- input
def adb_tap(x, y):
    for attempt in (0, 1):
        p = subprocess.run([ADB, "-s", S["serial"], "shell",
                            f"input touchscreen tap {int(x)} {int(y)}"],
                           capture_output=True, text=True, timeout=15)
        err = (p.stderr or "") + (p.stdout or "")
        if "not found" in err or "error" in err.lower():
            subprocess.run([ADB, "connect", S["serial"]], capture_output=True)
            continue
        return True
    return False


def send_key(ch):
    vk, sc = KEYS[ch]
    user32.keybd_event(vk, sc, 0, 0)
    user32.keybd_event(vk, sc, 2, 0)


def press_key(ch):
    if not S["hwnd"]:
        hits = find_window(S["title"] or "MuMu安卓设备")
        if not hits:
            return False
        S["hwnd"] = hits[0][0]
    prev = user32.GetForegroundWindow()
    if prev != S["hwnd"]:
        user32.ShowWindow(S["hwnd"], 9)
        user32.SetForegroundWindow(S["hwnd"])
        time.sleep(0.05)
    send_key(ch)
    if prev and prev != S["hwnd"]:
        user32.SetForegroundWindow(prev)
    return True


def press(ch):
    with S["lock"]:
        if S["mode"] == "adb":
            xy = S["coords"].get(ch)
            if xy:
                ok = adb_tap(*xy)
                if ok:
                    S["sent"] += 1
                return ok
        ok = press_key(ch)
        if ok:
            S["sent"] += 1
        return ok


def normalize(raw):
    out = []
    for ch in raw.strip().lower():
        if ch in KEYS:
            out.append(ch)
        elif ch in SPACE_ALIAS:
            out.append(SPACE_ALIAS[ch])
    return "".join(out)


# ---------------------------------------------------------------- worker
def worker():
    stop = S["stop"]
    S["started"] = time.time()
    S["sent"] = 0
    S["rounds_done"] = 0
    paused = 0.0
    idx = 0
    last_pat = None
    while not stop.is_set():
        pat = S["pattern"]
        if pat != last_pat:
            idx, last_pat = 0, pat
            if not pat:
                stop.wait(0.2)
                continue
        ch = pat[idx % len(pat)]
        t0 = time.time()
        press(ch)
        idx += 1
        if idx % len(pat) == 0:
            S["rounds_done"] += 1
            if S["max_rounds"] and S["rounds_done"] >= S["max_rounds"]:
                break
            t1 = time.time()
            stop.wait(S["round_gap"])
            paused += time.time() - t1
            continue
        interval = 1.0 / S["hz"] if S["hz"] > 0 else 0.0
        remain = interval - (time.time() - t0)
        if remain > 0:
            stop.wait(remain)
    S["running"] = False
    el = time.time() - S["started"]
    active = max(0.001, el - paused)
    print(f"\n[停止] 轮数 {S['rounds_done']}  点击 {S['sent']}  "
          f"按压期 {S['sent'] / active:.1f} 次/秒  (含间隔 {S['sent'] / el:.1f}/s)", flush=True)


def start(pattern=None, hz=None, gap=None, rounds=0):
    if not S["running"]:
        if pattern is not None:
            S["pattern"] = pattern
        if hz is not None:
            S["hz"] = hz
        if gap is not None:
            S["round_gap"] = gap
        if not S["pattern"]:
            print("!! 序列为空")
            return
        if not S["serial"] and not detect_target():
            return
        S["max_rounds"] = rounds
        S["stop"] = threading.Event()
        S["running"] = True
        S["thread"] = threading.Thread(target=worker, daemon=True)
        S["thread"].start()
        print(f"[开始] {S['pattern']}  {S['hz']} 次/秒  轮间隔 {S['round_gap']}s  模式={S['mode']}"
              f"{'  无限' if not rounds else f'  {rounds} 轮'}", flush=True)
    else:
        if pattern is not None:
            S["pattern"] = pattern
        if hz is not None:
            S["hz"] = hz
        if gap is not None:
            S["round_gap"] = gap
        print(f"[更新] {S['pattern']}  {S['hz']} 次/秒  轮间隔 {S['round_gap']}s  (立即生效)", flush=True)


def stop_run():
    if S["thread"] and S["thread"].is_alive():
        S["stop"].set()
        S["thread"].join(timeout=3)
    S["thread"] = None
    S["running"] = False


# ---------------------------------------------------------------- repl
HELP = """
输入一串按键直接回车 = 立即开始循环，例:
  123321 / 1212331 / 111 / 222331231

默认走 adb 模式：直接点进模拟器，不抢焦点、窗口可以最小化。

命令:
  :hz 8            每秒 8 次
  :round 1.5       每轮之间停 1.5 秒
  :pat 123321      只换序列（马上生效）
  :mode adb|key    切换点击方式（adb=后台 / key=真实按键，需要前台）
  :cal 1           校准单键：鼠标悬停到目标位置后回车
  :tap 960,540     手动点一下，验证坐标
  :coords          看当前坐标表
  :go / :stop      开始 / 停止
  :show            设置与进度
  :target          重新识别实例
  :quit
""".strip()


def show():
    st = "运行中" if S["running"] else "已停止"
    extra = ""
    if S["running"] and S["sent"]:
        el = max(0.001, time.time() - S["started"])
        extra = f"  已点 {S['sent']}  ({S['sent'] / el:.1f}/s)"
    print(f"序列={S['pattern']}  hz={S['hz']}  轮间隔={S['round_gap']}s  "
          f"模式={S['mode']}  状态={st}  完成 {S['rounds_done']} 轮{extra}")


def calibrate(key):
    if key not in KEYS:
        print(f"不支持的键: {key}")
        return
    if not S["hwnd"]:
        hits = find_window(S["title"] or "MuMu安卓设备")
        if not hits:
            print("窗口不可见，先打开模拟器窗口才能校准")
            return
        S["hwnd"] = hits[0][0]
    r = wt.RECT()
    user32.GetWindowRect(S["hwnd"], ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    print("把鼠标移到模拟器画面里要点击的位置，然后回车…")
    input()
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    fx = (pt.x - r.left) / w
    fy = (pt.y - r.top) / h
    if not (0 <= fx <= 1 and 0 <= fy <= 1):
        print("鼠标不在模拟器窗口内，取消")
        return
    xy = (int(fx * SCREEN[0]), int(fy * SCREEN[1]))
    save_override(key, xy)
    print(f"{key} -> {xy}  已保存到 tap_coords.json")


def handle(line):
    if not line:
        return
    if not line.startswith(":"):
        pat = normalize(line)
        if not pat:
            print("!! 这串里没有可用的键")
            return
        start(pattern=pat)
        return

    parts = line[1:].split()
    if not parts:
        return
    cmd, rest = parts[0].lower(), parts[1:]

    if cmd in ("q", "quit", "exit"):
        stop_run()
        print("bye")
        sys.exit(0)
    elif cmd in ("h", "help", "?"):
        print(HELP)
    elif cmd == "hz":
        try:
            S["hz"] = max(0.1, min(60.0, float(rest[0])))
            print(f"频率: {S['hz']} 次/秒")
            if S["running"]:
                start()
        except (IndexError, ValueError):
            print("用法: :hz 8")
    elif cmd == "round":
        try:
            S["round_gap"] = max(0.0, float(rest[0]))
            print(f"轮间隔: {S['round_gap']}s")
            if S["running"]:
                start()
        except (IndexError, ValueError):
            print("用法: :round 1.5")
    elif cmd == "pat":
        pat = normalize("".join(rest))
        if pat:
            S["pattern"] = pat
            print(f"序列: {pat}")
    elif cmd == "mode":
        m = rest[0].lower() if rest else ""
        if m in ("adb", "key"):
            S["mode"] = m
            print(f"模式: {m}" + ("（后台，不抢焦点）" if m == "adb" else "（真实按键，窗口需在前台）"))
        else:
            print("用法: :mode adb  或  :mode key")
    elif cmd == "cal":
        calibrate(rest[0].lower() if rest else "")
    elif cmd == "tap":
        try:
            x, y = (int(v) for v in rest[0].replace("，", ",").split(","))
            print(f"tap ({x},{y}) -> {'ok' if adb_tap(x, y) else '失败'}")
        except Exception:
            print("用法: :tap 960,540")
    elif cmd == "coords":
        print("  ".join(f"{k}=({x},{y})" for k, (x, y) in sorted(S["coords"].items())) or "(空)")
    elif cmd == "go":
        start()
    elif cmd == "stop":
        stop_run()
        print("已停止")
    elif cmd == "show":
        show()
    elif cmd == "target":
        detect_target()
    else:
        print(f"未知命令 :{cmd}  （:help）")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seq")
    ap.add_argument("--hz", type=float, default=6.0)
    ap.add_argument("--round", dest="gap", type=float, default=1.0)
    ap.add_argument("--rounds", type=int, default=0)
    ap.add_argument("--mode", choices=("adb", "key"), default="adb")
    args = ap.parse_args()

    print("=== MuMu 序列点击器 ===")
    S["mode"] = args.mode
    if not detect_target():
        return 1

    if args.seq:
        pat = normalize(args.seq)
        S.update(hz=args.hz, round_gap=args.gap)
        start(pattern=pat, hz=args.hz, gap=args.gap, rounds=args.rounds)
        try:
            while S["running"]:
                time.sleep(0.3)
        except KeyboardInterrupt:
            stop_run()
        return 0

    print(HELP)
    print()
    try:
        while True:
            handle(input("> ").strip())
    except (EOFError, KeyboardInterrupt):
        stop_run()
        print("\nbye")


if __name__ == "__main__":
    sys.exit(main())
