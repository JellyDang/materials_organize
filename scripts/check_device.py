"""OPPO 手机只读兼容性检测。支持直接运行和 python -m 调用。"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

if __package__:
    from . import bridge
    from . import device_probe as probe
else:
    import bridge
    import device_probe as probe

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"images": "图片", "videos": "视频"}
MODES = {"relative": "存储卷和相对路径", "path": "相对路径", "legacy": "旧版文件路径", "count": "仅数量"}


def find_adb(explicit=None):
    name = "adb.exe" if os.name == "nt" else "adb"
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path.resolve()
        raise probe.ProbeError("指定的 ADB 路径不存在。")
    try:
        tool = bridge.bundled(ROOT)
    except OSError:
        raise probe.ProbeError("内置手机连接组件无法使用，请检查应用是否完整解压或被安全软件隔离。") from None
    if tool:
        return tool
    sdk_dirs = [ROOT, ROOT / ".tools"]
    for var in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        if os.environ.get(var):
            sdk_dirs.append(Path(os.environ[var]))
    sdk_dirs.extend([Path.home() / "Library/Android/sdk", Path.home() / "Android/Sdk",
                     Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Android/Sdk"])
    for base in sdk_dirs:
        path = base / "platform-tools" / name
        if path.is_file() and os.access(path, os.X_OK):
            return path.resolve()
    if sys.platform == "darwin":
        # Finder-launched apps normally do not inherit the user's Homebrew PATH.
        for prefix in ("/Applications/素材整理助手.app/Contents/Helpers", "/opt/homebrew/bin", "/usr/local/bin"):
            path = Path(prefix) / name
            if path.is_file() and os.access(path, os.X_OK):
                return path
    found = shutil.which(name)
    if found:
        return Path(found)
    destination = Path.home() / "Library/Android/sdk" if sys.platform == "darwin" else ROOT
    raise probe.ProbeError(
        "未找到 ADB。请下载对应系统的 SDK Platform-Tools 并将 platform-tools 目录放在 "
        f"{destination} 下。\nhttps://developer.android.com/tools/releases/platform-tools")


def inspect_device(adb, show_paths, sample):
    info = probe.identity(adb)
    report = {"device": info, "media": {}, "warnings": [], "write_test": "not_run"}
    for key, title in [("brand", "品牌"), ("market_name", "商品名"), ("model", "型号"),
                       ("android", "Android"), ("sdk", "API"), ("coloros", "ColorOS")]:
        print(f"  {title}  {info[key] or '未识别'}")
    if not info["coloros"]:
        report["warnings"].append("系统未提供可识别的 ColorOS 版本，按 Android API 和实际查询结果检测。")
    if not (info["model"] or info["market_name"]):
        report["warnings"].append("未识别手机型号。")
    try:
        report["galleries"] = probe.galleries(adb)
        if not report["galleries"]:
            report["warnings"].append("未匹配到已知相册包名。")
        for item in report["galleries"]:
            print(f"  相册应用  {item['package']}  {item['version'] or '版本未知'}")
    except probe.ProbeError as exc:
        report["warnings"].append(f"相册应用查询失败，{exc}")

    print("\n正在读取媒体库。大量素材可能需要一些时间。", flush=True)
    api = info["sdk"] or ""
    sdk = int(api) if api.isascii() and api.isdigit() else 0
    counters = {}
    for kind, label in LABELS.items():
        try:
            summary, counts, first = probe.scan_media(adb, kind, sdk)
        except probe.ProbeError as exc:
            report["warnings"].append(f"{label}查询失败，{exc}")
            continue
        counters[kind] = counts
        report["media"][kind] = summary
        print(f"  {label}  {summary['count']} 项（{MODES[summary['mode']]}）", flush=True)
        if counts and any(not path for _, path in counts):
            report["warnings"].append(f"部分{label}缺少路径，无法完整统计目录。")
        if first:
            try:
                cached = probe.thumbnail_index(adb, kind, first)
                summary["legacy_thumbnail_index"] = cached
                print(f"  {label}旧版缩略图索引  {'有样本记录' if cached else '未命中样本'}")
            except probe.ProbeError:
                summary["legacy_thumbnail_index"] = None
                print(f"  {label}旧版缩略图索引不可用")
            if sample:
                try:
                    reading = probe.sample_read(adb, kind, first)
                    summary["sample_read"] = reading
                    print(f"  {label}抽样读取  {reading['bytes']} 字节，耗时 {reading['elapsed_ms']} ms")
                except probe.ProbeError as exc:
                    report["warnings"].append(f"{label}抽样失败，{exc}")
    print("\n媒体目录（仅按存储位置分组，无法判断创建者）")
    report["directories"] = probe.album_summary(counters, show_paths)
    known = sum(row["category"] != "无路径" for row in report["directories"])
    if counters and not any(counters.values()):
        report["warnings"].append("未查到媒体记录，请确认已解锁手机并检查相册权限。")
    if counters:
        print(f"  识别到 {known} 个有媒体记录的目录。自建图集归属仍需核对。")
    else:
        print("  无法统计目录。")
    try:
        if adb.run("get-state").strip() != "device":
            raise probe.ProbeError("设备离线。")
    except probe.ProbeError:
        report["warnings"].append("检测结束前设备连接异常，建议重新连接后再检测。")
    report["status"] = "partial" if report["warnings"] else "ok"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="OPPO 真机兼容性检测，只读，不修改手机文件。")
    parser.add_argument("--adb", help="ADB 可执行文件的完整路径")
    parser.add_argument("--serial", help="指定 adb devices 中的设备序列号")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS", help="等待连接和授权的秒数")
    parser.add_argument("--show-paths", action="store_true", help="仅在本机终端显示目录名称")
    parser.add_argument("--sample-read", action="store_true", help="在内存抽样读取一张图片和一段视频的开头")
    parser.add_argument("--output", type=Path, help="指定新的 JSON 文件路径，不覆盖已有文件")
    args = parser.parse_args(argv)
    if args.wait < 0:
        parser.error("--wait 不能小于零")
    try:
        print("OPPO 真机兼容性检测 · 只读模式", flush=True)
        adb = probe.Adb(find_adb(args.adb))
        version = adb.run("version").splitlines()
        print(next((v for v in version if v.startswith("Version ")), "ADB 已就绪"), flush=True)
        adb.connect(args.serial, args.wait)
        print("\n手机已连接，正在识别设备。", flush=True)
        report = inspect_device(adb, args.show_paths, args.sample_read)
        now = datetime.now().astimezone()
        report["checked_at"] = now.isoformat(timespec="seconds")
        for message in report["warnings"]:
            print("  注意  " + message)
        print("\n本次未检测图集创建、移动或同步。旧版缩略图索引不能代表实际预览能力。")
        target = args.output or ROOT / "reports" / now.strftime("device_%Y%m%d_%H%M%S_%f.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        print(f"已生成报告（不含序列号、文件名和目录名）\n{target.resolve()}")
        return 2 if report["status"] == "partial" else 0
    except probe.ProbeError as exc:
        print(f"检测未完成。{exc}", file=sys.stderr)
    except FileExistsError:
        print("报告路径已存在，请更换 --output 文件名。", file=sys.stderr)
    except OSError as exc:
        print(f"无法保存报告，请检查磁盘空间和写入权限。{exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("\n已停止检测。", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    sys.exit(main())
