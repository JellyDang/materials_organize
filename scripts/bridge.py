"""Offline ADB lookup for the desktop packages and the Windows probe."""

import hashlib
import os
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

VERSION = "35.0.2"
HASHES = {
    "darwin": {
        "adb": "9e78ca23f20ce357d156704d0eb706f90056d15310524881a1aec532be3acec3",
        "NOTICE.txt": "9be9b3c08eef0c7fa423829c0607ee6d301e827a0aae6d1ea98602d562315085",
    },
    "win": {
        "adb.exe": "0e606318957baac81b997ccd8ee4bcdff79964a9921da07c716aea3e8d856af7",
        "AdbWinApi.dll": "db92f418f6c384faeebccadbc592fb339af3d51ecfec3ec04bd3572080247bae",
        "AdbWinUsbApi.dll": "3ba13420d47c60d958e0d5b333440f9895704879bb7c983b55f195717f621a3e",
        "NOTICE.txt": "51fad5f1496aad5b898f3e2526c433fd6a996d7a11e78a3b35879f4807e3ae00",
    },
}


def valid(path, expected):
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest() == expected


def windows_copy(source, cache):
    # The ADB server may outlive the window. Keep it out of the updater's swap directory.
    target = cache / "MaterialsOrganize" / "adb" / VERSION
    target.mkdir(parents=True, exist_ok=True)
    for name, expected in HASHES["win"].items():
        if name == "NOTICE.txt":
            continue
        dest = target / name
        if valid(dest, expected):
            continue
        with tempfile.TemporaryDirectory(dir=target) as folder:
            tmp = Path(folder) / name
            tmp.write_bytes((source / name).read_bytes())
            if not valid(tmp, expected):
                raise OSError("ADB 副本校验失败")
            try:
                tmp.replace(dest)
            except OSError:
                if not valid(dest, expected):
                    raise
    return target / "adb.exe"


@lru_cache(maxsize=4)
def bundled(root, self_test=False):
    """Return None only for source runs. Never download or execute a PATH fallback in a package."""
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        tool = Path(sys.executable).resolve().parents[1] / "Helpers" / "adb"
        if valid(tool, HASHES["darwin"]["adb"]) and os.access(tool, os.X_OK):
            return tool
        raise OSError("内置 ADB 不完整")
    if sys.platform == "win32" and (
        (root / "runtime" / "python.exe").is_file()
        or (root / "program-files.txt").exists()
    ):
        folder = root / "runtime" / "adb"
        for name, expected in HASHES["win"].items():
            if name != "NOTICE.txt" and not valid(folder / name, expected):
                raise OSError("内置 ADB 不完整")
        local = os.environ.get("LOCALAPPDATA")
        if local and not self_test:
            return windows_copy(folder, Path(local))
        return folder / "adb.exe"
    return None
