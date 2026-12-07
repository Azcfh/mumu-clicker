"""ADB transport for the Aola Star bot: capture, input, screen state."""
import subprocess
import os
import time
import numpy as np
import cv2

ADB = "adb"
PKG = "com.baitian.alx.alxsy.bt"
MUMU = "127.0.0.1:16384"

# device serial to target; set via set_serial() or the AOLA_SERIAL env var
SERIAL = os.environ.get("AOLA_SERIAL") or MUMU


def set_serial(serial):
    global SERIAL
    SERIAL = serial


def _adb_cmd():
    return [ADB] + (["-s", SERIAL] if SERIAL else [])


def _run(args, timeout=30, binary=False):
    p = subprocess.run(
        _adb_cmd() + args,
        capture_output=True,
        timeout=timeout,
    )
    if p.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args[:2])} failed: {p.stderr.decode(errors='ignore').strip()}")
    return p.stdout if binary else p.stdout.decode(errors="ignore")


def devices():
    out = _run(["devices"])
    return [l.split("\t")[0] for l in out.splitlines()[1:] if "\tdevice" in l]


def shell(cmd, timeout=30):
    return _run(["shell", cmd], timeout=timeout).strip()


# ---------------- capture ----------------

def capture(gray=False):
    """Grab the current screen as a BGR (or grayscale) numpy array."""
    raw = _run(["exec-out", "screencap", "-p"], timeout=30, binary=True)
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError("screencap returned unreadable data")
    if gray:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


# ---------------- input ----------------

def _inject(cmd, tries=4):
    """input injection intermittently gets bounced by the game's input guard; retry."""
    last = None
    for i in range(tries):
        try:
            return shell(cmd)
        except RuntimeError as e:
            last = e
            if "INJECT_EVENTS" not in str(e):
                raise
            time.sleep(0.35)
    raise last


def tap(x, y, delay=0.0):
    _inject(f"input tap {int(x)} {int(y)}")
    if delay:
        time.sleep(delay)


def long_press(x, y, ms=800):
    _inject(f"input touchscreen swipe {int(x)} {int(y)} {int(x)} {int(y)} {int(ms)}")


def swipe(x1, y1, x2, y2, ms=300):
    _inject(f"input touchscreen swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(ms)}")


def key(code):
    shell(f"input keyevent {code}")


# ---------------- device state ----------------

def foreground():
    out = shell("dumpsys activity activities | grep -m1 topResumedActivity")
    if PKG in out:
        return PKG
    for token in out.split():
        if "/" in token and "." in token:
            return token.split("/")[0]
    return out


def is_game_front():
    return foreground() == PKG


def launch():
    shell(f"monkey -p {PKG} -c android.intent.category.LAUNCHER 1")
    for _ in range(40):
        time.sleep(1)
        if is_game_front():
            return True
    return False


def keep_awake(on=True):
    """Plugged-in stay-awake + max screen timeout, no lock."""
    shell(f"settings put global stay_on_while_plugged_in {7 if on else 0}")
    shell(f"settings put system screen_off_timeout {2147483647 if on else 300000}")


def brightness(level):
    """level 0-255; 0 keeps the panel dark while the game renders on."""
    shell("settings put system screen_brightness_mode 0")
    shell(f"settings put system screen_brightness {int(level)}")


def brightness_auto():
    shell("settings put system screen_brightness_mode 1")


def size():
    out = shell("wm size")
    for line in out.splitlines():
        if "Override" in line or ("Physical" in line and "Override" not in out):
            dims = line.split(":")[-1].strip()
            w, h = dims.split("x")
            return int(w), int(h)
    return 1080, 2376
