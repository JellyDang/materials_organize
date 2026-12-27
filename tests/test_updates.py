import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from studio import installer, win_update
from studio.updates import (
    API,
    MAC,
    WIN,
    Asset,
    Cancelled,
    GitHub,
    GitHubRedirect,
    Release,
    UpdateError,
    select_release,
)
from studio.window import Window

PAYLOAD = b"sample update"
SHA = hashlib.sha256(PAYLOAD).hexdigest()
ASSET = Asset(MAC, 15, len(PAYLOAD), "sha256:" + SHA)
RELEASE = Release("0.4.0", "test", ASSET, None)


def release(version, **overrides):
    row = {
        "tag_name": version,
        "draft": False,
        "prerelease": False,
        "assets": [
            {"state": "uploaded", "name": MAC, "id": 15, "size": len(PAYLOAD), "digest": "sha256:" + SHA},
            {"state": "uploaded", "name": WIN, "id": 16, "size": 200},
        ],
    }
    row.update(overrides)
    return row


class GithubTests(unittest.TestCase):
    def test_versions_platform_and_stable_only(self):
        rows = [
            release("v0.9.0"),
            release("0.10.0"),
            release("v9.0.0", draft=True),
            release("v4.0.0-rc.1"),
            release("../../x"),
        ]
        best = select_release(rows, WIN, "0.3.0")
        self.assertEqual((best.version, best.asset.number), ("0.10.0", 16))
        self.assertEqual(select_release(rows, MAC, "0.3.0").asset, ASSET)
        self.assertIsNone(select_release(rows, None, "0.3.0").asset)
        self.assertIsNone(select_release(rows, WIN, "0.10.0"))
        self.assertIsNone(select_release(rows, MAC, "1.0.0"))
        with self.assertRaises(UpdateError):
            select_release([], MAC)

    def test_anonymous_access_and_safe_redirects(self):
        gh = GitHub()
        gh.opener.open = Mock(return_value=io.BytesIO(json.dumps([release("v4.0.0")]).encode()))
        self.assertEqual(gh.check().version, "4.0.0")
        req = gh.opener.open.call_args.args[0]
        self.assertTrue(req.full_url.startswith(API))
        self.assertFalse(req.has_header("Authorization"))
        redirect = GitHubRedirect().redirect_request(
            req, None, 302, "", {}, "https://release-assets.githubusercontent.com/test"
        )
        self.assertFalse(redirect.has_header("Authorization"))
        for url in ("http://github.com/update", "https://github.com.invalid/update"):
            with self.assertRaises(UpdateError):
                GitHubRedirect().redirect_request(Request(API), None, 302, "", {}, url)

    def test_preview_channel_includes_published_numeric_tags_only(self):
        rows = [release("v0.2.0", prerelease=True), release("v0.1.0"), release("v0.5.0", draft=True)]
        self.assertTrue(select_release(rows, MAC, "0.1.0").preview)
        self.assertIsNone(select_release(rows, MAC, "0.1.0", include_preview=False))
        self.assertIsNone(select_release(rows, MAC, "0.3.0"))
        with self.assertRaises(UpdateError):
            select_release(rows[:1], MAC, "0.1.0", include_preview=False)

    def test_network_errors_are_redacted(self):
        gh = GitHub()
        for err in (
            URLError("secret"),
            HTTPError(API, 404, "secret", {}, None),
            HTTPError(API, 401, "secret", {}, None),
        ):
            gh.opener.open = Mock(side_effect=err)
            with self.assertRaises(UpdateError) as caught:
                gh.check()
            self.assertNotIn("secret", str(caught.exception))

    @patch("studio.updates.target_package", return_value=MAC)
    def test_verified_download_and_manifest(self, _):
        gh = GitHub()
        sums = f"{SHA}  {MAC}\n".encode()
        gh.open = Mock(side_effect=[io.BytesIO(sums), io.BytesIO(PAYLOAD)])
        item = Release("0.4.0", "", ASSET, Asset("SHA256SUMS.txt", 17, len(sums)))
        report = Mock()
        with tempfile.TemporaryDirectory() as t:
            dest, digest = gh.download(item, t, threading.Event(), report)
            self.assertEqual((dest.read_bytes(), digest), (PAYLOAD, SHA))
            report.assert_called_with(len(PAYLOAD), len(PAYLOAD))
            self.assertEqual([call.args[0] for call in gh.open.call_args_list], [17, 15])

    def test_no_hash_or_conflicting_sums(self):
        gh = GitHub()
        with self.assertRaises(UpdateError):
            gh.expected_hash(Release("1.1.0", "", Asset(WIN, 1, 200), None))
        sums = f"{'0' * 64}  {MAC}\n".encode()
        gh.open = Mock(return_value=io.BytesIO(sums))
        with self.assertRaises(UpdateError):
            gh.expected_hash(Release("1.1.0", "", ASSET, Asset("SHA256SUMS.txt", 17, len(sums))))

    @patch("studio.updates.target_package", return_value=MAC)
    def test_cancel_truncate_corrupt_and_overflow_clean_up(self, _):
        gh = GitHub()
        with tempfile.TemporaryDirectory() as t:
            for data in (PAYLOAD[:-1], PAYLOAD + b"x", b"x" * len(PAYLOAD), PAYLOAD):
                gh.open = Mock(return_value=io.BytesIO(data))
                stop = threading.Event()

                def progress(*_, flag=stop, value=data):
                    if value == PAYLOAD:
                        flag.set()

                with self.assertRaises(Cancelled if data == PAYLOAD else UpdateError):
                    gh.download(RELEASE, t, stop, progress)
                self.assertFalse(any(p.is_file() for p in Path(t).rglob("*")))


