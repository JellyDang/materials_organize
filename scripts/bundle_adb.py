"""Build-time only. Pin the official archives and extract a strict per-platform allowlist."""

import hashlib
import sys
import urllib.request
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .bridge import HASHES, VERSION
else:
    from bridge import HASHES, VERSION

CACHE = Path(__file__).resolve().parents[1] / ".tools" / "adb"
ARCHIVES = {
    "darwin": "1820078db90bf21628d257ff052528af1c61bb48f754b3555648f5652fa35d78",
    "win": "2975a3eac0b19182748d64195375ad056986561d994fffbdc64332a516300bb9",
}
NOTICE = "docs/licenses/ADB-NOTICE.txt"


def files(platform):
    name = f"platform-tools_r{VERSION}-{platform}.zip"
    cached = CACHE / name
    if cached.is_file():
        payload = cached.read_bytes()
    else:
        url = "https://dl.google.com/android/repository/" + name
        with urllib.request.urlopen(url, timeout=90) as response:
            payload = response.read(40 * 1024**2)
    if hashlib.sha256(payload).hexdigest() != ARCHIVES[platform]:
        raise ValueError("ADB 工具包校验失败：" + name)
    if not cached.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(payload)
    with ZipFile(cached) as archive:
        for filename, expected in HASHES[platform].items():
            data = archive.read("platform-tools/" + filename)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError("ADB 文件校验失败：" + filename)
            yield filename, data


def windows(package):
    for name, data in files("win"):
        package.writestr(
            NOTICE if name == "NOTICE.txt" else "runtime/adb/" + name, data
        )


def mac(app):
    contents = app / "Contents"
    for name, data in files("darwin"):
        path = contents / (
            "Resources/" + NOTICE if name == "NOTICE.txt" else "Helpers/adb"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o644 if name == "NOTICE.txt" else 0o755)


if __name__ == "__main__":
    mac(Path(sys.argv[1]))
