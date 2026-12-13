import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import publish_release as release


class ReleaseIntegrity(unittest.TestCase):
    tag = "v1.2.3"
    revision = "a" * 40

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        for name in release.BINARIES:
            data = name.encode()
            (self.directory / name).write_bytes(data)
            (self.directory / (name + ".sha256")).write_text(
                f"{hashlib.sha256(data).hexdigest()}  {name}\n", encoding="utf-8"
            )
        self.expected = release.verified_assets(self.directory)
        self.draft = {"id": 7, "tag_name": self.tag, "draft": True, "assets": []}
        self.assets = [{"name": name, "digest": value, "state": "uploaded"}
                       for name, value in self.expected.items()]

    def test_artifact_or_manifest_changed(self):
        name = release.BINARIES[0]
        manifest = self.directory / (name + ".sha256")
        original = manifest.read_text(encoding="utf-8")
        for invalid in [original.replace(name, "other.bin"), original + original]:
            with self.subTest(invalid=invalid):
                manifest.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    release.verified_assets(self.directory)
        manifest.write_text(original, encoding="utf-8")
        (self.directory / name).write_bytes(b"modified")
        with self.assertRaises(ValueError):
            release.verified_assets(self.directory)

    def test_draft_rejects_mismatched_or_unexpected_assets(self):
        for change in [{"digest": "wrong"}, {"state": "starter"}, {"name": "other.bin"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                release.draft_assets(dict(self.draft, assets=[self.assets[0] | change]),
                                     self.tag, self.expected)

    def test_source_and_remote_tag(self):
        ref = f"refs/tags/{self.tag}"
        for tag_object in [self.revision, "b" * 40]:
            with patch.object(release, "command", side_effect=[
                self.revision, tag_object, f"{tag_object}\t{ref}"
            ]):
                release.verify_tag(self.tag, self.revision)
        for responses in [["wrong"], [self.revision, self.revision, f"moved\t{ref}"]]:
            with patch.object(release, "command", side_effect=responses), self.assertRaises(ValueError):
                release.verify_tag(self.tag, self.revision)

    def exercise(self, responses):
        with patch.object(release, "command", side_effect=responses) as cmd, patch.object(release, "verify_tag"):
            release.publish(self.tag, self.revision, "owner/repo", self.directory)
            return [call.args for call in cmd.call_args_list]

    def test_new_release_publishes_after_all_uploads_verify(self):
        complete = dict(self.draft, assets=self.assets)
        calls = self.exercise(["[[]]", json.dumps(self.draft), "", json.dumps(complete), ""])
        self.assertIn("POST", calls[1])
        self.assertEqual(calls[2][:3], ("gh", "release", "upload"))
        self.assertEqual({Path(p).name for p in calls[2][6:]}, set(self.expected))
        self.assertIn("draft=false", calls[-1])

    def test_retry_uploads_only_missing_files(self):
        partial = dict(self.draft, assets=self.assets[1:])
        complete = dict(self.draft, assets=self.assets)
        calls = self.exercise([json.dumps([[partial]]), "", json.dumps(complete), ""])
        self.assertEqual([Path(p).name for p in calls[1][6:]], [self.assets[0]["name"]])
        self.assertIn("draft=false", calls[-1])

    def test_published_release_rejected_before_upload(self):
        published = dict(self.draft, draft=False)
        with self.assertRaisesRegex(ValueError, "still be a draft"):
            self.exercise([json.dumps([[published]])])

    def test_incomplete_upload_rejected_before_publish(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            self.exercise([json.dumps([[self.draft]]), "", json.dumps(self.draft)])


if __name__ == "__main__":
    unittest.main()
