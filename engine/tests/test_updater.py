"""Updater, against a stand-in GitHub: nothing is downloaded for real."""

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitab import paths, updater

GOOD = b"setup program bytes" * 100 + b"index" + b"KCSETUP1"


class FakeGitHub:
    def __init__(self, body=GOOD, digest=None, url=None, name="Kitab.Clipper.Setup.1.2.0.exe"):
        self.body = body
        self.release = {
            "tag_name": "v1.2.0",
            "published_at": "2026-12-10T10:00:00Z",
            "body": "What is new",
            "assets": [{
                "name": name,
                "size": len(body),
                "digest": digest if digest is not None else "sha256:" + hashlib.sha256(body).hexdigest(),
                "browser_download_url": url or f"{updater.DOWNLOAD_PREFIX}v1.2.0/{name}",
            }],
        }
        self.urls = []

    def __call__(self, request, timeout=None):
        self.urls.append(request.full_url)
        if request.full_url == updater.LATEST:
            return io.BytesIO(json.dumps(self.release).encode())
        return io.BytesIO(self.body)


class Updater(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        for name, value in (("DATA", tmp / "data"), ("ROOT", tmp)):
            p = mock.patch.object(paths, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.tmp = tmp

    def test_check_compares_versions(self):
        info = updater.check("1.0.1", opener=FakeGitHub())
        self.assertTrue(info["newer"])
        self.assertEqual(info["latest"], "1.2.0")
        self.assertTrue(info["checkable"])
        self.assertFalse(info["installed"])  # no remover beside it: a project-folder copy
        self.assertFalse(updater.check("1.2.0", opener=FakeGitHub())["newer"])
        self.assertFalse(updater.check("1.10.0", opener=FakeGitHub())["newer"])  # 1.10 is newer than 1.2

    def test_download_checks_and_keeps_the_file(self):
        got = updater.download("1.0.1", opener=FakeGitHub())
        path = Path(got["path"])
        self.assertEqual(path.name, "Kitab Clipper Setup 1.2.0.exe")
        self.assertEqual(path.read_bytes(), GOOD)

    def test_wrong_checksum_is_deleted(self):
        gh = FakeGitHub(digest="sha256:" + "0" * 64)
        with self.assertRaisesRegex(updater.UpdateError, "checksum"):
            updater.download("1.0.1", opener=gh)
        self.assertEqual(list(updater.updates_dir().glob("*")), [])

    def test_not_a_setup_file_is_deleted(self):
        with self.assertRaisesRegex(updater.UpdateError, "not a Kitab Clipper Setup"):
            updater.download("1.0.1", opener=FakeGitHub(body=b"something else entirely"))
        self.assertEqual(list(updater.updates_dir().glob("*")), [])

    def test_refuses_without_checksum_or_from_elsewhere(self):
        with self.assertRaisesRegex(updater.UpdateError, "no checksum"):
            updater.download("1.0.1", opener=FakeGitHub(digest=""))
        elsewhere = FakeGitHub(url="https://example.com/Kitab.Clipper.Setup.1.2.0.exe")
        with self.assertRaisesRegex(updater.UpdateError, "no Setup file"):
            updater.check("1.0.1", opener=elsewhere)
        self.assertFalse(any("example.com" in u for u in elsewhere.urls))

    def test_no_download_when_already_newest(self):
        gh = FakeGitHub()
        with self.assertRaisesRegex(updater.UpdateError, "already the newest"):
            updater.download("1.2.0", opener=gh)
        self.assertEqual(gh.urls, [updater.LATEST])


if __name__ == "__main__":
    unittest.main()
