"""Helpers for the 星维演算 setup screens."""
import adbio
import vision

ROLES = {
    "输出": None,
    "生存": None,
    "辅助": None,
}

# label centers per row, device coords (1920x1080)
ROLE_X = {"输出": 922, "生存": 1052, "辅助": 1183}
ROW_Y = {1: 170, 2: 441, 3: 714}


def label_brightness(img, x, y, half=40):
    patch = img[max(0, y - 14):y + 14, max(0, x - half):x + half]
    return float(patch.mean())


def selected_role(img, row):
    y = ROW_Y[row]
    scores = {r: label_brightness(img, ROLE_X[r], y) for r in ROLE_X}
    return max(scores, key=scores.get), scores


def ensure_roles(want=("输出", "生存", "生存"), dry=False):
    """Make each row's 定位 equal to want[row-1]. Returns list of actions taken."""
    img = adbio.capture()
    actions = []
    for row, target in zip((1, 2, 3), want):
        cur, scores = selected_role(img, row)
        if cur != target:
            x, y = ROLE_X[target], ROW_Y[row]
            actions.append(f"row{row}: {cur} -> {target} tap({x},{y})")
            if not dry:
                adbio.tap(x, y)
        else:
            actions.append(f"row{row}: already {target}")
    return actions
