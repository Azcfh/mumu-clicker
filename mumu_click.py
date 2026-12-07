# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""Cycle clicks across MuMu emulator instances, in index order.

Two click modes:
  window  - brings each instance window to the front and clicks at real screen coords
  adb     - taps through that instance's adb port (works even if the window is
            minimised, never steals focus)

Examples:
  python mumu_click.py --list
  python mumu_click.py --at 0.5,0.5 --interval 3 --cycles 10
  python mumu_click.py --mode adb --at 640,360 --interval 2 --cycles 0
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

# keep coordinates physical regardless of display scaling
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# ---------------------------------------------------------------- instances
def instances():
    """[{index, name, running, adb_port}] straight from MuMuManager."""
    out = subprocess.run([MUMU_MANAGER, "info", "-v", "all"],
                         capture_output=True, text=True, encoding="utf-8", errors="ignore")
    try:
        data = json.loads(out.stdout)
    except Exception:
        return []
    items = []
    for key, val in data.items():
        idx = int(val.get("index", key))
        items.append({
            "index": idx,
            "name": val.get("name", f"MuMu {idx}"),
            "running": bool(val.get("is_process_started")),
            "adb_port": adb_port(idx),
            "window": val.get("main_wnd"),
        })
    return sorted(items, key=lambda i: i["index"])


# ---------------------------------------------------------------- windows
EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


def window_rect(hwnd):
    r = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def find_instance_windows():
    """title -> hwnd for visible MuMu instance windows."""
    found = {}

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value
        if title.startswith("MuMu安卓设备") or title.startswith("MuMu安卓"):
            rect = window_rect(hwnd)
            if rect and rect[2] > 200 and rect[3] > 200:
                found.setdefault(title, (hwnd, rect))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return found


def instance_index_from_title(title):
    tail = title.split("-")[-1]
    return int(tail) if tail.isdigit() else 0


# ---------------------------------------------------------------- input
def click_screen(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP


def focus(hwnd):
    user32.ShowWindow(hwnd, 9)               # SW_RESTORE
    user32.SetForegroundWindow(hwnd)


def click_window(hwnd, rect, at):
    """at = (fx, fy) fractions of the window, or absolute pixels when both > 1."""
    x0, y0, w, h = rect
    fx, fy = at
    px = int(x0 + (fx * w if fx <= 1 else fx))
    py = int(y0 + (fy * h if fy <= 1 else fy))
    focus(hwnd)
    time.sleep(0.25)
    click_screen(px, py)
    return px, py


def click_adb(port, at, screen=(1080, 1920)):
    fx, fy = at
    x = int(fx * screen[0]) if fx <= 1 else int(fx)
    y = int(fy * screen[1]) if fy <= 1 else int(fy)
    subprocess.run(["adb", "-s", f"127.0.0.1:{port}", "shell",
                    f"input touchscreen tap {x} {y}"],
                   capture_output=True)
    return x, y


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="show instances and window rects, do nothing")
    ap.add_argument("--mode", choices=("window", "adb"), default="window")
    ap.add_argument("--at", default="0.5,0.5",
                    help="click point: fx,fy (0-1 of window) or absolute px (both >1)")
    ap.add_argument("--interval", type=float, default=3.0, help="seconds between clicks")
    ap.add_argument("--cycles", type=int, default=0, help="0 = loop forever")
    ap.add_argument("--only", default="", help="comma list of instance indexes to use, e.g. 0,2")
    args = ap.parse_args()

    at = tuple(float(v) for v in args.at.split(","))
    insts = instances()
    if args.only:
        keep = {int(v) for v in args.only.split(",") if v.strip()}
        insts = [i for i in insts if i["index"] in keep]
    if not insts:
        print("no instances found")
        return 1

    wins = find_instance_windows()
    targets = []
    for inst in insts:
        win = wins.get(inst["name"])
        if args.mode == "window":
            if not inst["running"] or not win:
                print(f"[skip] {inst['name']} (index {inst['index']}) - not running / no window")
                continue
            targets.append((inst, win))
        else:
            if not inst["running"]:
                print(f"[skip] {inst['name']} (index {inst['index']}) - not running")
                continue
            targets.append((inst, None))

    if args.list:
        for inst, win in targets:
            if win:
                hwnd, (x, y, w, h) = win
                print(f"index {inst['index']}  {inst['name']:<20} window=({x},{y}) {w}x{h}  adb=127.0.0.1:{inst['adb_port']}")
            else:
                print(f"index {inst['index']}  {inst['name']:<20} adb=127.0.0.1:{inst['adb_port']}")
        if not targets:
            print("no clickable targets")
        return 0

    if not targets:
        print("no clickable targets")
        return 1

    print(f"targets: " + ", ".join(f"{i['name']}({i['index']})" for i, _ in targets))
    cycle = 0
    try:
        while args.cycles == 0 or cycle < args.cycles:
            cycle += 1
            for inst, win in targets:
                if args.mode == "window":
                    hwnd, rect = win
                    px, py = click_window(hwnd, rect, at)
                else:
                    px, py = click_adb(inst["adb_port"], at)
                print(f"[{time.strftime('%H:%M:%S')}] cycle {cycle} -> index {inst['index']} "
                      f"click ({px},{py})", flush=True)
                time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
