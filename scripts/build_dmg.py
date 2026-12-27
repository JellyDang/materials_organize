"""Build a drag-to-Applications disk image on macOS and verify its contents."""

import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

from studio.updates import MAC, VERSION

NAME = "素材整理助手"
APP = NAME + ".app"
DMG = "MaterialsOrganize-macOS-arm64.dmg"


def run(*args):
    subprocess.run(args, check=True)


@contextmanager
def mounted(path, readonly=False):
    with tempfile.TemporaryDirectory() as temp:
        mount = Path(temp) / "volume"
        mount.mkdir()
        run(
            "hdiutil",
            "attach",
            "-quiet",
            "-nobrowse",
            "-noautoopen",
            "-readonly" if readonly else "-readwrite",
            "-mountpoint",
            mount,
            path,
        )
        try:
            yield mount
        finally:
            run("hdiutil", "detach", "-quiet", mount)


def decorate(volume):
    from ds_store import DSStore
    from mac_alias import Alias
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(["dmg", "-platform", "offscreen"])
    bg = volume / ".background" / "install.png"
    bg.parent.mkdir()
    canvas = QImage(640, 380, QImage.Format.Format_RGB32)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, 640, 380)
    gradient.setColorAt(0, QColor("#eff3ff"))
    gradient.setColorAt(1, QColor("#ffffff"))
    p.fillRect(canvas.rect(), gradient)
    for y, size, text, color in [
        (32, 24, "将素材整理助手拖入「应用程序」", "#17213c"),
        (75, 14, "复制完成后，请从「应用程序」打开。", "#526384"),
        (310, 13, f"素材整理助手   ·   v{VERSION}   ·   Apple 芯片", "#526384"),
    ]:
        font = QFont("PingFang SC")
        font.setPixelSize(size)
        font.setBold(size > 20)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRect(0, y, 640, 36), Qt.AlignmentFlag.AlignCenter, text)
    p.setPen(QPen(QColor("#4258ee"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(273, 190, 367, 190)
    p.drawLine(352, 175, 367, 190)
    p.drawLine(352, 205, 367, 190)
    p.end()
    if not canvas.save(str(bg)):
        raise ValueError("无法保存安装背景")
    with DSStore.open(str(volume / ".DS_Store"), "w+") as store:
        store["."]["bwsp"] = {
            "ShowStatusBar": False,
            "ShowPathbar": False,
            "ShowToolbar": False,
            "ShowSidebar": False,
            "WindowBounds": "{{160, 140}, {640, 380}}",
        }
        store["."]["icvp"] = {
            "viewOptionsVersion": 1,
            "backgroundType": 2,
            "backgroundImageAlias": Alias.for_file(str(bg)).to_bytes(),
            "gridOffsetX": 0.0,
            "gridOffsetY": 0.0,
            "gridSpacing": 100.0,
            "arrangeBy": "none",
            "showIconPreview": True,
            "showItemInfo": False,
            "labelOnBottom": True,
            "textSize": 13.0,
            "iconSize": 96.0,
            "scrollPositionX": 0.0,
            "scrollPositionY": 0.0,
        }
        store["."]["vstl"] = ("type", b"icnv")
        store[APP]["Iloc"] = (150, 190)
        store["Applications"]["Iloc"] = (490, 190)
    app.quit()


def verify(dist):
    run("hdiutil", "verify", "-quiet", dist / DMG)
    with mounted(dist / DMG, True) as volume, ZipFile(dist / MAC, metadata_encoding="utf-8") as z:
        if os.readlink(volume / "Applications") != "/Applications":
            raise ValueError("应用程序快捷方式不正确")
        bundle = volume / APP
        run("codesign", "--verify", "--deep", "--strict", bundle)
        for entry in z.infolist():
            if entry.is_dir() or not entry.filename.startswith(APP + "/"):
                continue
            file = volume / entry.filename
            data = os.fsencode(os.readlink(file)) if file.is_symlink() else file.read_bytes()
            if data != z.read(entry):
                raise ValueError("DMG 与更新包内容不一致 " + entry.filename)
        run(bundle / "Contents/MacOS" / NAME, "--self-test", "--expect-version", VERSION)


def main():
    dist = Path(__file__).resolve().parents[1] / "dist"
    with tempfile.TemporaryDirectory() as temp:
        rw = Path(temp) / "install.dmg"
        run("hdiutil", "create", "-quiet", "-size", "480m", "-fs", "HFS+", "-volname", NAME, rw)
        with mounted(rw) as volume:
            run("ditto", dist / APP, volume / APP)
            (volume / "Applications").symlink_to("/Applications")
            decorate(volume)
        run("hdiutil", "convert", "-quiet", "-ov", "-format", "UDZO", "-o", dist / DMG, rw)
    verify(dist)
    print(dist / DMG)


if __name__ == "__main__":
    main()
