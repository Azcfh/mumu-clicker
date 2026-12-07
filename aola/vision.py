"""Screen understanding for the Aola Star bot: OCR + template matching."""
import os
import cv2
import numpy as np

_engine = None


def engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def ocr(img, scale=0.6, min_score=0.5):
    """Return [(text, score, cx, cy, (x1,y1,x2,y2))] in *device* coordinates."""
    h, w = img.shape[:2]
    if scale != 1.0:
        small = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    else:
        small = img
    result, _ = engine()(small)
    out = []
    for box, text, score in result or []:
        score = float(score)
        if score < min_score:
            continue
        xs = [p[0] / scale for p in box]
        ys = [p[1] / scale for p in box]
        x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
        out.append((text, score, (x1 + x2) / 2, (y1 + y2) / 2, (x1, y1, x2, y2)))
    return out


def texts(img, **kw):
    return [t for t, *_ in ocr(img, **kw)]


def find(img, keyword, **kw):
    """First OCR hit whose text contains keyword."""
    for item in ocr(img, **kw):
        if keyword in item[0]:
            return item
    return None


def find_all(img, keyword, **kw):
    return [i for i in ocr(img, **kw) if keyword in i[0]]


class Templates:
    """Template library loaded from a directory of <name>.png files."""

    def __init__(self, root):
        self.root = root
        self._cache = {}

    def load(self, name):
        if name not in self._cache:
            path = os.path.join(self.root, name + ".png")
            img = cv2.imread(path, cv2.IMREAD_COLOR)
            if img is None:
                raise FileNotFoundError(path)
            self._cache[name] = img
        return self._cache[name]

    def find(self, screen, name, threshold=0.8):
        """Return (score, cx, cy, box) of the best match, or None."""
        tpl = self.load(name)
        res = cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED)
        _, maxv, _, maxloc = cv2.minMaxLoc(res)
        if maxv < threshold:
            return None
        h, w = tpl.shape[:2]
        x, y = maxloc
        return float(maxv), x + w / 2, y + h / 2, (x, y, x + w, y + h)
