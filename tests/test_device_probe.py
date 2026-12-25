import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import check_device as cli
from scripts import device_probe as probe


class DeviceTests(unittest.TestCase):
    def test_usb_only_and_multiple(self):
        out = ("List of devices attached\n192.168.0.5:5555 device\nemulator-5554 device\n"
               "adb-123-456._adb-tls-connect._tcp device\nOP123 unauthorized usb:2-1\n")
        devices = probe.device_list(out)
        self.assertEqual(probe.select_device(devices), ("OP123", "unauthorized"))
        devices["OP456"] = "device"
        with self.assertRaises(probe.ProbeError):
            probe.select_device(devices)
        self.assertEqual(probe.select_device(devices, "OP456"), ("OP456", "device"))

    def test_missing_offline_unauthorized(self):
        for line, hint in [("", "未检测"), ("A offline", "离线"), ("A unauthorized", "授权")]:
            adb = probe.Adb("adb")
            adb.run = Mock(return_value=line)
            with self.assertRaisesRegex(probe.ProbeError, hint):
                adb.connect(None, 0)

    @patch("scripts.device_probe.time.sleep")
    def test_authorize_during_wait(self, _):
        adb = probe.Adb("adb")
        adb.run = Mock(side_effect=["", "A unauthorized", "A device"])
        with redirect_stdout(io.StringIO()):
            adb.connect(None, 15)
        self.assertEqual(adb.serial, "A")

    def test_rom_detection(self):
        for props, expected in [
            ("ro.build.version.opporom=V11.1\nro.build.version.oplusrom=V16.0", "16.0"),
            ("ro.build.version.opporom=V7.2", "7.2"),
            ("ro.build.version.coloros=ColorOS 14.0", "14.0"),
            ("ro.build.version.oplusrom=unknown", None),
        ]:
            adb = Mock()
            adb.shell.return_value = "ro.product.vendor.model=OP-TEST\nro.build.version.release=16\n" + props
            data = probe.identity(adb)
            self.assertEqual(data["coloros"], expected)
            self.assertEqual(data["model"], "OP-TEST")
            self.assertNotIn("ro.serialno", adb.shell.call_args.args[0])

    def test_timeout(self):
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("adb", 1)):
            with self.assertRaisesRegex(probe.ProbeError, "超时"):
                probe.Adb("adb").run("devices")

    def test_read_limit(self):
        adb = Mock()
        adb.run.return_value = b"pixels"
        result = probe.sample_read(adb, "videos", "78")
        self.assertIn("/78 2>/dev/null | head -c 4194304", adb.run.call_args.args[1])
        self.assertEqual(result["bytes"], 6)
        self.assertNotIn("pixels", str(result))


class MediaTests(unittest.TestCase):
    def test_modern_paths_and_volumes(self):
        data = ("Row: 0 _id=20, volume_name=external_primary, relative_path=Pictures/猫, 狗/\n"
                "Row: 1 _id=21, volume_name=sd, relative_path=Pictures/猫, 狗/\n"
                "Row: 2 _id=22, volume_name=external_primary, relative_path=Pictures/猫, 狗/\n")
        counts, first = probe.parse_media(data, "relative")
        self.assertEqual(first, "20")
        self.assertEqual(counts["external_primary", "Pictures/猫, 狗"], 2)
        self.assertEqual(len(counts), 2)

    def test_sdk_29(self):
        adb = Mock()
        adb.shell.return_value = "No result found.\n"
        result, counts, first = probe.scan_media(adb, "images", 29)
        self.assertNotIn("is_trashed", adb.shell.call_args.args[0])
        self.assertEqual(result["count"], 0)
        self.assertFalse(counts)
        self.assertIsNone(first)

    def test_legacy_no_filename(self):
        adb = Mock()
        adb.shell.return_value = "Row: 0 _id=5, _data=/storage/emulated/0/DCIM/Camera/私密.jpg\n"
        summary, counts, _ = probe.scan_media(adb, "images", 24)
        self.assertEqual(summary["mode"], "legacy")
        self.assertEqual(counts["emulated/0", "DCIM/Camera"], 1)
        self.assertNotIn("私密", str(counts))
        self.assertEqual(adb.shell.call_count, 1)

    def test_downgrade_to_count(self):
        adb = Mock()
        adb.shell.side_effect = [probe.ProjectionError("bad column"), "Error", "Error", "Error", "Row: 0 _id=3"]
        summary, counts, _ = probe.scan_media(adb, "videos", 0)
        self.assertEqual(summary["mode"], "count")
        self.assertEqual(counts["unknown", ""], 1)

    def test_denied_and_truncated(self):
        adb = Mock()
        adb.shell.return_value = "Error while accessing provider:media\njava.lang.SecurityException: denied"
        with self.assertRaisesRegex(probe.ProbeError, "拒绝"):
            probe.scan_media(adb, "images", 35)
        self.assertEqual(adb.shell.call_count, 1)
        for data in ("Row: 0 _id=5\nRow: 2 _id=7", "", "Row: 0 _id=5\nerror"):
            with self.assertRaises(probe.ProjectionError):
                probe.parse_media(data, "count")

    def test_partial_media_failure(self):
        adb = Mock()
        adb.shell.side_effect = ["ro.product.model=OPTEST", "", "No result found.",
                                 probe.ProbeError("离线")]
        adb.run.side_effect = probe.ProbeError("断开")
        with redirect_stdout(io.StringIO()):
            report = cli.inspect_device(adb, False, False)
        self.assertEqual(report["status"], "partial")
        self.assertNotIn("videos", report["media"])
        self.assertIn("images", report["media"])
        self.assertIn("连接异常", str(report["warnings"]))


