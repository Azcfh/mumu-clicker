import sys, time, json
import warnings
warnings.filterwarnings("ignore")

from paddleocr import PaddleOCR

t0 = time.time()
ocr = PaddleOCR(
    lang="ch",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False,
)
print(f"[init] {time.time()-t0:.1f}s")

img = sys.argv[1]
t1 = time.time()
res = ocr.predict(img)
print(f"[infer] {time.time()-t1:.2f}s  results={len(res)}")

r = res[0]
texts = r["rec_texts"]
scores = r["rec_scores"]
boxes = r["rec_boxes"]
for t, s, b in zip(texts, scores, boxes):
    if s < 0.5:
        continue
    x1, y1, x2, y2 = [int(v) for v in b]
    print(f"{s:.2f}  ({x1:4d},{y1:4d})-({x2:4d},{y2:4d})  {t}")
