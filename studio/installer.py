"""Stage the verified application on the same filesystem as its destination."""

import hashlib
import os
import plistlib
import posixpath
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import win_update
from .updates import MAC, WIN, UpdateError, target_package

APP = "素材整理助手.app"
BUNDLE_ID = "local.materials.organize"


def installation():
    exe = Path(sys.executable).resolve()
    if target_package() == MAC and getattr(sys, "frozen", False):
        bundle = exe.parents[2]
        if bundle.suffix == ".app" and "AppTranslocation" not in bundle.parts:
            return bundle
    if target_package() == WIN and exe.parent.name == "runtime":
        root = exe.parent.parent
        if (root / "main.py").is_file() and (root / "program-files.txt").is_file():
            return root
    return None


def inspect_zip(archive, mac):
    members = archive.infolist()
    if len(members) > 10000 or sum(i.file_size for i in members) > 1024**3:
        raise UpdateError("解压后大小超限。")
    seen = set()
    links = set()
    for info in members:
        name = info.filename.rstrip("/")
        p = PurePosixPath(name)
        if (
            not p.parts
            or p.is_absolute()
            or ".." in p.parts
            or "\\" in name
            or ":" in name
            or any(part.endswith((" ", ".")) for part in p.parts)
            or name.casefold() in seen
            or str(p) != name
            or (mac and p.parts[0] != APP)
            or (not mac and p.parts[0] not in win_update.PARTS)
        ):
            raise UpdateError("安装包目录异常，已停止更新。")
        seen.add(name.casefold())
        if stat.S_ISLNK(info.external_attr >> 16):
            if not mac or info.file_size > 4096:
                raise UpdateError("安装包包含不允许的链接。")
            target = archive.read(info).decode("utf8")
            dest = posixpath.normpath(posixpath.join(str(p.parent), target))
            if not dest.startswith(APP + "/"):
                raise UpdateError("安装包链接超出应用范围。")
            links.add(name.casefold())
    for name in seen:
        if any(str(parent) in links for parent in PurePosixPath(name).parents):
            raise UpdateError("安装包包含重叠的链接。")


def environment():
    env = os.environ.copy()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def stage_update(download, release, target):
    source, expected = download
    mac = release.asset.name == MAC
    if target != installation() or target is None or release.asset.name != target_package():
        raise UpdateError("当前为源码或临时运行环境，请打开下载目录手动安装。")
    if not mac:
        win_update.check_install(target)
    folder = target.parent if mac else target
    if shutil.disk_usage(folder).free < 700 * 1024**2:
        raise UpdateError("安装空间不足，请至少保留 700 MB 可用空间。")
    stage = Path(tempfile.mkdtemp(prefix=".materials-update-", dir=folder))
    new = stage / "new"
    try:
        new.mkdir()
        # Extract a private, independently verified copy, never the file the user can open.
        package = stage / "update.zip"
        shutil.copyfile(source, package)
        with package.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() != expected:
                raise UpdateError("下载文件发生变化，请重新下载。")
        with zipfile.ZipFile(package, metadata_encoding="utf-8") as archive:
            inspect_zip(archive, mac)
            if not mac:
                archive.extractall(new)
        env = environment()
        if mac:
            app = new / APP
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(package), str(new)], check=True, timeout=90)
            with (app / "Contents/Info.plist").open("rb") as data:
                plist = plistlib.load(data)
            if (
                plist.get("CFBundleIdentifier") != BUNDLE_ID
                or plist.get("CFBundleShortVersionString") != release.version
            ):
                raise UpdateError("应用标识或版本与发布信息不符。")
            subprocess.run(
                ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True, timeout=60
            )
            command = [str(app / "Contents/MacOS" / APP[:-4])]
        else:
            win_update.check_install(new)
            helper = stage / "helper"
            helper.mkdir()
            for file in (target / "runtime").iterdir():
                if file.name == "pythonw.exe" or file.suffix in (".dll", ".pyd", ".zip"):
                    shutil.copyfile(file, helper / file.name)
            shutil.copyfile(Path(win_update.__file__), helper / "win_update.py")
            command = [str(new / "runtime/pythonw.exe"), str(new / "main.py")]
        package.unlink()
        subprocess.run(
            [*command, "--self-test", "--expect-version", release.version],
            env=env,
            cwd=new,
            check=True,
            timeout=65,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return stage
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


# Only fixed script text is executed. All paths, including the PID, are separate arguments.
MAC_SWAP = """
old=$1
stage=$2
pid=$3
next=$stage/new/素材整理助手.app
backup=$stage/previous.app
count=0
while kill -0 "$pid" 2>/dev/null; do
    count=$((count+1))
    [ "$count" -lt 300 ] || exit 1
    sleep .2
done
[ -d "$next" ] && [ ! -e "$backup" ] || exit 1
/bin/mv "$old" "$backup" || exit 1
if /bin/mv "$next" "$old"; then
    /usr/bin/open -n "$old" && exit 0
    /bin/mv "$old" "$next" || exit 1
fi
/bin/mv "$backup" "$old" && /usr/bin/open -n "$old"
"""


def handoff(target, stage):
    pid = str(os.getpid())
    if target_package() == MAC:
        cmd = ["/bin/sh", "-c", MAC_SWAP, "install", str(target), str(stage), pid]
    else:
        helper = stage / "helper"
        cmd = [str(helper / "pythonw.exe"), "-I", str(helper / "win_update.py"), pid]
    subprocess.Popen(
        cmd,
        cwd=stage,
        env=environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
