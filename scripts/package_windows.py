"""Build the Windows x64 ZIP from the official CPython embeddable runtime."""
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"


def build():
    if __package__:
        from . import bundle_adb
    else:
        import bundle_adb
    cache = ROOT / ".tools" / "pywin.zip"
    if cache.exists():
        data = cache.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=90) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Python runtime checksum mismatch")
    target = ROOT / "OPPO_Check_Windows_x64.zip"
    with zipfile.ZipFile(io.BytesIO(data)) as runtime, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as package:
        for name in runtime.namelist():
            content = runtime.read(name)
            if name.endswith("._pth"):
                content += b"\r\n..\\scripts\r\n..\r\n"
            package.writestr("runtime/" + name, content)
        bundle_adb.windows(package)
        for file in sorted((ROOT / "docs/licenses").glob("*.txt")):
            package.write(file, file.relative_to(ROOT))
        package.write(ROOT / "docs/sources.json", "docs/sources.json")
        for name in ("scripts/bridge.py", "check_windows.cmd", "README.md", "LICENSE", "docs/THIRD_PARTY_NOTICES.md", "scripts/windows_start.py",
                     "scripts/device_probe.py", "scripts/check_device.py", "tests/test_device_probe.py"):
            package.write(ROOT / name, name)
    print(target)


if __name__ == "__main__":
    build()
