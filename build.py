# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Azcfh
"""打包成单文件 exe：dist/MumuClicker.exe

用法：
    python build.py            # 正常构建
    python build.py --clean    # 先清 build/dist 再构建
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

NAME = "MumuClicker"
ICON = os.path.join("assets", "icon.ico")


def main():
    if "--clean" in sys.argv:
        for d in ("build", "dist"):
            if os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
                print("removed", d)

    if not os.path.isfile(ICON):
        subprocess.run([sys.executable, "make_icon.py"], check=True)

    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name", NAME,
        "--icon", ICON,
        "--version-file", "version_info.txt",
        "--add-data", "assets;assets",
        "--hidden-import", "pystray._win32",
        "--hidden-import", "PIL._tkinter_finder",
        "--collect-submodules", "pystray",
        # 项目完全不用 numpy/scipy 等，PIL 的 hook 会误拉进来（~8MB）
        "--exclude-module", "numpy",
        "--exclude-module", "scipy",
        "--exclude-module", "pandas",
        "--exclude-module", "matplotlib",
        "--exclude-module", "pytest",
        "--exclude-module", "setuptools",
        "--exclude-module", "pip",
        "mumu_app.py",
    ]
    print(" ".join(args))
    r = subprocess.run(args)
    if r.returncode != 0:
        print("BUILD FAILED")
        return r.returncode

    exe = os.path.join("dist", NAME + ".exe")
    if os.path.isfile(exe):
        # 末尾追加可检索的构建标记（PE 加载器忽略尾随数据）
        tag = b"\r\nMUMU-CLICKER-CANARY 7f3a9c21 AZCFH GPL-3.0\r\n"
        with open(exe, "ab") as f:
            f.write(tag)

        size = os.path.getsize(exe) / 1024 / 1024
        print(f"\nOK -> {exe}  ({size:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
