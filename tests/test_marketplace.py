import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import marketplace


class MarketplaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.index = Path(self.temp.name) / "community-skills.json"
        self.patch = patch.object(marketplace, "COMMUNITY_INDEX", self.index)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def tearDown(self):
        self.temp.cleanup()

    def test_catalogue_rejects_unsafe_entries(self):
        self.index.write_text(json.dumps([
            {"name": "safe-skill", "description": "Safe example", "repo": "owner/repo",
             "path": "skills/safe-skill/SKILL.md", "ref": "main"},
            {"name": "../bad", "description": "Bad", "repo": "owner/repo",
             "path": "../SKILL.md", "ref": "main"},
            {"name": "bad-ref", "description": "Bad", "repo": "owner/repo",
             "path": "SKILL.md", "ref": "../main"}
        ]), encoding="utf-8")
        items = marketplace.load_community_skills()
        self.assertEqual([item["name"] for item in items], ["safe-skill"])

    def test_catalogue_reports_invalid_json_and_non_array_root(self):
        for raw, message in [("[", "Cannot read community catalogue"), ("{}", "JSON array")]:
            with self.subTest(raw=raw):
                self.index.write_text(raw, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    marketplace.load_community_skills()

    def test_catalogue_keeps_first_valid_entry_for_each_name(self):
        skill = {"name": "demo", "description": "A demo", "repo": "owner/repo",
                 "path": "skills/demo/SKILL.md"}
        entries = [None, "demo", 42, [], dict(skill, description="  "), skill,
                   dict(skill, repo="other/repo"), dict(skill, name="another")]
        self.index.write_text(json.dumps(entries), encoding="utf-8")
        items = marketplace.load_community_skills()
        self.assertEqual([item["name"] for item in items], ["demo", "another"])
        self.assertEqual(items[0]["repo"], "owner/repo")
        self.assertEqual(items[0]["ref"], "main")

    def test_catalogue_skips_invalid_fields_independently(self):
        skill = {"name": "demo", "description": "A demo", "repo": "owner/repo",
                 "path": "skills/demo/SKILL.md", "ref": "main"}
        for field, value in [
            ("repo", "owner"), ("repo", "/repo"), ("repo", "owner/"),
            ("repo", "owner/a/b"), ("repo", "owner/bad repo"),
            ("description", ""), ("description", "  "), ("ref", ""),
            ("path", "/skills/demo/SKILL.md"), ("path", "skills/../SKILL.md"),
        ]:
            with self.subTest(field=field, value=value):
                entries = [dict(skill, **{field: value}), dict(skill, name="valid")]
                self.index.write_text(json.dumps(entries), encoding="utf-8")
                items = marketplace.load_community_skills()
                self.assertEqual([item["name"] for item in items], ["valid"])

    def test_search_matches_all_terms(self):
        self.index.write_text(json.dumps([
            {"name": "game-art", "description": "Create game character art",
             "repo": "owner/repo", "path": "skills/game-art/SKILL.md", "ref": "main"}
        ]), encoding="utf-8")
        with patch.object(marketplace.tuner, "discover_skills", return_value=[]):
            self.assertEqual(len(marketplace.search_skills("game character")), 1)
            self.assertEqual(marketplace.search_skills("game finance"), [])

    def test_remote_skill_frontmatter_is_checked(self):
        item = {"name": "remote-skill", "repo": "owner/repo",
                "path": "skills/remote-skill/SKILL.md", "ref": "main"}
        response = type("Response", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: None,
            "read": lambda self, size: (
                b"---\nname: remote-skill\ndescription: Remote example\n---\n\n# Skill\n"
            )
        })()
        with patch.object(marketplace.urllib.request, "urlopen", return_value=response):
            self.assertIn("# Skill", marketplace.fetch_community_skill(item))

    def test_remote_skill_size_boundary_and_encoding(self):
        item = {"name": "demo", "repo": "owner/repo", "path": "SKILL.md", "ref": "main"}
        header = b"---\nname: demo\ndescription: A demo\n---\n"
        limit = header.ljust(marketplace.MAX_SKILL_BYTES, b"x")
        with patch.object(marketplace.urllib.request, "urlopen", return_value=io.BytesIO(limit)):
            self.assertEqual(marketplace.fetch_community_skill(item), limit.decode("utf-8"))
        for content, message in [(limit + b"x", "safety limit"), (header + b"\xff", "UTF-8")]:
            with self.subTest(message=message):
                with patch.object(marketplace.urllib.request, "urlopen", return_value=io.BytesIO(content)):
                    with self.assertRaisesRegex(ValueError, message):
                        marketplace.fetch_community_skill(item)

    def test_remote_skill_with_wrong_name_is_rejected(self):
        item = {"name": "expected-name", "repo": "owner/repo",
                "path": "skills/expected-name/SKILL.md", "ref": "main"}
        response = type("Response", (), {
            "__enter__": lambda self: self,
            "__exit__": lambda self, *args: None,
            "read": lambda self, size: (
                b"---\nname: other-name\ndescription: Remote example\n---\n\n# Skill\n"
            )
        })()
        with patch.object(marketplace.urllib.request, "urlopen", return_value=response):
            with self.assertRaises(ValueError):
                marketplace.fetch_community_skill(item)


if __name__ == "__main__":
    unittest.main()
