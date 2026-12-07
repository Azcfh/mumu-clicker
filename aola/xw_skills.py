"""Select initial skills per 亚比 in 星维演算, following the caller's priority list."""
import re
import time

import adbio
import vision

PRIORITY = ["侵蚀之蚀", "白后之杖", "坚守壁垒", "平均分配"]
AVATARS = {1: (180, 300), 2: (180, 555), 3: (180, 810)}
TITLE_Y = (230, 300)
TITLE_MIN_X = 400
MAX_CHOOSE = 3


def norm(name):
    name = name.strip()
    name = re.sub(r"[·・].*$", "", name)
    return name.replace("：", "").replace(":", "").strip()


def rank(name):
    for i, p in enumerate(PRIORITY):
        if p in name:
            return i
    return len(PRIORITY)


def read_state():
    img = adbio.capture()
    titles = []
    counts = []
    for t, s, cx, cy, b in vision.ocr(img):
        if TITLE_Y[0] < cy < TITLE_Y[1] and cx > TITLE_MIN_X:
            n = norm(t)
            if 2 <= len(n) <= 8:
                titles.append((n, int(cx), int(cy)))
        if "已选技能" in t:
            counts.append((int(cy), t))
    counts.sort()
    return titles, [c[1] for c in counts]


def pick_avatar(idx, verbose=True):
    ax, ay = AVATARS[idx]
    adbio.long_press(ax, ay, 150)
    time.sleep(1.8)

    chosen = []
    for attempt in range(10):
        titles, counts = read_state()
        mine = counts[idx - 1] if len(counts) >= idx else "?"
        if verbose:
            print(f"  avatar{idx} counter={mine} titles={[t[0] for t in titles]}", flush=True)
        if mine.endswith("3/3"):
            return chosen
        pool = [t for t in titles if t[0] not in chosen]
        if not pool:
            adbio.swipe(1600, 500, 1000, 500, 260)
            time.sleep(1.2)
            continue
        pool.sort(key=lambda t: rank(t[0]))
        name, cx, cy = pool[0]
        adbio.long_press(cx, cy + 140, 130)
        time.sleep(0.8)
        chosen.append(name)
        print(f"  avatar{idx} -> pick {name} (priority {rank(name)})", flush=True)
        if len(chosen) >= MAX_CHOOSE:
            return chosen
    return chosen


def main():
    adbio.set_serial("127.0.0.1:16448")
    for i in (1, 2, 3):
        got = pick_avatar(i)
        print(f"avatar{i}: {got}", flush=True)


if __name__ == "__main__":
    main()
