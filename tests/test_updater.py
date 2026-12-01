import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import updater as u


class Updates(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve() / "install"
        self.stage = Path(self.temp.name).resolve() / "stage"
        self.folder.mkdir()
        self.stage.mkdir()
        self.old = self.folder / "TokenFarm_v0.9.0.exe"
        self.old.write_bytes(b"old")
        self.manifest = {"version": "1.0.0", "files": {
            "app": {"name": "TokenFarm_v1.0.0.exe", "sha256": hashlib.sha256(b"new").hexdigest()},
            "test": {"name": "Test-Telegram.cmd", "sha256": hashlib.sha256(b"new test").hexdigest()}}}
        (self.stage / "TokenFarm_v1.0.0.exe").write_bytes(b"new")
        (self.stage / "Test-Telegram.cmd").write_bytes(b"new test")

    def test_only_existing_components_change(self):
        (self.folder / "settings.json").write_text("settings")
        plan = u.plan_changes(self.folder, self.old, self.manifest)
        u.apply_changes(self.folder, self.stage, plan)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()),
                         ["TokenFarm_v1.0.0.exe", "settings.json"])

    def test_update_existing_test_and_remove_retired_files(self):
        (self.folder / "Test-Telegram.cmd").write_text("old test")
        (self.folder / "telegram-relay.json").write_text("old config")
        u.apply_changes(self.folder, self.stage, u.plan_changes(self.folder, self.old, self.manifest))
        self.assertEqual((self.folder / "Test-Telegram.cmd").read_text(), "new test")
        self.assertFalse((self.folder / "telegram-relay.json").exists())

    def test_retired_env_only_removed_if_it_matches_previous_distribution(self):
        env = self.folder / ".env"
        env.write_bytes(b"packaged config")
        self.manifest["retired_files"] = {".env": [u.sha256(env)]}
        self.manifest["files"]["new_optional"] = {"name": "new-optional.txt", "sha256": "0"*64}
        u.validate_manifest(self.manifest)
        plan = u.plan_changes(self.folder, self.old, self.manifest)
        self.assertIn(".env", [change["old"] for change in plan])
        env.write_bytes(b"user config")
        plan = u.plan_changes(self.folder, self.old, self.manifest)
        self.assertNotIn(".env", [change["old"] for change in plan])
        u.apply_changes(self.folder, self.stage, plan)
        self.assertEqual(env.read_bytes(), b"user config")
        self.assertFalse((self.folder / "new-optional.txt").exists())

    def test_removed_component_is_deleted(self):
        (self.folder / "Test-Telegram.cmd").write_text("old test")
        self.manifest["files"].pop("test")
        u.apply_changes(self.folder, self.stage, u.plan_changes(self.folder, self.old, self.manifest))
        self.assertFalse((self.folder / "Test-Telegram.cmd").exists())

    def test_corrupted_payload_does_not_modify_installation(self):
        (self.stage / "TokenFarm_v1.0.0.exe").write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            u.apply_changes(self.folder, self.stage, u.plan_changes(self.folder, self.old, self.manifest))
        self.assertEqual(self.old.read_bytes(), b"old")

    def test_partial_failure_rolls_back(self):
        (self.folder / "Test-Telegram.cmd").write_text("old test")
        plan = u.plan_changes(self.folder, self.old, self.manifest)
        original = u.shutil.copy2
        def fail(source, dest):
            if Path(source) == self.stage / "Test-Telegram.cmd":
                Path(dest).write_text("partial")
                raise OSError("disk failure")
            return original(source, dest)
        with patch.object(u.shutil, "copy2", side_effect=fail), self.assertRaises(OSError):
            u.apply_changes(self.folder, self.stage, plan)
        self.assertEqual(self.old.read_bytes(), b"old")
        self.assertEqual((self.folder / "Test-Telegram.cmd").read_text(), "old test")
        self.assertFalse((self.folder / "TokenFarm_v1.0.0.exe").exists())

    def test_manifest_rejects_paths_and_external_assets(self):
        self.manifest["files"]["app"]["name"] = "../escape.exe"
        with self.assertRaises(ValueError):
            u.validate_manifest(self.manifest)
        with self.assertRaises(ValueError):
            u.release_url("https://github.com/other/repo/releases/download/a.exe")


if __name__ == "__main__":
    unittest.main()
