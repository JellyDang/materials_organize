"""Verify both desktop builds and prepare a matching source archive for distribution."""

import argparse
import hashlib
import json
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from scripts import bridge, build_dmg, build_launcher, bundle_adb
from studio.installer import inspect_zip
from studio.updates import MAC, VERSION, WIN
from studio.win_update import check_install

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SOURCES = "MaterialsOrganize-ThirdParty-Sources.zip"
FORBIDDEN = (
    "libx264",
    "libx265",
    "pillow_heif",
    "av.libs/",
    "qtvirtualkeyboard",
    "qtpdf",
    "platform-tools/",
)
FLAGS = (b"--enable-gpl", b"--enable-nonfree", b"--enable-libx264", b"--enable-libx265")


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def normalize_aosp(download, target):
    """Gitiles writes the download time into every tar header. Preserve contents, modes and links."""
    with tarfile.open(download, "r:gz") as src, tarfile.open(target, "w") as dest:
        for entry in src:
            entry.mtime = 0
            entry.pax_headers = {}
            if entry.isfile():
                with src.extractfile(entry) as content:
                    dest.addfile(entry, content)
            else:
                dest.addfile(entry)


def source_archive(cache, target, fetch):
    manifest = json.loads((DOCS / "sources.json").read_text(encoding="utf-8"))
    cache.mkdir(exist_ok=True, parents=True)
    with ZipFile(target, "w") as output:
        for name, entry in manifest.items():
            if Path(name).name != name or not entry["url"].startswith("https://"):
                raise ValueError(name)
            file = cache / name
            if fetch and not file.exists():
                with tempfile.TemporaryDirectory(dir=cache) as folder:
                    partial = Path(folder) / name
                    with (
                        urllib.request.urlopen(entry["url"], timeout=120) as response,
                        partial.open("wb") as tmp,
                    ):
                        shutil.copyfileobj(response, tmp)
                    if entry.get("normalize") == "gitiles-tar-v1":
                        raw = partial.with_suffix(".tar.gz")
                        partial.rename(raw)
                        normalize_aosp(raw, partial)
                    if digest(partial) != entry["sha256"]:
                        raise ValueError("下载校验失败：" + name)
                    partial.replace(file)
            if digest(file) != entry["sha256"]:
                raise ValueError("源码校验失败：" + name)
            if name.endswith(".tar"):
                output.write(file, name, ZIP_DEFLATED)
            else:
                output.write(file, name)
        for file in [
            DOCS / "sources.json",
            DOCS / "THIRD_PARTY_NOTICES.md",
            *sorted((DOCS / "licenses").glob("*.txt")),
        ]:
            output.write(file, file.relative_to(ROOT), ZIP_DEFLATED)


def audit(file, mac):
    prefix = "素材整理助手.app/Contents/Resources/" if mac else ""
    docs = {
        "docs/LICENSE": ROOT / "LICENSE",
        "docs/sources.json": DOCS / "sources.json",
        "docs/THIRD_PARTY_NOTICES.md": DOCS / "THIRD_PARTY_NOTICES.md",
    }
    docs.update(
        {"docs/licenses/" + p.name: p for p in (DOCS / "licenses").glob("*.txt")}
    )
    with ZipFile(file, metadata_encoding="utf-8") as archive:
        inspect_zip(archive, mac)
        if archive.testzip():
            raise ValueError("压缩包损坏")
        for name, path in docs.items():
            if archive.read(prefix + name) != path.read_bytes():
                raise ValueError("许可文件不匹配：" + name)
        adb_dir = "素材整理助手.app/Contents/Helpers/" if mac else "runtime/adb/"
        hashes = bridge.HASHES["darwin" if mac else "win"]
        for name, expected in hashes.items():
            path = (
                prefix + bundle_adb.NOTICE if name == "NOTICE.txt" else adb_dir + name
            )
            if hashlib.sha256(archive.read(path)).hexdigest() != expected:
                raise ValueError("内置 ADB 或声明校验失败：" + path)
        for entry in archive.infolist():
            if (
                entry.filename.startswith(adb_dir)
                and not entry.is_dir()
                and entry.filename[len(adb_dir) :] not in hashes
            ):
                raise ValueError("多余的手机连接组件：" + entry.filename)
        if mac and not (archive.getinfo(adb_dir + "adb").external_attr >> 16 & 0o111):
            raise ValueError("内置 ADB 不可执行")
        libraries = []
        for entry in archive.infolist():
            name = entry.filename.lower()
            if any(part in name for part in FORBIDDEN):
                raise ValueError("检测到未批准的组件：" + name)
            if "avcodec" in name and entry.file_size > 100000:
                data = archive.read(entry)
                if b"LGPL version 2.1 or later" not in data or any(
                    flag in data for flag in FLAGS
                ):
                    raise ValueError("请重新核对 FFmpeg 构建：" + name)
                libraries.append(name)
        if len(libraries) != 1:
            raise ValueError(f"预期一套 FFmpeg，实际为 {libraries}")
        if mac:
            import plistlib

            info = plistlib.loads(archive.read("素材整理助手.app/Contents/Info.plist"))
            if info["CFBundleShortVersionString"] != VERSION:
                raise ValueError("Mac 版本不匹配")
        else:
            with tempfile.TemporaryDirectory() as folder:
                archive.extractall(folder)
                check_install(Path(folder))
            for source in [ROOT / "main.py", *(ROOT / "studio").glob("*.py")]:
                if (
                    archive.read(source.relative_to(ROOT).as_posix())
                    != source.read_bytes()
                ):
                    raise ValueError("Windows 包已过时：" + source.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=ROOT / ".tools" / "third-party-sources"
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Download missing archives from the pinned URLs",
    )
    args = parser.parse_args()
    dist = ROOT / "dist"
    target = dist / ("v" + VERSION)
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as temp:
        folder = Path(temp)
        for name in (WIN, MAC):
            shutil.copy2(dist / name, folder / name)
            audit(folder / name, name == MAC)
        extras = (build_launcher.EXE, build_dmg.DMG)
        for name in extras:
            shutil.copy2(dist / name, folder / name)
        build_launcher.verify(folder)
        build_dmg.verify(folder)
        source_archive(args.cache, folder / SOURCES, args.fetch)
        with ZipFile(folder / SOURCES, "a", ZIP_DEFLATED) as sources:
            for name, platform in ((MAC, "macOS"), (WIN, "Windows")):
                prefix = "素材整理助手.app/Contents/Resources/" if name == MAC else ""
                with ZipFile(folder / name, metadata_encoding="utf-8") as package:
                    sources.writestr(
                        f"docs/licenses/ADB-{platform}-NOTICE.txt",
                        package.read(prefix + bundle_adb.NOTICE),
                    )
        sums = "".join(
            f"{digest(folder / name)}  {name}\n" for name in (WIN, MAC, *extras, SOURCES)
        )
        (folder / "SHA256SUMS.txt").write_text(sums, encoding="ascii")
        for name in (WIN, MAC, *extras, SOURCES, "SHA256SUMS.txt"):
            (folder / name).replace(target / name)
    print(target, sums, sep="\n")


if __name__ == "__main__":
    main()
