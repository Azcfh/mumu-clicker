# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""Interactive key driver for MuMu: press keys in the console, the emulator gets them.

Single keypress in this console is forwarded to the emulator immediately
(scancode based, so MuMu's 键鼠映射 picks it up). Commands start with ':'.

  :loop 1,2,3 2.0   start looping the sequence every 2s (interval optional)
  :stop             stop the loop
  :seq 1,2,3        set the loop sequence
  :interval 1.5     set the loop interval
  :target           re-detect the emulator window
  :help / :quit
"""
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import threading
import time

from mumu_common import MUMU_MANAGER, ADB, adb_port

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


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 24)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

state = {
    "hwnd": None,
    "title": None,
    "seq": ["1", "2", "3"],
    "interval": 2.0,
    "stop": threading.Event(),
    "thread": None,
    "lock": threading.Lock(),
    "console": kernel32.GetConsoleWindow(),
}


# ------------------------------------------------------------------ helpers
def instances():
    out = subprocess.run([MUMU_MANAGER, "info", "-v", "all"],
                         capture_output=True, text=True, encoding="utf-8", errors="ignore")
    try:
        data = json.loads(out.stdout)
    except Exception:
        return []
    res = []
    for key, val in data.items():
        if val.get("is_process_started"):
            res.append((int(val.get("index", key)), val.get("name", "")))
    return sorted(res)


def find_window(prefix):
    hits = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value.startswith(prefix):
            r = wt.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            if r.right - r.left > 200 and r.bottom - r.top > 200:
                hits.append((hwnd, buf.value))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return hits


def detect_target():
    insts = instances()
    if not insts:
        print("!! 没有正在运行的 MuMu 实例")
        return False
    idx, name = insts[0]
    hits = find_window(name or "MuMu安卓设备")
    if not hits:
        print(f"!! 找不到窗口 '{name}'（可能最小化到托盘了）")
        return False
    hwnd, title = hits[0]
    state["hwnd"], state["title"] = hwnd, title
    print(f"目标: {title}  (实例 {idx}, hwnd {hwnd})")
    return True


def send_key(ch):
    """MuMu drops SendInput-injected keys; keybd_event goes through its input hook."""
    vk, sc = KEYS[ch.lower()]
    user32.keybd_event(vk, sc, 0, 0)
    time.sleep(0.06)
    user32.keybd_event(vk, sc, 2, 0)
    time.sleep(0.04)


def press(ch, quiet=False):
    if ch.lower() not in KEYS:
        if not quiet:
            print(f"  [跳过] 不支持的键: {ch}")
        return False
    if not state["hwnd"]:
        if not detect_target():
            return False
    with state["lock"]:
        prev = user32.GetForegroundWindow()
        user32.ShowWindow(state["hwnd"], 9)
        user32.SetForegroundWindow(state["hwnd"])
        time.sleep(0.12)
        send_key(ch)
        time.sleep(0.05)
        if prev and prev != state["hwnd"]:
            try:
                user32.SetForegroundWindow(prev)
            except Exception:
                pass
    if not quiet:
        print(f"[{time.strftime('%H:%M:%S')}] -> {ch}", flush=True)
    return True


# ------------------------------------------------------------------ loop
def loop_worker(seq, interval):
    stop = state["stop"]
    while not stop.is_set():
        for ch in seq:
            if stop.is_set():
                return
            press(ch)
            if stop.wait(interval):
                return


def start_loop(seq=None, interval=None):
    stop_loop()
    if seq:
        state["seq"] = seq
    if interval is not None:
        state["interval"] = interval
    state["stop"] = threading.Event()
    t = threading.Thread(target=loop_worker, args=(state["seq"], state["interval"]), daemon=True)
    state["thread"] = t
    t.start()
    print(f"循环开始: {'->'.join(state['seq'])}，间隔 {state['interval']}s  (:stop 停止)")


def stop_loop():
    if state["thread"] and state["thread"].is_alive():
        state["stop"].set()
        state["thread"].join(timeout=3)
        print("循环已停止")
    state["thread"] = None


# ------------------------------------------------------------------ commands
HELP = """
直接按 1-9 / 0 / q / e / r / f / g / space = 立即发送该键
命令（以 : 开头，回车执行）:
  :loop [键,键..] [间隔]   开始循环，例 :loop 1,2,3 2.0
  :stop                    停止循环
  :seq 1,2,3               只改循环序列
  :interval 1.5            只改间隔
  :target                  重新识别窗口
  :keys                    列出可用键
  :help / :quit
""".strip()


def handle(line):
    parts = line[1:].strip().split()
    if not parts:
        return
    cmd, rest = parts[0].lower(), parts[1:]

    if cmd in ("q", "quit", "exit"):
        stop_loop()
        print("bye")
        sys.exit(0)
    elif cmd in ("h", "help", "?"):
        print(HELP)
    elif cmd == "stop":
        stop_loop()
    elif cmd == "keys":
        print("可用键: " + " ".join(KEYS))
    elif cmd == "target":
        detect_target()
    elif cmd == "seq":
        seq = [k.strip() for k in " ".join(rest).split(",") if k.strip()]
        if seq:
            state["seq"] = seq
            print(f"序列: {','.join(seq)}")
    elif cmd == "interval":
        try:
            state["interval"] = float(rest[0])
            print(f"间隔: {state['interval']}s")
        except (IndexError, ValueError):
            print("用法: :interval 1.5")
    elif cmd == "loop":
        seq, interval = None, None
        for tok in rest:
            if "," in tok or (len(tok) == 1 and tok.lower() in KEYS):
                seq = [k.strip() for k in tok.split(",") if k.strip()]
            else:
                try:
                    interval = float(tok)
                except ValueError:
                    pass
        start_loop(seq, interval)
    else:
        print(f"未知命令 :{cmd}   （:help 看帮助）")


def main():
    print("=== MuMu 键盘交互驱动 ===")
    if not detect_target():
        return 1
    print(HELP)
    print()

    # line mode when stdin is piped (testing / scripting)
    if not sys.stdin.isatty():
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            if line.startswith(":"):
                handle(line)
            else:
                for ch in line:
                    press(ch)
        return 0

    import msvcrt
    buf = ""
    while True:
        if msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch == ":":                      # command line mode
                sys.stdout.write(":")
                sys.stdout.flush()
                buf = input()
                handle(":" + buf)
            elif ch in ("\x00", "\xe0"):       # arrow/function keys: swallow 2nd byte
                msvcrt.getwch()
            elif ch in ("\r", "\n"):
                continue
            elif ch == "\x03":
                raise KeyboardInterrupt
            else:
                press(ch)
        else:
            time.sleep(0.02)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        stop_loop()
        print("\nstopped")
