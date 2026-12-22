"""Run the offline suite in a disposable HOME, then check a standalone Godot room."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    # The Seatbelt tests put probe files in PROJECT_ROOT.parent/backups.
    # Keep both the project and those files inside the same temporary HOME.
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        project = home / "room"
        for directory in ("brain", "tests", "scenes", "scripts", "shaders"):
            if (ROOT / directory).exists():
                shutil.copytree(ROOT / directory, project / directory,
                                ignore=shutil.ignore_patterns("__pycache__"))
        for fname in ("project.godot", "icon.svg", "AI_DEV_GUIDE.md"):
            if (ROOT / fname).exists():
                shutil.copyfile(ROOT / fname, project / fname)
        (project / "data").mkdir()
        (project / "data/room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "LANG": "en_US.UTF-8",
               "KQS_ROOM_URL": "http://127.0.0.1:1"}
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                       cwd=project, env=env, check=True)
    subprocess.run([sys.executable, "-B", str(ROOT / "tests/check_room_roundtrip.py")], check=True)


if __name__ == "__main__":
    main()
