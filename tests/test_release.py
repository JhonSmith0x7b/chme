import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts.package import build
from scripts.publish import publish


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.package = build("v1.2.3", Path(temp.name))

    def test_tag_sets_manifest_version(self):
        with ZipFile(self.package) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["version"], "1.2.3")
            for entry in manifest["content_scripts"]:
                for script in entry["js"]:
                    self.assertTrue(archive.read(script))
            self.assertIsNone(archive.testzip())
        for tag in ["v01.2.3", "v65536.2.3", "v0.0.0", "v1.2.3-beta", "1.2.3"]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                build(tag, self.package.parent)

    @patch("scripts.publish.time.sleep")
    @patch("scripts.publish.request")
    def test_waits_for_upload(self, request, sleep):
        request.side_effect = [
            {"uploadState": "IN_PROGRESS"},
            {"lastAsyncUploadState": "SUCCEEDED"},
            {"state": "PENDING_REVIEW"},
        ]
        publish(self.package, "v1.2.3")
        self.assertEqual([c.args[0] for c in request.call_args_list], ["upload", "fetchStatus", "publish"])
        self.assertEqual(request.call_args_list[0].args[1], self.package.read_bytes())

    @patch("scripts.publish.time.sleep")
    @patch("scripts.publish.request")
    def test_unconfirmed_upload_never_submits(self, request, sleep):
        for response in [
            {"uploadState": "FAILED"}, {},
            {"uploadState": "SUCCEEDED", "crxVersion": "1.0.0"},
            {"uploadState": "IN_PROGRESS", "lastAsyncUploadState": "IN_PROGRESS"},
        ]:
            with self.subTest(response=response):
                request.reset_mock()
                request.return_value = response
                with self.assertRaises(SystemExit):
                    publish(self.package, "v1.2.3")
                self.assertNotIn("publish", [c.args[0] for c in request.call_args_list])