class InstallerTests(unittest.TestCase):
    def test_package_paths_and_escaping_symlinks(self):
        for name in ("../escape", "runtime/../../file", "runtime/C:bad", "assets/dir\\bad", "reports/secret"):
            with zipfile.ZipFile(io.BytesIO(), "w") as z:
                z.writestr(name, b"data")
                with self.assertRaises(UpdateError):
                    installer.inspect_zip(z, False)
        with zipfile.ZipFile(io.BytesIO(), "w") as z:
            link = zipfile.ZipInfo(installer.APP + "/badlink")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(link, b"../../outside")
            with self.assertRaises(UpdateError):
                installer.inspect_zip(z, True)

    def test_changed_after_download_never_installs(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            app = root / installer.APP
            app.mkdir()
            source = root / MAC
            source.write_bytes(b"changed")
            with (
                patch.object(installer, "installation", return_value=app),
                patch.object(installer, "target_package", return_value=MAC),
                self.assertRaises(UpdateError),
            ):
                installer.stage_update((source, SHA), RELEASE, app)
            self.assertTrue(app.exists())
            self.assertFalse(list(root.glob(".materials-update-*")))

    def test_windows_replace_and_rollback_leave_other_files(self):
        for failed in (False, True):
            with tempfile.TemporaryDirectory() as t:
                root = Path(t)
                stage = root / "stage"
                new = stage / "new"
                new.mkdir(parents=True)
                for name in win_update.PARTS:
                    (root / name).write_text("old")
                    (new / name).write_text("new")
                marker = root / "personal.jpg"
                marker.write_bytes(b"unchanged")
                if failed:
                    with self.assertRaises(OSError):
                        win_update.swap(root, stage, Mock(side_effect=OSError()))
                else:
                    win_update.swap(root, stage, Mock())
                    self.assertEqual((stage / "previous" / "main.py").read_text(), "old")
                for name in win_update.PARTS:
                    self.assertEqual((root / name).read_text(), "old" if failed else "new")
                self.assertEqual(marker.read_bytes(), b"unchanged")

    def test_foreign_file_in_program_folder_blocks_swap(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for name in win_update.PARTS:
                if "." in name:
                    (root / name).touch()
                else:
                    (root / name).mkdir()
            win_update.check_install(root)
            (root / "assets" / "personal.jpg").touch()
            with self.assertRaises(ValueError):
                win_update.check_install(root)

    @unittest.skipUnless(sys.platform == "darwin", "macOS helper")
    def test_mac_swap_and_open_failure_recovery(self):
        for success in (True, False):
            with tempfile.TemporaryDirectory() as t:
                stage = Path(t) / "stage test"
                next_app = stage / "new" / installer.APP
                next_app.mkdir(parents=True)
                old = Path(t) / "old name.app"
                old.mkdir()
                (old / "version").write_text("old")
                (next_app / "version").write_text("new")
                script = installer.MAC_SWAP.replace('/usr/bin/open -n "$old"', "true" if success else "false")
                subprocess.run(
                    ["/bin/sh", "-c", script, "install", str(old), str(stage), "99999999"], check=False
                )
                self.assertEqual((old / "version").read_text(), "new" if success else "old")


class UpdateDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w = Window(True, Path(temp.name))
        self.w.timer.stop()
        self.u = self.w.updater
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.w.close()
        for pool in self.w.jobs.workers.values():
            pool.shutdown(wait=True)
        self.w.deleteLater()
        self.app.processEvents()

    def wait(self):
        for _ in range(100):
            if not self.u.task:
                return
            loop = QEventLoop()
            QTimer.singleShot(10, loop.quit)
            loop.exec()
        self.fail("update task timed out")

    def test_skip_auto_limit_and_manual_check(self):
        u = self.u
        with patch.object(GitHub, "check", return_value=RELEASE) as check:
            u.auto.setChecked(False)
            u.automatic()
            check.assert_not_called()
            u.auto.setChecked(True)
            u.automatic()
            self.wait()
            self.assertEqual(u.release, RELEASE)
            u.skip_version()
            u.automatic()
            check.assert_called_once()
            u.check(True)
            self.wait()
            self.assertIsNone(u.release)
            u.check()
            self.wait()
            self.assertEqual(u.release, RELEASE)

    def test_channel_choice_rechecks_and_persists(self):
        with patch.object(GitHub, "check", return_value=None) as check:
            self.assertTrue(self.u.preview.isChecked())
            self.u.preview.setChecked(False)
            self.wait()
            check.assert_called_once_with(include_preview=False)
            self.assertFalse(self.u.prefs.value("updates/preview", True, bool))
            self.assertEqual(self.u.status.text(), "已是最新版本")

    def test_processing_or_pending_queue_blocks_restart(self):
        u = self.u
        for flag in ("busy", "blocked", "editing", "moves", "scan_cancel"):
            with patch.object(self.w, flag, True), patch("studio.update_dialog.handoff") as install:
                u.install()
                install.assert_not_called()
                self.assertIn("请先结束", u.detail.text())
