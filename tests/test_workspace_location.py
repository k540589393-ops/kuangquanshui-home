import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from workspace_location import activate, active_root, location, prepare, inventory


class LocalWorkspace(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.old = active_root(self.home)
        for sub in ("workspace", "research", "tools", "state", "preview_world"):
            (self.old / sub).mkdir(parents=True)
        (self.old/"workspace/research").symlink_to("../research")
        (self.old/"tools/source.py").write_text("print(42)")
        (self.old/"preview_world/preview_registry.json").write_text(json.dumps({
            "previews":[{"capture_paths":{"main":str(self.old/"preview_world/test.png")}}]}))

    def test_snapshot_cutover(self):
        original = inventory(self.old)
        expected = prepare(self.old, self.home)
        self.assertEqual(active_root(self.home), self.old)
        root = activate(self.home, expected)
        self.assertEqual(root, location(self.home)/"resident")
        self.assertEqual(inventory(self.old), original)
        self.assertEqual(expected["tools/source.py"], original["tools/source.py"])
        self.assertEqual((root/"workspace/research").resolve(), root/"research")
        self.assertIn(str(root), (root/"preview_world/preview_registry.json").read_text())
        with self.assertRaises(FileExistsError):
            prepare(self.old, self.home)
        (root/"workspace").rename(root/"missing")
        with self.assertRaises(OSError):
            active_root(self.home)

    def test_local_execution_with_spaces_and_no_archive(self):
        import mac_workspace
        root = activate(self.home, prepare(self.old, self.home))
        self.old.rename(self.old.with_name("offline"))
        self.assertEqual(active_root(self.home), root)
        mac_workspace.workspace_write("hello.py", "print(42)", root)
        result = mac_workspace.workspace_run(["python3", "hello.py"], root=root)
        self.assertTrue(result["ok"], result.get("stderr"))
        self.assertEqual(result["stdout"].strip(), "42")
        self.assertFalse(self.old.exists())

    def test_links_and_stale_stage(self):
        link = self.old/"tools/link"
        link.symlink_to(self.home)
        with self.assertRaises(ValueError):
            prepare(self.old, self.home)
        link.unlink()
        expected = prepare(self.old, self.home)
        (location(self.home)/"resident/tools/source.py").write_text("changed")
        with self.assertRaises(ValueError):
            activate(self.home, expected)
        self.assertEqual(active_root(self.home), self.old)
