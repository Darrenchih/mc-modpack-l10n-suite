"""Build a zero-Python Windows single-file portable executable (`MCL10N-Workbench.exe`) via PyInstaller."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("未检测到 PyInstaller，正在安装或请手动运行: pip install pyinstaller")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=False)
        if r.returncode != 0:
            print("PyInstaller 安装失败，请检查网络后重试。")
            return 1

    html_src = os.path.join(ROOT, "mcl10n", "workbench.html")
    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--name", "MCL10N-Workbench",
        "--add-data", f"{html_src}{sep}mcl10n",
        "--hidden-import", "tkinter",
        "--hidden-import", "tkinter.filedialog",
    ]
    # Bundle opencc data if installed
    try:
        import opencc  # type: ignore
        occ_dir = os.path.dirname(opencc.__file__)
        cmd.extend(["--add-data", f"{occ_dir}{sep}opencc"])
    except Exception:
        pass

    cmd.append(os.path.join(ROOT, "launcher_exe.py"))
    print("Running:", " ".join(cmd))
    res = subprocess.run(cmd, cwd=ROOT, check=False)
    if res.returncode == 0:
        exe_path = os.path.join(ROOT, "dist", "MCL10N-Workbench.exe" if os.name == "nt" else "MCL10N-Workbench")
        print(f"\n[OK] 便携版单文件可执行程序已生成: {exe_path}")
        print("将 MCL10N-Workbench.exe 放在 library/ 同级目录（或 toolkit/ 目录内），无需安装 Python 双击即用！")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
