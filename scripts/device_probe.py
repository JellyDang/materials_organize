"""Read-only Android/ColorOS capability probes. No raw device output in reports."""
import re
import shlex
import subprocess
import time
from collections import Counter
from pathlib import PurePosixPath


class ProbeError(Exception):
    """Safe to show on the console and in the report."""


class ProjectionError(ProbeError):
    """The provider could not produce rows in the requested format."""


def device_list(output):
    devices = {}
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] in {
            "device", "unauthorized", "offline", "recovery", "sideload",
            "bootloader", "authorizing", "connecting", "no", "rescue",
        }:
            devices[parts[0]] = parts[1]
    return devices


def select_device(devices, serial=None):
    if serial:
        return serial, devices.get(serial, "absent")
    # Ignore emulators and network transports unless explicitly selected.
    usb = [s for s in devices if not s.startswith("emulator-")
           and ":" not in s and "_adb-tls-" not in s]
    if len(usb) > 1:
        raise ProbeError("发现多台 USB 设备。请仅连接一台，或用 --serial 指定 adb devices 中的序列号。")
    return (usb[0], devices[usb[0]]) if usb else (None, "absent")


class Adb:
    def __init__(self, path):
        self.path = str(path)
        self.serial = None

    def run(self, *args, timeout=15, binary=False):
        cmd = [self.path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        try:
            proc = subprocess.run(cmd + list(args), capture_output=True, timeout=timeout,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise ProbeError("ADB 请求超时，请检查连接、解锁手机或稍后重试。") from None
        except OSError:
            raise ProbeError("ADB 无法运行，请检查文件权限和系统版本。") from None
        if proc.returncode:
            err = (proc.stderr + proc.stdout[:512]).decode("utf-8", "replace")
            if "unauthorized" in err:
                raise ProbeError("请在手机上允许这台电脑进行 USB 调试。")
            if "SecurityException" in err or "permission denial" in err.lower():
                raise ProbeError("系统拒绝读取媒体库。")
            if any(reason in err.lower() for reason in
                   ("invalid column", "no such column", "illegalargumentexception", "unknown column")):
                raise ProjectionError("系统不支持这组媒体字段。")
            if "offline" in err or "not found" in err or "no devices" in err:
                raise ProbeError("设备已离线或 ADB 命令不可用，请检查连接。")
            if "denied" in err.lower():
                raise ProbeError("系统拒绝访问。")
            raise ProbeError("ADB 执行失败，请检查连接、驱动和 ADB 版本。")
        if binary:
            return proc.stdout
        return proc.stdout.decode("utf-8", "replace").replace("\r", "")

    def shell(self, command, timeout=15):
        return self.run("shell", command, timeout=timeout)

    def connect(self, serial, wait):
        deadline = time.monotonic() + wait
        last = None
        while True:
            target, state = select_device(device_list(self.run("devices", "-l")), serial)
            if state == "device":
                self.serial = target
                return
            message = {
                "absent": "未检测到手机。请用 USB 数据线连接、解锁并开启 USB 调试，Windows 请检查驱动。",
                "unauthorized": "等待授权。请解锁手机并允许当前电脑进行 USB 调试。",
                "offline": "手机处于离线状态，请重新插拔数据线。",
                "no": "没有设备访问权限，请检查 USB 驱动。",
            }.get(state, "设备尚未就绪，请正常启动并解锁手机。")
            if time.monotonic() >= deadline:
                raise ProbeError(message)
            if state != last:
                print(message, flush=True)
                last = state
            time.sleep(1)


PROPERTIES = {
    "brand": ("ro.product.brand", "ro.product.vendor.brand", "ro.product.manufacturer"),
    "model": ("ro.product.model", "ro.product.vendor.model", "ro.product.system.model"),
    "market_name": ("ro.vendor.oplus.market.name", "ro.oplus.market.name",
                    "ro.vendor.oppo.market.name", "ro.oppo.market.name", "ro.product.marketname"),
    "android": ("ro.build.version.release", "ro.system.build.version.release"),
    "sdk": ("ro.build.version.sdk", "ro.system.build.version.sdk"),
    "coloros": ("ro.build.version.oplusrom", "ro.build.version.opporom",
                "ro.build.version.coloros", "ro.oplus.version.rom", "ro.oppo.version.rom"),
}


def identity(adb):
    keys = [key for group in PROPERTIES.values() for key in group]
    # Read only named system properties, never serial numbers or the entire getprop dump.
    output = adb.shell('for k in ' + " ".join(keys) + '; do echo "$k=$(getprop "$k")"; done')
    props = {}
    for line in output.splitlines():
        key, _, value = line.partition("=")
        if key in keys and value.strip().lower() not in ("", "unknown", "null", "n/a"):
            props[key] = "".join(c for c in value.strip() if c.isprintable())[:120]
    info = {}
    for field, group in PROPERTIES.items():
        source = next((key for key in group if props.get(key)), None)
        info[field] = props.get(source)
        if field == "coloros":
            info["coloros_property"] = source
    if info["coloros"]:
        info["coloros"] = re.sub(r"^(?:ColorOS\s*)?[vV]?(?=\d)", "", info["coloros"], flags=re.I)
    if not any(info.values()):
        raise ProbeError("无法读取系统属性，请确认手机已解锁、授权且连接正常。")
    return info


def galleries(adb):
    packages = set(adb.shell("pm list packages gallery; pm list packages com.google.android.apps.photos").splitlines())
    result = []
    for name in ("com.coloros.gallery3d", "com.oplus.gallery", "com.oplus.gallery3d",
                 "com.oppo.gallery3d", "com.android.gallery3d", "com.google.android.apps.photos"):
        if "package:" + name in packages:
            try:
                dump = adb.shell("dumpsys package " + name)
                version = re.search(r"\bversionName=([\w.()+-]+)", dump)
            except ProbeError:
                version = None
            result.append({"package": name, "version": version.group(1) if version else None})
    return result


MEDIA = {"images": "images/media", "videos": "video/media"}


def uri(kind):
    return "content://media/external/" + MEDIA[kind]


def parse_media(output, mode):
    if output.strip() == "No result found.":
        return Counter(), None
    if re.search(r"(?mi)^\s*(?:Caused by: )?(?:java\.lang\.)?(?:SecurityException|Permission Denial)", output):
        raise ProbeError("系统拒绝读取媒体库。")
    if not output.strip():
        raise ProjectionError("媒体库未返回结果。")
    patterns = {
        "relative": r"volume_name=([^,]*), relative_path=(.*)",
        "path": r"relative_path=(.*)",
        "legacy": r"_data=(.*)",
        "count": "",
    }
    suffix = patterns[mode]
    row = re.compile(r"Row: (\d+) _id=(\d+)" + (", " + suffix if suffix else ""))
    counts = Counter()
    sample = None
    for i, line in enumerate(output.strip("\n").split("\n")):
        match = row.fullmatch(line)
        if not match or int(match[1]) != i:
            raise ProjectionError("媒体字段不可用、输出不完整或格式不兼容。")
        sample = sample or match[2]
        volume = match[3] if mode == "relative" else "unknown"
        path = match.groups()[-1] if suffix else ""
        if not path or path == "NULL":
            path = ""
        elif mode == "legacy":
            parent = str(PurePosixPath(path).parent)
            storage = re.match(r"^/storage/(emulated/\d+|[^/]+)(?:/|$)", parent)
            if storage:
                volume = storage[1]
                path = parent[storage.end():] or "/"
            else:
                path = re.sub(r"^/sdcard/", "", parent)
        counts[volume, path.rstrip("/") or ("/" if path else "")] += 1
    return counts, sample


def scan_media(adb, kind, sdk):
    attempts = []
    if not sdk or sdk >= 29:
        where = "is_pending=0 AND is_trashed=0" if not sdk or sdk >= 30 else "is_pending=0"
        attempts.extend([("relative", "_id:volume_name:relative_path", where),
                         ("relative", "_id:volume_name:relative_path", ""),
                         ("path", "_id:relative_path", "")])
    attempts.extend([("legacy", "_id:_data", ""), ("count", "_id", "")])
    for mode, columns, where in attempts:
        cmd = f"content query --uri {uri(kind)} --projection {columns}"
        if where:
            cmd += " --where " + shlex.quote(where)
        # Stop on transport errors. Only retry incompatible provider projections.
        try:
            counts, sample = parse_media(adb.shell(cmd, timeout=120), mode)
        except ProjectionError:
            if mode == "count":
                raise
            continue
        return {"mode": mode, "count": sum(counts.values()), "filter": where or "provider_default"}, counts, sample


def album_summary(media, show_paths=False):
    keys = set().union(*(counter.keys() for counter in media.values()))
    albums = []
    for volume, path in sorted(keys):
        counts = {k: c[volume, path] for k, c in media.items()}
        if not path:
            category = "无路径"
        elif path.lower() in {"dcim/camera", "dcim/screenshots", "pictures/screenshots",
                              "dcim/screenrecords", "movies/screenrecords", "download",
                              "pictures/weixin", "pictures/qq", "dcim/screenrecordings"}:
            category = "常见来源"
        else:
            category = "待确认"
        if show_paths:
            safe = "".join(c if c.isprintable() else "?" for c in f"{volume}/{path}")
            print(f"  {category}  {safe}  图片 {counts.get('images', '?')}  视频 {counts.get('videos', '?')}")
        albums.append({"category": category, **counts})
    return albums


def sample_read(adb, kind, media_id):
    # Limit bytes on the device, keep them only in memory. Never pass a filename to the shell.
    limit = 4194304 if kind == "videos" else 65536
    cmd = f"content read --uri {uri(kind)}/{int(media_id)} 2>/dev/null | head -c {limit}"
    start = time.monotonic()
    data = adb.run("exec-out", cmd, timeout=25, binary=True)
    elapsed = max(time.monotonic() - start, 0.001)
    if not data or data.startswith((b"Error", b"usage:", b"Exception", b"/system/bin/", b"head:")):
        raise ProbeError("抽样读取不可用，可能受权限、文件状态或旧系统命令限制。")
    return {"bytes": len(data), "elapsed_ms": round(elapsed * 1000),
            "MiB_per_s": round(len(data) / 1048576 / elapsed, 2)}


def thumbnail_index(adb, kind, media_id):
    # This legacy table only reports cached entries, not loadThumbnail() support.
    table = "video" if kind == "videos" else "images"
    field = "video_id" if kind == "videos" else "image_id"
    output = adb.shell(f"content query --uri content://media/external/{table}/thumbnails "
                       f"--projection _id --where {field}={int(media_id)}")
    rows, _ = parse_media(output, "count")
    return bool(rows)
