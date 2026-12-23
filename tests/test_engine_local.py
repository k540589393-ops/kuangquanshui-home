"""Only synthetic files and a disposable HOME. No credentials or requests."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import visitor_agency

ROOT = Path(__file__).resolve().parents[1]


class LocalEngine(unittest.TestCase):
    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            shared = home/"Documents/deepseek-harness/default-workspace/persona-engine/src"
            shared.mkdir(parents=True)
            (shared/"llm.js").write_text("export {tag} from './workbuddy-pool.js'")
            (shared/"workbuddy-pool.js").write_text("export const tag = 74")
            (shared/".env").write_text("NEVER COPY")
            script = (ROOT/"brain/persona_engine.mjs").read_text()
            for name in ("llm.js", "workbuddy-pool.js"):
                old = script.split(f"'{name}': '")[1].split("'")[0]
                script = script.replace(old, hashlib.sha256((shared/name).read_bytes()).hexdigest())
            (home/"engine.mjs").write_text(script)

            def run(command):
                return subprocess.run(["node", "--input-type=module", "-e",
                    "import {installRuntime,loadPersonaEngine} from './engine.mjs';" + command],
                    cwd=home, env={"HOME":folder, "PATH":os.environ["PATH"]}, text=True,
                    capture_output=True,timeout=6)

            self.assertEqual(run("installRuntime();installRuntime()").returncode, 0)
            runtime = next((home/"Library/Application Support/KuangquanshuiHome").glob("engine-*"))
            self.assertEqual(sorted(x.name for x in runtime.iterdir()), ["llm.js","workbuddy-pool.js"])
            shared.rename(home/"offline")
            result = run("console.log((await loadPersonaEngine()).tag)")
            self.assertEqual(result.stdout.strip(),"74",result.stderr)
            (runtime/"llm.js").write_text("export const tag = 1")
            self.assertNotEqual(run("await loadPersonaEngine()").returncode,0)

    def test_auxiliary_backoff(self):
        from studio import primary
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base/"studio_primary.json").write_text(json.dumps(primary.SOURCE))
            for count in (1,0):
                (base/".studio_state.json").write_text(json.dumps(dict(consecutive_failures=count)))
                if count:
                    with self.assertRaises(OSError):
                        primary.auxiliary_route(base)
                else:
                    self.assertEqual(primary.auxiliary_route(base), ["--studio-global"])

    def test_read_error(self):
        raw="Unknown system error -11: Unknown system error -11, read"
        self.assertEqual(visitor_agency.parse_llm_bridge_error(raw,"",1)["error_category"],"service_unavailable")
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/"Documents/deepseek-harness/default-workspace/persona-engine/src"
            source.mkdir(parents=True)
            (source/"workbuddy-pool.js").write_text("export const stub=1")
            (source/"llm.js").write_text(f"throw Error({json.dumps(raw)})")
            result=subprocess.run(["node",str(ROOT/"brain/llm_call.mjs")], input="{}",text=True,
                env={"HOME":folder,"PATH":os.environ["PATH"]},capture_output=True,timeout=6)
            self.assertEqual(json.loads(result.stderr)["error_category"],"service_unavailable")