class CommandTests(unittest.TestCase):
    def test_real_command_builder_and_report(self):
        def fake_adb(args, **kw):
            self.assertNotIn("shell", kw)
            op = args[-1]
            if op == "version":
                out = "Version 37"
            elif op == "-l":
                out = "SERIAL_PRIVATE device usb:1-2"
            else:
                self.assertEqual(args[1:3], ["-s", "SERIAL_PRIVATE"])
                if op.startswith("for k in "):
                    out = ("ro.product.brand=OPPO\nro.product.model=PKXX\nro.build.version.sdk=36\n"
                           "ro.build.version.oplusrom=V16.0\nro.vendor.oplus.market.name=OPPO Test")
                elif op == "pm list packages gallery; pm list packages com.google.android.apps.photos":
                    out = "package:com.coloros.gallery3d\npackage:private.package"
                elif op.startswith("dumpsys package com.coloros.gallery3d"):
                    out = "  versionName=16.0.1"
                elif op.startswith("content query ") and "/thumbnails" in op:
                    out = "No result found."
                elif op.startswith("content query "):
                    self.assertIn("--where 'is_pending=0 AND is_trashed=0'", op)
                    out = "Row: 0 _id=33, volume_name=external_primary, relative_path=Pictures/私人图集/"
                elif op == "get-state":
                    out = "device"
                else:
                    self.fail(f"Unexpected command {args}")
            return subprocess.CompletedProcess(args, 0, (out + "\r\n").encode(), b"")

        with tempfile.TemporaryDirectory() as temp, patch("subprocess.run", side_effect=fake_adb):
            target = Path(temp) / "检测.json"
            args = ["--adb", __file__, "--output", str(target), "--show-paths"]
            console = io.StringIO()
            with redirect_stdout(console), redirect_stderr(console):
                self.assertEqual(cli.main(args), 0)
                self.assertEqual(cli.main(args), 1)
            report = target.read_text(encoding="utf-8")
            self.assertIn("私人图集", console.getvalue())
            for secret in ("私人图集", "SERIAL_PRIVATE", "private.package"):
                self.assertNotIn(secret, report)
            data = json.loads(report)
            self.assertEqual(data["galleries"][0]["version"], "16.0.1")
            self.assertEqual(data["directories"], [{"category": "待确认", "images": 1, "videos": 1}])
            self.assertEqual(data["write_test"], "not_run")


class WindowsSetupTests(unittest.TestCase):
    def test_invalid_download_is_rejected(self):
        from scripts import windows_start
        with tempfile.TemporaryDirectory() as temp, patch("urllib.request.urlopen", return_value=io.BytesIO(b"bad")):
            with self.assertRaisesRegex(OSError, "校验失败"):
                windows_start.install(Path(temp))
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_no_overwrite(self):
        from scripts import windows_start
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "platform-tools").mkdir()
            with self.assertRaisesRegex(OSError, "不会覆盖"):
                windows_start.install(Path(temp))
