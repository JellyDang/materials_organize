"""Windows update helper. Runs in a private copy of embedded CPython, without Qt."""

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

PARTS = (
    "studio",
    "assets",
    "docs",
    "scripts",
    "runtime",
    "main.py",
    "README.md",
    "requirements.txt",
    "check_windows.cmd",
    "launch_windows.cmd",
    "program-files.txt",
)


def check_install(root):
    # An unzipped portable app might share a directory with personal files.
    manifest = (root / "program-files.txt").read_text(encoding="utf-8").splitlines()
    files = set(manifest)
    for name in PARTS:
        part = root / name
        if not part.exists() or part.is_symlink():
            raise ValueError("安装目录不完整，请手动安装。")
        if not part.is_dir():
            continue
        for entry in part.rglob("*"):
            rel = entry.relative_to(root)
            if entry.is_symlink() or (getattr(entry, "is_junction", lambda: False)()):
                raise ValueError("安装目录有外部链接，请手动安装。")
            if (
                entry.is_file()
                and rel.as_posix() not in files
                and not (entry.suffix == ".pyc" and entry.parent.name == "__pycache__")
            ):
                raise ValueError("程序子目录中有额外文件，请解压到新目录。")


def swap(root, stage, start):
    backup = stage / "previous"
    backup.mkdir()
    old = []
    installed = []
    try:
        for name in PARTS:
            (root / name).rename(backup / name)
            old.append(name)
            (stage / "new" / name).rename(root / name)
            installed.append(name)
        start()
    except OSError:
        for name in reversed(installed):
            (root / name).rename(stage / "new" / name)
        for name in reversed(old):
            (backup / name).rename(root / name)
        raise


def finish():
    stage = Path(__file__).resolve().parent.parent
    root = stage.parent
    if not stage.name.startswith(".materials-update-") or not (stage / "new" / "studio").is_dir():
        return

    def start():
        child = subprocess.Popen([str(root / "runtime" / "pythonw.exe"), str(root / "main.py")], cwd=root)
        try:
            if child.wait(timeout=4) != 0:
                raise OSError("startup failed")
        except subprocess.TimeoutExpired:
            pass

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x100000, False, int(sys.argv[1]))
    if handle:
        if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 60000) != 0:
            return
        kernel.CloseHandle(ctypes.c_void_p(handle))
    else:
        time.sleep(2)
    try:
        check_install(root)
        swap(root, stage, start)
    except (OSError, ValueError):
        ctypes.windll.user32.MessageBoxW(
            0, f"更新失败，请检查当前版本。旧文件备份位置：{stage}", "素材整理助手", 16
        )
        if (root / "main.py").is_file():
            start()


if __name__ == "__main__" and os.name == "nt" and len(sys.argv) == 2:
    finish()
