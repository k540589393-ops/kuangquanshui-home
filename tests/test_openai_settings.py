"""Actual Godot settings, isolated HOME, local HTTP fixture, no household or credentials."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "brain"))
from studio import custom_api as api

PROBE = '''extends SceneTree

func _can_use_kitchen():
    return true

func _initialize():
    call_deferred("go")

func go():
    var panel = preload("res://scripts/ui/api_panel.gd").new()
    root.add_child(panel)
    panel.present(self)
    assert(not panel._saved.get("configured",false))
    assert(panel._test.disabled)
    panel._base.text = "http://127.0.0.1:PORT/v1"
    panel._model.text = "fixture/model"
    panel._key.text = "placeholder-token"
    panel._post()
    assert(panel._key.secret and panel._key.text.is_empty())
    assert(panel._saved.configured and not panel._test.disabled)
    panel.dismiss()
    panel.present(self)
    assert(panel._key.text.is_empty() and panel._model.text=="fixture/model")
    panel._check()
    assert(not panel._probe.is_empty() and panel._send.disabled)
    for _i in 100:
        await create_timer(0.1).timeout
        if panel._probe.is_empty():
            break
    assert(panel._hint.text.contains("连接成功"),panel._hint.text)
    panel.dismiss()
    print("SETTINGS_OK")
    quit()
'''


class Settings(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        self.root=self.home/"project"
        self.root.mkdir()
        self.received=[]
        self.code=200
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.received.append((self.path,self.headers.get("Authorization"),payload))
                self.send_response(outer.code)
                self.send_header("Location","http://127.0.0.1:1/redirect")
                self.end_headers()
                self.wfile.write(json.dumps({"choices":[{"message":{"content":json.dumps({"ok":True})}}]}).encode())
        server=HTTPServer(("127.0.0.1",0),Handler)
        self.port=server.server_port
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def test_desktop_to_loopback(self):
        p=self.root
        for f in ("scripts/ui/api_panel.gd","scripts/ui/foyer_panel.gd","scripts/integrations/lounge_store.gd",
                  "scripts/integrations/child_process.gd","brain/studio/custom_api.py",
                  "brain/home_storage.py","brain/visitor_agency.py"):
            (p/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/f,p/f)
        (p/"project.godot").write_text("config_version=5\n")
        (p/"probe.gd").write_text(PROBE.replace("PORT",str(self.port)))
        run=subprocess.run([os.getenv("GODOT_BIN","godot"),"--headless","--path",str(p),
                            "--script","probe.gd","--quit-after","1100"],cwd=p,
                           env=dict(HOME=str(self.home),PATH=os.environ["PATH"],TMPDIR=str(self.home)),
                           timeout=25,capture_output=True,text=True)
        self.assertNotIn("ERROR:",run.stderr,run.stderr)
        self.assertIn("SETTINGS_OK",run.stdout,run.stderr)
        self.assertEqual(len(self.received),1)
        url,bearer,payload=self.received[0]
        self.assertEqual((url,bearer,payload["model"]),("/v1/chat/completions","Bearer placeholder-token","fixture/model"))
        self.assertEqual(json.loads(payload["messages"][1]["content"]),{"ping":True})
        private=self.home/".kqs-home-private"
        self.assertEqual((private/"openai.json").stat().st_mode & 0o777,0o600)
        self.assertFalse((p/"data").exists())
        self.assertNotIn("placeholder-token",run.stdout+run.stderr)
        with patch.object(api,"ROOT",p),patch.object(api,"PRIVATE",private):
            cfg=api._config("openai.json")
            self.code=302
            with self.assertRaises(api.LLMCallError) as ctx:
                api._request(cfg,"ping",{},3)
            self.assertEqual(ctx.exception.http_status,302)
            self.assertNotIn("placeholder-token",str(ctx.exception))
            (private/"openai.json").chmod(0o644)
            with self.assertRaises(ValueError):
                api._config("openai.json")

    def test_endpoint(self):
        for url in ("http://example.invalid","https://a:b@host/","https://host?key=xx","file:///foo","https://host:66666"):
            with self.assertRaises(ValueError): api.endpoint(url)
        for suffix in ("","/v1","/v1/","/v1/chat/completions/"):
            self.assertEqual(api.endpoint("https://host"+suffix)[-1],"/v1/chat/completions")
        self.assertEqual(api.endpoint("http://127.0.0.1:11434/api/v1")[3],"/api/v1/chat/completions")
