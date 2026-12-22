"""A disposable Godot parent with harmless children only. No room, model or bridge."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/integrations/child_process.gd"

PROBE = r'''extends SceneTree
const ChildProcess := preload("res://child_process.gd")

func _initialize() -> void:
	call_deferred("_run")

func _run() -> void:
	paused = true
	# A non-watched control must remain ours to collect independently.
	var control := OS.create_process("/usr/bin/true", PackedStringArray())
	var slow := ChildProcess.launch(self, "/bin/sleep", PackedStringArray(["1.6"]))
	assert(control > 0 and slow > 0)
	var watched := [slow]
	for batch in 2:
		for i in 8:
			var program := "/usr/bin/false" if i % 2 else "/usr/bin/true"
			var pid := ChildProcess.launch(self, program, PackedStringArray())
			assert(pid > 0)
			watched.append(pid)
		if batch == 0:
			print("START ", JSON.stringify([control, watched]))
			await create_timer(1.2, true, false, true).timeout
	await create_timer(1.6, true, false, true).timeout
	print("END ", JSON.stringify([control, watched]))
	# Keep the parent alive while Python checks the kernel's process table.
	while not FileAccess.file_exists("res://checked"):
		await create_timer(0.05, true, false, true).timeout
	OS.is_process_running(control)
	quit()
'''


def children(pid):
    output = subprocess.check_output(
        ["/bin/ps", "-axo", "pid=,ppid=,stat="], text=True, timeout=4)
    return {int(child): state for child, parent, state in
            (line.split() for line in output.splitlines()) if int(parent) == pid}


class ChildProcessTests(unittest.TestCase):
    def test_only_helper_launches_children(self):
        for path in (ROOT / "scripts").rglob("*.gd"):
            if path != HELPER:
                self.assertNotIn("OS.create_process(", path.read_text(), str(path))

    @unittest.skipUnless(sys.platform == "darwin", "macOS child reaping")
    def test_nonblocking_reap_while_paused(self):
        import json
        import time

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copyfile(HELPER, root / HELPER.name)
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="ExitProbe"\n')
            (root / "probe.gd").write_text(PROBE)
            log = root / "output"
            with log.open("w") as stream, subprocess.Popen(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", tmp,
                 "--script", "probe.gd"], cwd=tmp, stdout=stream, stderr=subprocess.STDOUT,
                env={"HOME": tmp, "PATH": os.environ["PATH"], "TMPDIR": tmp},
            ) as parent:
                try:
                    for mark in ("START ", "END "):
                        deadline = time.monotonic() + 12
                        while time.monotonic() < deadline and parent.poll() is None:
                            records = [s for s in log.read_text().splitlines() if s.startswith(mark)]
                            if records:
                                break
                            time.sleep(0.03)
                        else:
                            self.fail(log.read_text())
                        control, watched = json.loads(records[-1][len(mark):])
                        states = children(parent.pid)
                        if mark == "START ":
                            # The delayed process was not waited on synchronously.
                            self.assertIn(watched[0], states)
                            self.assertFalse(states[watched[0]].startswith("Z"))
                        else:
                            self.assertEqual(len(watched), 17)
                            self.assertTrue(states.get(control, "").startswith("Z"), states)
                            self.assertFalse(set(states).intersection(watched), states)
                finally:
                    (root / "checked").touch()
                    try:
                        parent.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        parent.kill()
                        parent.wait()
                self.assertEqual(parent.returncode, 0, log.read_text())
                self.assertNotIn("SCRIPT ERROR", log.read_text())


if __name__ == "__main__":
    unittest.main()
