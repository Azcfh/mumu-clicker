# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
2"""Press keyboard keys 1/2/3 in a loop for the MuMu emulator.

MuMu's 键鼠设置 maps keys to tap points; this script just sends real key
events to the focused emulator window, so whatever you bound in the mapper
fires. Keys are sent with scan codes (games and MuMu's input hook need those,
plain PostMessage usually does nothing).

Examples:
  python mumu_keys.py --list
  python mumu_keys.py                      # loop 1 -> 2 -> 3, 2s apart
  python mumu_keys.py --keys 1,2,3 --interval 1.5 --cycles 100
  python mumu_keys.py --keys 1 --interval 5 --cycles 0 --no-focus
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import time

from mumu_common import MUMU_MANAGER, ADB, adb_port

user32 = ctypes.WinDLL("user32", use_last_error=True)

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

# virtual-key + scan code for the keys we care about
KEYS = {
    "1": (0x31, 0x02),
    "2": (0x32, 0x03),
    "3": (0x33, 0x04),
    "4": (0x34, 0x05),
    "5": (0x35, 0x06),
    "6": (0x36, 0x07),
    "7": (0x37, 0x08),
    "8": (0x38, 0x09),
    "9": (0x39, 0x0A),
    "0": (0x30, 0x0B),
    "q": (0x51, 0x10),
    "e": (0x45, 0x12),
    "r": (0x52, 0x13),
    "f": (0x46, 0x21),
    "space": (0x20, 0x39),
}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 24)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def send_key(ch):
    """MuMu filters SendInput-injected keys but accepts keybd_event ones."""
    vk, sc = KEYS[ch.lower()]
    user32.keybd_event(vk, sc, 0, 0)
    time.sleep(0.06)
    user32.keybd_event(vk, sc, 2, 0)
    time.sleep(0.04)


def instances():
    out = subprocess.run([MUMU_MANAGER, "info", "-v", "all"],
                         capture_output=True, text=True, encoding="utf-8", errors="ignore")
    try:
        data = json.loads(out.stdout)
    except Exception:
        return []
    res = []
    for key, val in data.items():
        res.append({
            "index": int(val.get("index", key)),
            "name": val.get("name", ""),
            "running": bool(val.get("is_process_started")),
        })
    return sorted(res, key=lambda i: i["index"])


EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def find_window(title_prefix):
    hits = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value.startswith(title_prefix):
            r = wt.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            if r.right - r.left > 200 and r.bottom - r.top > 200:
                hits.append((hwnd, buf.value, (r.left, r.top, r.right - r.left, r.bottom - r.top)))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return hits


def focus(hwnd):
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keys", default="1,2,3")
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--cycles", type=int, default=0, help="0 = forever")
    ap.add_argument("--index", type=int, default=None, help="only drive this instance")
    ap.add_argument("--no-focus", action="store_true", help="don't touch window focus")
    args = ap.parse_args()

    insts = [i for i in instances() if i["running"]]
    if args.index is not None:
        insts = [i for i in insts if i["index"] == args.index]
    if not insts:
        print("no running instances")
        return 1

    target = insts[0]
    wins = find_window(target["name"] or "MuMu安卓设备")
    if not wins:
        print(f"window for '{target['name']}' not found (is it minimised to tray?)")
        return 1
    hwnd, title, rect = wins[0]

    if args.list:
        print(f"target: {title}  hwnd={hwnd}  rect={rect}  instance={target['index']}")
        return 0

    seq = [k.strip() for k in args.keys.split(",") if k.strip()]
    print(f"driving '{title}' with keys {'->'.join(seq)} every {args.interval}s "
          f"({'forever' if args.cycles == 0 else str(args.cycles) + ' cycles'})")
    print("Ctrl+C to stop\n")

    if not args.no_focus:
        focus(hwnd)

    cycle = 0
    try:
        while args.cycles == 0 or cycle < args.cycles:
            cycle += 1
            for k in seq:
                if not args.no_focus:
                    cur = user32.GetForegroundWindow()
                    if cur != hwnd:
                        focus(hwnd)
                send_key(k)
                print(f"[{time.strftime('%H:%M:%S')}] cycle {cycle} key {k}", flush=True)
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
