"""Poll the emulator's game data size until the 5GB asset download settles."""
import subprocess
import time
import sys

SERIAL = "127.0.0.1:16448"
DIR = "/sdcard/Android/data/com.baitian.alx.alxsy.bt"
TARGET_MB = 4900

def size_mb():
    p = subprocess.run(
        ["adb", "-s", SERIAL, "shell", f"du -sm {DIR} 2>/dev/null"],
        capture_output=True, text=True,
    )
    out = p.stdout.strip()
    return int(out.split()[0]) if out else -1

last = -1
flat = 0
start = time.time()
while True:
    cur = size_mb()
    elapsed = int(time.time() - start)
    pct = cur * 100 / 5100 if cur > 0 else 0
    print(f"[{elapsed//60:02d}:{elapsed%60:02d}] {cur} MB  ({pct:.1f}%)", flush=True)
    if cur >= TARGET_MB:
        print("DONE: size target reached", flush=True)
        break
    if cur == last:
        flat += 1
    else:
        flat = 0
    if flat >= 4 and cur > 500:
        print("DONE: size stopped growing", flush=True)
        break
    if elapsed > 45 * 60:
        print("TIMEOUT", flush=True)
        break
    last = cur
    time.sleep(120)
