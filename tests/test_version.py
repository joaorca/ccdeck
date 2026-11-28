"""The version in package/metadata.json must match the first release entry of CHANGELOG.md."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"\d+\.\d+\.\d+")


class VersionTest(unittest.TestCase):
    def metadata_version(self):
        data = json.loads((ROOT / "package" / "metadata.json").read_text(encoding="utf-8"))
        return data["KPlugin"]["Version"]

    def changelog_version(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        match = re.search(r"^## \[(\d+\.\d+\.\d+)\]", text, re.MULTILINE)
        self.assertIsNotNone(match, "CHANGELOG.md has no '## [X.Y.Z]' entry")
        return match.group(1)

    def test_metadata_version_is_semver(self):
        self.assertRegex(self.metadata_version(), r"^\d+\.\d+\.\d+$")

    def test_changelog_first_entry_is_semver(self):
        self.assertRegex(self.changelog_version(), r"^\d+\.\d+\.\d+$")

    def test_metadata_matches_first_changelog_entry(self):
        self.assertEqual(self.metadata_version(), self.changelog_version())


if __name__ == "__main__":
    unittest.main()
