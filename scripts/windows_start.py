"""Windows double-click entry. Only download platform tools after explicit opt-in."""
import hashlib
import io
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

if __package__:
    from . import check_device
else:
    import check_device

URL = "https://dl.google.com/android/repository/platform-tools_r37.0.3-win.zip"
SHA256 = "89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d"


def install(root):
    dest = root / "platform-tools"
    if dest.exists():
        raise OSError("platform-tools 已存在，请检查其中的 adb.exe。不会覆盖原目录。")
    with urllib.request.urlopen(URL, timeout=45) as response:
        content = response.read(32 * 1024 * 1024)
    if hashlib.sha256(content).hexdigest() != SHA256:
        raise OSError("ADB 安装包校验失败，已终止安装。")
    with tempfile.TemporaryDirectory(dir=root) as temp:
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            package.extractall(temp)
        source = Path(temp) / "platform-tools"
        if not (source / "adb.exe").is_file():
            raise OSError("解压后未找到 adb.exe。")
        source.rename(dest)


def start():
    try:
        check_device.find_adb()
    except check_device.probe.ProbeError as error:
        print(error)
        print("请先阅读上方 Google 下载页中的 SDK 条款。也可以手动安装后重新启动。")
        try:
            answer = input("如同意条款并希望从 Google 下载 ADB 到本目录，请输入 Y 后回车，其他输入退出。")
            if answer.strip().upper() != "Y":
                return 1
            print("正在下载并校验 Windows Platform-Tools…", flush=True)
            install(check_device.ROOT)
        except (OSError, EOFError, zipfile.BadZipFile) as exc:
            print(f"未完成安装，请手动安装后重试。{exc}")
            return 1
    return check_device.main(["--wait", "180", "--show-paths"])


if __name__ == "__main__":
    sys.exit(start())
