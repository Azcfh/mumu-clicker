# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""全局热键（RegisterHotKey + 消息循环线程）。

用法：
    hk = GlobalHotkey(lambda: queue.put("toggle"), vk=0x4D, mods=MOD_CONTROL | MOD_ALT)
    hk.start()
    ...
    hk.stop()
回调在热键线程里执行，UI 侧请丢进队列，由主线程轮询。
"""
import ctypes
import ctypes.wintypes as wt
import threading

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
VK_M = 0x4D


def describe(mods, vk):
    parts = []
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    if mods & MOD_WIN:
        parts.append("Win")
    parts.append(chr(vk) if 0x30 <= vk <= 0x5A else f"VK{vk}")
    return "+".join(parts)


class GlobalHotkey(threading.Thread):
    def __init__(self, callback, vk=VK_M, mods=MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, hotkey_id=0xB001):
        super().__init__(daemon=True)
        self.callback = callback
        self.vk = vk
        self.mods = mods
        self.hotkey_id = hotkey_id
        self.ok = False
        self.tid = None
        self._registered = False

    def run(self):
        self.tid = kernel32.GetCurrentThreadId()
        self._registered = bool(user32.RegisterHotKey(None, self.hotkey_id, self.mods, self.vk))
        self.ok = self._registered
        if not self._registered:
            return
        msg = wt.MSG()
        while True:
            r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r <= 0:
                break
            if msg.message == WM_HOTKEY and msg.wParam == self.hotkey_id:
                try:
                    self.callback()
                except Exception:
                    pass
        user32.UnregisterHotKey(None, self.hotkey_id)
        self._registered = False

    def stop(self):
        if self.tid:
            user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)
