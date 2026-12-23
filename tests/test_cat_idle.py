"""Synthetic choices and model transport only. No call to a real account or home."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_room_freedom import RoomFixture
from studio import planning

ROOT = Path(__file__).resolve().parents[1]


class Planning(RoomFixture):
    def test_history_is_not_an_active_target(self):
        event = dict(event_id="visit", object_id="sunny_cat", requested="watch_cat",
                     actual="watch_cat", status="completed", ended="2026-12-22T04:41:52")
        state = dict(self.state(), current_item_id="sunny_cat", current_pose="watch_cat",
                     current_activity="看小橘猫", last_completed={**event, "item":"sunny_cat"},
                     last_execution_fact=event)
        def view():
            return planning.build_payload(base_dir=self.base, ws_root=self.base.parent/"ws",
                now_iso="2026-12-22T04:55:00", room_state=state,
                layout=state["room_layout"], active_project={}, current_canvas={})
        with patch.object(planning.home_life, "load_recent_local_experiences", return_value=[event]), \
                patch.object(planning, "_build_relevant_memories", wraps=planning._build_relevant_memories) as recall:
            quiet = view()
            self.assertEqual(quiet["current_item_id"], "")
            self.assertEqual(quiet["current_pose"], "idle")
            self.assertEqual(quiet["current_activity"], "")
            self.assertFalse(quiet["activity_in_progress"])
            self.assertEqual(state["current_pose"], "watch_cat")
            facts = quiet["recent_room_facts"]
            self.assertEqual(facts["last_execution_fact"]["requested"], "watch_cat")
            self.assertEqual(facts["last_completed"]["same_as"], "last_execution_fact")
            self.assertEqual(facts["recent_local_experiences"][0]["same_as"], "last_execution_fact")
            self.assertFalse(facts["relevant_to_current_item"])
            self.assertEqual(recall.call_args.args[2:4], ("", {}))
            self.assertTrue(any(r.get("event_id") == "visit" and r.get("actual") == "watch_cat"
                                for r in facts["relevant_memories"]))
            state["activity_in_progress"] = True
            state["last_completed"]["event_id"] = "another"
            active = view()
            self.assertEqual(active["current_pose"], "watch_cat")
            self.assertEqual(active["recent_room_facts"]["last_completed"]["event_id"], "another")
            self.assertTrue(active["recent_room_facts"]["relevant_to_current_item"])
            self.assertEqual(recall.call_args.args[2], "sunny_cat")

    def test_error_is_not_a_decision(self):
        rows = [{"action":"daily_activity","target_item":"sunny_cat"},
                {"action":"do_nothing","thought":"PRIVATE"},
                {"execution_status":"llm_error","degraded":True,"ok":False}]
        choices, quiet = planning._summarize_studio_history(rows)
        self.assertEqual(quiet["quiet_ticks"], 1)
        self.assertEqual([x["target_item"] for x in choices], ["sunny_cat"])
        self.assertNotIn("PRIVATE", str((choices, quiet)))


class Transport(unittest.TestCase):
    def test_explicit_modules_with_unusable_manifest(self):
        # This fixture cannot reach a remote endpoint. The synthetic engine
        # intercepts its upstream fetch and keeps the real loopback hop.
        with tempfile.TemporaryDirectory() as tmp:
            engine = Path(tmp)/"Documents/deepseek-harness/default-workspace/persona-engine/src"
            engine.mkdir(parents=True)
            (engine.parent/"package.json").write_text("{not readable as JSON")
            (engine/"workbuddy-pool.js").write_text("export const fixture = 'offline'")
            (engine/"llm.js").write_text("""
import { fixture } from './workbuddy-pool.js'
const local = globalThis.fetch
globalThis.fetch = async (url, init) => {
  if (String(url).startsWith('http://127.0.0.1:')) return local(url,init)
  if (url !== 'https://www.workbuddy.ai/v2/chat/completions') throw Error('wrong route')
  return new Response(fixture)
}
export async function callWorkBuddy(payload, options) {
  const r = await options.fetch('https://www.workbuddy.ai/v2/chat/completions',
    { body: JSON.stringify({model:process.env.WORKBUDDY_MODEL}) })
  return JSON.stringify({fixture:await r.text(),model:process.env.WORKBUDDY_MODEL,region:process.env.WORKBUDDY_REGION, choice:1, thought:"offline",decision:"none"})
}
export async function callModel({system,user}) {
  if (!process.env.LLM_BASE_URL) return JSON.stringify({fixture,choice:0,thought:"offline",decision:"none"})
  const result = await fetch(process.env.LLM_BASE_URL+'/chat/completions', {
    method:'POST',headers:{Authorization:'Bearer '+process.env.LLM_API_KEY},
    body: JSON.stringify({model:process.env.LLM_MODEL,messages:[
      {role:'system',content:system},{role:'user',content:user}]})})
  return (await result.json()).choices[0].message.content
}
""")
            for model in (None, "deepseek-v4.1-flash", "deepseek-v4.1-flash-sg"):
                use_global = model is not None
                opts = {"studio_model":model} if model and model.endswith("-sg") else {}
                p = subprocess.run([shutil.which("node"), str(ROOT/"brain/llm_call.mjs")],
                    env={"HOME":tmp, "PATH":os.environ["PATH"]}, capture_output=True,
                    input=json.dumps(dict(system="fixture",user={},studio_global=use_global,**opts)),
                    text=True, timeout=8)
                self.assertEqual(p.returncode, 0, p.stderr)
                result = json.loads(p.stdout)["data"]
                self.assertEqual(result["fixture"], "offline")
                self.assertEqual(result.get("model"),model)
                self.assertEqual(result.get("region"), "global" if use_global else None)
                for task in ("choice","wish"):
                    args = [shutil.which("node"), str(ROOT/"brain/room_choice.mjs"), task]
                    if use_global:
                        args.append("--studio-global")
                        if opts: args.append(model)
                    response = subprocess.run(args, env={"HOME":tmp,"PATH":os.environ["PATH"]},
                                              input="{}", text=True, capture_output=True, timeout=10)
                    self.assertEqual(response.returncode, 0, response.stderr)
                    expected = {"decision":"none"} if task=="wish" else {"choice":int(use_global),"thought":"offline"}
                    self.assertEqual(json.loads(response.stdout), expected)
