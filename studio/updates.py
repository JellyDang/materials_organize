"""Read published releases and download only the matching desktop distribution."""

import hashlib
import json
import os
import platform
import re
import sys
import tempfile
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

VERSION = "0.3.1"
REPO = "JellyDang/materials_organize"
RELEASES = f"https://github.com/{REPO}/releases"
API = f"https://api.github.com/repos/{REPO}/releases"
MAC = "MaterialsOrganize-macOS-arm64.zip"
WIN = "MaterialsOrganize-Windows-x64.zip"
MAX_PACKAGE = 512 * 1024**2


class UpdateError(Exception):
    """An actionable, public message. Do not display raw HTTP errors or signed URLs."""


class Cancelled(UpdateError):
    def __init__(self):
        super().__init__("下载已取消，当前版本没有改变。")


def target_package():
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine in ("arm64", "aarch64"):
        return MAC
    if sys.platform == "win32" and machine in ("x86_64", "amd64"):
        return WIN
    return None


def version_key(text):
    if isinstance(text, str) and re.fullmatch(r"v?[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", text):
        return tuple(map(int, text.removeprefix("v").split(".")))
    return None


@dataclass(frozen=True)
class Asset:
    name: str
    number: int
    size: int
    digest: str = ""


@dataclass(frozen=True)
class Release:
    version: str
    notes: str
    asset: Asset | None
    checksums: Asset | None
    preview: bool = False


def select_release(rows, package, current=VERSION, *, include_preview=True):
    if not isinstance(rows, list):
        raise UpdateError("GitHub 返回的版本列表格式异常。")
    candidates = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.get("draft", True)
            or (not include_preview and row.get("prerelease", True))
        ):
            continue
        version = version_key(row.get("tag_name"))
        if version:
            candidates[version] = row
    if not candidates:
        raise UpdateError("所选范围内暂无可用版本，请在发布页查看。")
    newest = max(candidates)
    if newest <= version_key(current):
        return None
    row = candidates[newest]

    def asset(name):
        if name and isinstance(row.get("assets"), list):
            for a in row["assets"]:
                if not isinstance(a, dict) or a.get("name") != name or a.get("state") != "uploaded":
                    continue
                if not all(type(a.get(k)) is int and a[k] > 0 for k in ("id", "size")):
                    continue
                return Asset(name, a["id"], a["size"], a.get("digest") or "")
        return None

    notes = row.get("body")
    return Release(
        row["tag_name"].removeprefix("v"),
        notes[:3000].strip() if isinstance(notes, str) else "",
        asset(package),
        asset("SHA256SUMS.txt"),
        bool(row.get("prerelease")),
    )


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if (
            dest.scheme != "https"
            or dest.username is not None
            or dest.port not in (None, 443)
            or dest.hostname
            not in (
                "release-assets.githubusercontent.com",
                "objects.githubusercontent.com",
                "github-releases.githubusercontent.com",
                "github.com",
                "api.github.com",
            )
        ):
            raise UpdateError("下载地址不属于 GitHub，已停止更新。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class GitHub:
    def __init__(self):
        self.opener = build_opener(GitHubRedirect())

    def open(self, number=None):
        url = f"{API}/assets/{number}" if number else f"{API}?per_page=100"
        req = Request(
            url,
            headers={
                "User-Agent": "MaterialsOrganize/" + VERSION,
                "Accept": "application/octet-stream" if number else "application/vnd.github+json",
            },
        )
        try:
            return self.opener.open(req, timeout=12)
        except HTTPError as error:
            error.close()
            if error.code == 404:
                raise UpdateError("未找到此版本或附件，请重新检查更新或打开 GitHub 发布页。") from None
            if error.code in (401, 403, 429):
                raise UpdateError("GitHub 暂时拒绝了请求，请稍后重试或查看发布页。") from None
            raise UpdateError(f"GitHub 请求失败（HTTP {error.code}），请稍后再试。") from None
        except (OSError, HTTPException, ValueError):
            raise UpdateError("连接 GitHub 失败，请检查网络后重试。") from None

    def check(self, *, include_preview=True):
        with self.open() as response:
            data = response.read(4 * 1024**2 + 1)
        if len(data) > 4 * 1024**2:
            raise UpdateError("版本列表过大，请到发布页查看。")
        try:
            rows = json.loads(data)
        except (ValueError, RecursionError):
            raise UpdateError("无法解析 GitHub 版本信息。") from None
        return select_release(rows, target_package(), include_preview=include_preview)

    def expected_hash(self, release):
        file = release.asset
        digests = set()
        if file.digest:
            if not isinstance(file.digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", file.digest):
                raise UpdateError("版本摘要无效，更新已停止。")
            digests.add(file.digest[7:].lower())
        if release.checksums:
            with self.open(release.checksums.number) as stream:
                data = stream.read(65537)
            if len(data) > 65536 or len(data) != release.checksums.size:
                raise UpdateError("校验清单不完整，更新已停止。")
            matches = re.findall(
                rb"^([A-Fa-f0-9]{64})[ \t]+\*?" + re.escape(file.name.encode()) + rb"\r?$", data, re.MULTILINE
            )
            if len(matches) != 1:
                raise UpdateError("校验清单未包含唯一匹配的安装包。")
            digests.add(matches[0].decode().lower())
        if len(digests) != 1:
            raise UpdateError("缺少 SHA-256 或摘要不一致，更新已停止。")
        return digests.pop()

    def download(self, release, root, cancel, progress):
        file = release.asset
        if not file or file.name != target_package() or not 0 < file.size <= MAX_PACKAGE:
            raise UpdateError("当前系统暂无匹配的更新包。")
        if cancel.is_set():
            raise Cancelled()
        expected = self.expected_hash(release)
        folder = Path(root) / "updates" / ("v" + release.version)
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / file.name
        part = None
        try:
            with (
                self.open(file.number) as stream,
                tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as output,
            ):
                part = Path(output.name)
                total = 0
                digest = hashlib.sha256()
                while True:
                    if cancel.is_set():
                        raise Cancelled()
                    block = stream.read(256 * 1024)
                    if not block:
                        break
                    total += len(block)
                    if total > file.size:
                        raise UpdateError("更新包大小异常，下载已停止。")
                    digest.update(block)
                    output.write(block)
                    progress(total, file.size)
            if cancel.is_set():
                raise Cancelled()
            if total != file.size or digest.hexdigest() != expected:
                raise UpdateError("更新包不完整或 SHA-256 校验失败，已丢弃。")
            os.replace(part, dest)
            return dest, expected
        finally:
            if part:
                part.unlink(missing_ok=True)
