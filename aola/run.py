"""Aola Star story bot: observe -> classify -> act -> repeat."""
import os
import sys
import time
import json
import random
from datetime import datetime

import cv2

import adbio
import vision

ROOT = os.path.dirname(os.path.abspath(__file__))
LOGDIR = os.path.join(ROOT, "logs")
SHOTDIR = os.path.join(ROOT, "shots")


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    os.makedirs(LOGDIR, exist_ok=True)
    with open(os.path.join(LOGDIR, "run.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


class Bot:
    # keywords that identify each screen family
    DIALOGUE_CHARS = 8      # a long line at the bottom = story text
    W, H = 2376, 1080

    def __init__(self, dry=False):
        self.dry = dry
        self.tpl = vision.Templates(os.path.join(ROOT, "tpl"))
        self.last_img = None
        self.last_texts = []
        self.stuck = 0
        self.last_sig = None

    # ---------------- perception ----------------
    def see(self):
        self.last_img = adbio.capture()
        self.last_texts = vision.ocr(self.last_img)
        return self.last_img, self.last_texts

    def find(self, keyword, min_score=0.5):
        for t, s, cx, cy, box in self.last_texts:
            if keyword in t and s >= min_score:
                return (t, s, cx, cy, box)
        return None

    def has(self, *keywords):
        return any(self.find(k) for k in keywords)

    def bottom_text(self):
        """Longest OCR line in the lower third (story dialogue / tips)."""
        best = None
        for t, s, cx, cy, box in self.last_texts:
            if cy > self.H * 0.55 and len(t) >= self.DIALOGUE_CHARS:
                if best is None or len(t) > len(best[0]):
                    best = (t, s, cx, cy, box)
        return best

    def state(self):
        if self.has("选择出战亚比", "战前准备", "进入挑战"):
            return "team"
        if self.has("战斗胜利", "战斗失败", "获得奖励", "点击继续", "点击屏幕继续"):
            return "result"
        if self.has("自动战斗", "普攻", "回合", "速度", "技能"):
            return "battle"
        if self.has("前往", "前往任务", "立即前往"):
            return "quest"
        if self.has("扫荡", "领取", "次数：", "消耗体力"):
            return "panel"
        if self.has("确定", "取消", "关闭", "提示"):
            return "popup"
        if self.bottom_text():
            return "dialogue"
        if self.has("银河棋盘", "在线时长", "成长之路"):
            return "city"
        return "unknown"

    # ---------------- action helpers ----------------
    def tap_xy(self, x, y, why=""):
        log(f"  tap ({int(x)},{int(y)}) {why}")
        if not self.dry:
            adbio.tap(x, y)

    def tap_text(self, keyword, why=""):
        hit = self.find(keyword)
        if not hit:
            return False
        self.tap_xy(hit[2], hit[3], why or keyword)
        return True

    def tap_dialogue_area(self):
        # story text usually advances on tapping anywhere in the lower half
        x = random.randint(int(self.W * 0.55), int(self.W * 0.75))
        y = random.randint(int(self.H * 0.60), int(self.H * 0.85))
        self.tap_xy(x, y, "advance dialogue")

    # ---------------- policies ----------------
    def act_team(self):
        if self.tap_text("进入挑战", "start battle"):
            time.sleep(3.0)
            return
        if self.tap_text("确定", "confirm team"):
            time.sleep(3.0)
            return
        self.tap_xy(int(self.W * 0.85), int(self.H * 0.88), "team confirm guess")
        time.sleep(3.0)

    def act_dialogue(self):
        self.tap_dialogue_area()
        time.sleep(0.9)

    def act_quest(self):
        if self.tap_text("前往"):
            time.sleep(2.0)
            return
        self.tap_dialogue_area()

    def act_battle(self):
        if self.has("自动"):
            self.tap_text("自动", "enable auto battle")
        time.sleep(3.0)

    def act_result(self):
        for kw in ("点击继续", "确定", "领取", "继续"):
            if self.tap_text(kw, "dismiss result"):
                time.sleep(1.5)
                return
        self.tap_dialogue_area()

    def act_panel(self):
        log("  panel open -> back out")
        if not self.dry:
            adbio.key(4)
        time.sleep(1.5)

    def act_popup(self):
        if self.tap_text("确定"):
            time.sleep(1.2)
            return
        if self.tap_text("关闭"):
            time.sleep(1.2)
            return
        # generic: click the top-right corner where X usually sits
        self.tap_xy(self.W - 90, 90, "close popup guess")
        time.sleep(1.2)

    def act_city(self):
        hit = self.find("无冕之王") or self.find("找") or self.find("众神")
        if hit:
            self.tap_xy(hit[2], hit[3], "quest tracker")
            time.sleep(2.0)
        else:
            log("  no quest tracker found in city")
            time.sleep(2.0)

    # ---------------- loop ----------------
    def run(self, max_steps=400, stop_on_unknown=True):
        log(f"=== start (dry={self.dry}) ===")
        for step in range(1, max_steps + 1):
            img, texts = self.see()
            st = self.state()
            sig = (st, tuple(sorted(t for t, *_ in texts))[:4])
            log(f"step {step:03d} state={st} boxes={len(texts)}")

            if st == "unknown":
                self.stuck += 1
                os.makedirs(SHOTDIR, exist_ok=True)
                path = os.path.join(SHOTDIR, f"unknown_{step:03d}.png")
                cv2.imwrite(path, img)
                log(f"  saved {path}")
                if stop_on_unknown and self.stuck >= 3:
                    log("  stuck on unknown states, stopping for review")
                    return

            if sig == self.last_sig:
                self.stuck += 1
            else:
                self.stuck = 0
            self.last_sig = sig

            {
                "team": self.act_team,
                "dialogue": self.act_dialogue,
                "quest": self.act_quest,
                "battle": self.act_battle,
                "result": self.act_result,
                "panel": self.act_panel,
                "popup": self.act_popup,
                "city": self.act_city,
                "unknown": lambda: time.sleep(2.0),
            }[st]()

            if not adbio.is_game_front():
                log("  game lost foreground, relaunching")
                adbio.launch()

        log("=== max steps reached ===")


if __name__ == "__main__":
    dry = "--dry" in sys.argv
    steps = 400
    for a in sys.argv:
        if a.startswith("--steps="):
            steps = int(a.split("=", 1)[1])
    Bot(dry=dry).run(max_steps=steps, stop_on_unknown="--lenient" not in sys.argv)
