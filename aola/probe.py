"""Live probe: capture the phone, OCR it, print what the bot sees."""
import sys
import time
import cv2

import adbio
import vision


def main():
    save = None
    for a in sys.argv[1:]:
        if a.startswith("--save="):
            save = a.split("=", 1)[1]

    t0 = time.time()
    img = adbio.capture()
    t1 = time.time()
    hits = vision.ocr(img)
    t2 = time.time()

    print(f"[capture] {t1-t0:.2f}s  {img.shape[1]}x{img.shape[0]}  foreground={adbio.foreground()}")
    print(f"[ocr]     {t2-t1:.2f}s  {len(hits)} boxes")
    print("-" * 72)
    for text, score, cx, cy, box in sorted(hits, key=lambda h: (round(h[3] / 40), h[2])):
        print(f"{score:.2f}  ({int(cx):4d},{int(cy):4d})  {text}")

    if save:
        cv2.imwrite(save, img)
        print(f"\n[saved] {save}")


if __name__ == "__main__":
    main()
