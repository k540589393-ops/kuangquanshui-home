"""Run on macOS in a fresh project. Only the test's own viewport is read."""
import subprocess
import shutil
import tempfile
from pathlib import Path

from facility_home import setup

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    _, env, *_ = setup(root, "", "")
    native = Path(__file__).resolve().parents[1]/"native"
    (root/"native/bin").mkdir(parents=True)
    shutil.copy(native/"mac_wallpaper_bridge.gdextension",root/"native")
    subprocess.run(["clang++","-std=c++17","-dynamiclib","-fobjc-arc","-framework","Cocoa","-framework","CoreGraphics",
                    native/"src/mac_wallpaper_bridge.mm","-o",root/"native/bin/libmac_wallpaper_bridge.macos.dylib"],check=True)
    script = Path(__file__).with_name("desktop_window.gd")
    (root/script.name).write_bytes(script.read_bytes())
    result = subprocess.run(["godot","--resolution","32x32","--position","-4000,-4000","--script",script.name],
                            env=env, cwd=root, capture_output=True, text=True, timeout=20)
    print(result.stdout, result.stderr)
    assert result.returncode==0 and "ERROR:" not in result.stdout+result.stderr
