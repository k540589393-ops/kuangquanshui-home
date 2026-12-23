"""Chat pipeline tests use only a fresh household and an offline bridge."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
import dialogue_projects as chat
import home_rooms
from studio import primary

PROBE = """extends SceneTree
func _initialize():
    call_deferred("run")

func run():
    var m = load("res://scenes/Main.tscn").instantiate()
    root.add_child(m)
    current_scene = m
    m.autonomy.set_process(false)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    var start = m.character.global_position
    for check in [["--试用","离线回答"],["先等等","这次没有回复"],["异常","模型返回异常"]]:
        m.hud._chat_input.text = check[0]
        m.hud._submit_chat_input()
        var found := false
        for frame in 150:
            await create_timer(0.04).timeout
            m._refresh_dialogue_hud()
            if check[1] in m.hud._chat_messages_label.text:
                found = true
                break
        assert(found,check[1])
        assert(m.character.global_position==start and m.autonomy._pending_owner_event.is_empty())
    assert(m.http_bridge._handle_get_dialogue().messages.size()==4)
    print("CHAT_PANEL_OK")
    quit()
"""

FAKE = """
import json, sys
req = json.load(sys.stdin)
assert req['studio_global'] is True
text = req['user']['latest_owner_message']['text']
answer = {'--试用':{'should_reply':True,'reply_text':'离线回答'},
          '先等等':{'should_reply':False,'reply_text':''},'异常':{'other':1}}[text]
print(json.dumps({'ok':True,'data':answer}))
"""


class ChatTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base = self.root / "data"
        self.base.mkdir()
        self.config = self.base / "studio_primary.json"
        self.config.write_text(json.dumps(primary.SOURCE))

    def test_failure_does_not_imply_read_or_silence(self):
        with (
            patch.object(chat, "DATA_DIR", self.base),
            patch.object(
                chat.visitor_agency,
                "call_real_llm",
                side_effect=chat.visitor_agency.LLMCallError("private", error_category="timeout"),
            ) as model,
        ):
            result = chat.process_owner_message("private", self.base)
            self.assertFalse(result["ok"])
            self.assertEqual(model.call_count, 1)
            self.assertTrue(model.call_args.kwargs["studio_global"])
        msg = chat.list_dialogue(data_dir=self.base)[0]
        self.assertEqual(msg["chat_delivery"], "timeout")
        self.assertFalse(msg["read_by_ai"])
        self.assertNotIn("private", next((self.base / ".dialogue").iterdir()).read_text())

    def test_chat_shares_cooldown_without_standby_or_read_receipt(self):
        fault = chat.visitor_agency.LLMCallError("429", error_category="rate_limited", http_status=429)
        with patch.object(chat,"DATA_DIR",self.base), patch.object(
                chat.visitor_agency, "call_real_llm", side_effect=fault) as model:
            for _ in range(2):
                self.assertEqual(chat.process_owner_message("test", self.base)["error"], "cooling")
            self.assertEqual(model.call_count, 1)
            self.assertFalse(any(m["read_by_ai"] for m in chat.list_dialogue(data_dir=self.base)))
            (self.base/".primary_wait.json").unlink()
            (self.base/".studio_state.json").write_text('{"last_error_category":"rate_limited","consecutive_failures":8}')
            self.assertEqual(chat.process_owner_message("test", self.base)["error"], "cooling")
            self.assertEqual(model.call_count, 1)

    def test_withdrawn_primary_and_duplicate_text(self):
        def revoke(*args, **kwargs):
            self.config.unlink()
            return {"should_reply": True, "reply_text": "discard"}

        with (
            patch.object(chat, "DATA_DIR", self.base),
            patch.object(chat.visitor_agency, "call_real_llm", side_effect=revoke),
        ):
            self.assertFalse(chat.process_owner_message("same", self.base)["ok"])
        chat.process_owner_message("same", self.base, llm_callable=lambda *_: {"should_reply": False})
        rows = chat.list_dialogue(data_dir=self.base)
        self.assertNotEqual(rows[0]["message_id"], rows[1]["message_id"])
        self.assertEqual([m["chat_delivery"] for m in rows], ["unavailable", "silent"])

    def test_hud_to_child_process_and_back(self):
        root = self.root
        for name in ("scripts", "scenes", "shaders", "brain"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("project.godot", "icon.svg"):
            shutil.copyfile(ROOT / name, root / name)
        (root / "brain/llm_call.mjs").write_text(FAKE)
        seed = root / "seed.json"
        seed.write_text(json.dumps(home_rooms.example_layout()))
        config = self.config.read_bytes()
        self.config.unlink()
        self.base.rmdir()
        home_rooms.export_home(seed, self.base)
        self.config.write_bytes(config)
        (self.base / "brain_config.json").write_text('{"enabled":false}')
        (self.base / "integrations.json").write_text("{}")
        (root / "probe.gd").write_text(PROBE)
        env = {
            "HOME": str(root),
            "PATH": os.environ["PATH"],
            "TMPDIR": str(root),
            "KQS_NODE_BIN": sys.executable,
            "KQS_ROOM_URL": "http://127.0.0.1:1",
            "LANG": "en_US.UTF-8",
        }
        for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "1600"]):
            p = subprocess.run(
                ["godot", "--headless", *args],
                cwd=root,
                env=env,
                timeout=55,
                capture_output=True,
                text=True,
            )
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertNotIn("ERROR:", p.stderr, p.stderr)
        self.assertIn("CHAT_PANEL_OK", p.stdout)
        rows = chat.list_dialogue(data_dir=self.base)
        self.assertEqual(rows[1]["reply_to_message_id"], rows[0]["message_id"])
        self.assertEqual([m.get("chat_delivery") for m in rows], ["replied", None, "silent", "invalid"])
        self.assertFalse((self.base / "projects").exists())
