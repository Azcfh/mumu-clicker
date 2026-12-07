# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""生成应用图标：assets/icon.ico（多尺寸）。"""
import os
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "assets")
os.makedirs(OUT_DIR, exist_ok=True)


def make(size):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size

    # 圆角底板
    r = int(s * 0.22)
    d.rounded_rectangle([0, 0, s - 1, s - 1], radius=r, fill=(32, 34, 48, 255))

    # 光晕
    d.ellipse([s * 0.12, s * 0.12, s * 0.88, s * 0.88], fill=(46, 52, 78, 255))

    # 鼠标指针主体
    cx, cy = s * 0.50, s * 0.46
    w = s * 0.30
    h = s * 0.42
    top = cy - h / 2
    left = cx - w / 2
    d.rounded_rectangle([left, top, left + w, top + h], radius=int(s * 0.15),
                        fill=(245, 247, 255, 255))

    # 点击按键区（上半个）
    d.rounded_rectangle([left, top, left + w, top + h * 0.42], radius=int(s * 0.15),
                        fill=(90, 170, 255, 255))
    # 中缝
    d.line([cx, top + h * 0.06, cx, top + h * 0.40], fill=(32, 34, 48, 255),
           width=max(1, int(s * 0.02)))

    # 点击波纹
    ring = int(s * 0.10)
    lw = max(2, int(s * 0.035))
    for rr in (ring, ring * 2):
        box = [cx - rr, cy + h * 0.55 - rr, cx + rr, cy + h * 0.55 + rr]
        if box[2] <= s and box[3] <= s:
            d.arc(box, start=200, end=340, fill=(90, 170, 255, 220), width=lw)

    return img


sizes = [16, 24, 32, 48, 64, 128, 256]
imgs = [make(n) for n in sizes]
ico_path = os.path.join(OUT_DIR, "icon.ico")
imgs[-1].save(ico_path, format="ICO", sizes=[(n, n) for n in sizes])
imgs[-1].save(os.path.join(OUT_DIR, "icon.png"), format="PNG")
print("wrote", ico_path)
