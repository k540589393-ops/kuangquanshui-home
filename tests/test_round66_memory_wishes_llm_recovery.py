"""Round 66 Regression Suite:
1. End-to-end real memory chain (room_memory.plan -> data_bridge/room_state -> planning.build_payload),
   event_id tracing, legacy 5-field no-guessing, epistemology separation, privacy filtering, and single-experience swap.
2. Autonomous wish formation decoupled from auto-batch daily limit (policy_daily_limit != character will),
   voluntary add/revise/merge/withdraw/keep_question/none via update_long_project(wish_ops=...), preserving unlinked cat_nap_wave.
3. Visual preview discovery & inspect_visual missing-preview diagnostics (09:02 anti-example) + full isolated
   preview_world -> inspect_visual -> modify -> deploy_preview chain (without falling back goal_id to decision_id).
4. LLM stability & sanitized error classification (401/403 fast-fail with 0 retries, 429 bounded retry without side-effect dup,
   timeout/network/format classification, category-aware backoff, separate fault/skip/voluntary_quiet stats).
5. True cross-process cold-restart verification (pid_2 != pid_1, +11700.0s explicit simulated advance vs wall time,
   preseeded / no_preseeded_project / unrelated_event / interrupted_task controls) & Round 65 clock-offset fix.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
sys.path.insert(0, str(ROOT / "tests"))

import autonomous_studio as A
import dev_lab
import dialogue_projects
import home_life
import life_engine
import mac_workspace
import room_memory
import run_round65_paired_experiment as R65
import run_round66_cold_restart_eval as R66
import visitor_agency
from studio import planning as P


def _mini_layout() -> dict:
    return {
        "grid_size": [10, 10],
        "layout_version": 1,
        "theme": "cozy_wood",
        "items": [
            {"id": "sunny_cat", "type": "sunny_cat", "name": "小橘猫", "grid": [6, 5], "rotation": 0, "footprint": [1, 1], "interact_cell": [5, 5], "locked": True},
            {"id": "computer", "type": "computer", "name": "电脑桌", "grid": [2, 2], "rotation": 0, "footprint": [1, 1], "interact_cell": [2, 3], "locked": True},
            {"id": "easel", "type": "easel", "name": "画架", "grid": [8, 2], "rotation": 0, "footprint": [1, 1], "interact_cell": [7, 2], "locked": True},
            {"id": "bed", "type": "bed", "name": "床", "grid": [8, 7], "rotation": 0, "footprint": [2, 2], "interact_cell": [7, 7], "locked": True},
        ],
    }


class Round66MemoryWishesLlmRecoveryTests(unittest.TestCase):
    def test_memory_chain_end_to_end_event_id_trace_legacy_no_guess_and_privacy(self):
        today = dt.date.today().isoformat()
        queried_kinds = []

        def fake_nas(route, body):
            k = (body.get("filters") or {}).get("kind")
            queried_kinds.append(k)
            if k == "diary":
                return {"results": [
                    {
                        "id": "d1",
                        "user_id": "muika",
                        "role": "assistant",
                        "memory": "今天画画配色很开心。",
                        "metadata": {"kind": "diary", "day": today},
                    },
                    {
                        "id": "d_priv",
                        "user_id": "muika",
                        "role": "assistant",
                        "memory": "绝密私聊内容 SECRET_TOKEN_XYZ",
                        "metadata": {"kind": "diary", "day": today, "visibility": "private"},
                    },
                ]}
            if k == "home_experience":
                return {"results": [
                    {
                        "id": "he1",
                        "user_id": "muika",
                        "role": "assistant",
                        "memory": f"{today} 10:00至10:01，我在自己的体素小屋里陪小猫。试图摸小橘猫但距离不够，只远看了一眼。",
                        "metadata": {
                            "kind": "home_experience",
                            "source": "kuangquanshui_home",
                            "visibility": "local",
                            "day": today,
                            "home_id": "home-batch-abc",
                            "event_ids": json.dumps(["evt_trace_999"]),
                            "facts": json.dumps([{
                                "event_id": "evt_trace_999",
                                "item": "sunny_cat",
                                "object_id": "sunny_cat",
                                "requested": "pet_cat",
                                "actual": "watch_cat",
                                "contact": False,
                                "status": "partial",
                                "outcome": "out_of_range",
                                "effect": "no_change",
                            }], ensure_ascii=False),
                        },
                    },
                    {
                        "id": "he_test",
                        "user_id": "muika",
                        "role": "assistant",
                        "memory": "测试隔离数据",
                        "metadata": {"kind": "home_experience", "source": "isolated_test", "day": today},
                    },
                ]}
            if k == "home_creation":
                return {"results": [
                    {
                        "id": "hc1",
                        "user_id": "muika",
                        "role": "assistant",
                        "memory": "完成了水滴小灯作品。",
                        "metadata": {
                            "kind": "home_creation",
                            "source": "kuangquanshui_home",
                            "visibility": "local",
                            "day": today,
                            "creation_id": "cre_lamp_01",
                            "work_id": "water_lamp",
                            "project_id": "lamp_proj",
                            "stage": "installed_kept",
                        },
                    }
                ]}
            return {"results": []}

        layout = _mini_layout()
        with patch.object(room_memory, "connect", return_value=fake_nas):
            pkt = room_memory.plan({"room_layout": layout, "current_item_id": "sunny_cat", "wishes": []}, {"enabled": True}, [], False)

        # 1) room_memory.plan queries all 3 allowed kinds and returns scoped_memories
        self.assertEqual(queried_kinds, ["diary", "home_experience", "home_creation"])
        self.assertIn("scoped_memories", pkt)
        scoped = pkt["scoped_memories"]
        self.assertEqual(scoped["status"], "online")
        self.assertEqual(len(scoped["by_kind"]["diary"]["items"]), 1)
        self.assertEqual(len(scoped["by_kind"]["home_experience"]["items"]), 1)
        self.assertEqual(len(scoped["by_kind"]["home_creation"]["items"]), 1)
        # Private & isolated_test must NOT leak
        pkt_dump = json.dumps(pkt, ensure_ascii=False)
        self.assertNotIn("SECRET_TOKEN_XYZ", pkt_dump)
        self.assertNotIn("isolated_test", pkt_dump)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bd = root / "data"
            bd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            # Seed a legacy 5-field .home_life entry (no contact/outcome/status!) + the grounded evt_trace_999
            hl = bd / ".home_life"
            hl.mkdir()
            (hl / f"{today}.jsonl").write_text(
                "\n".join([
                    json.dumps({"item": "bookshelf", "thought": "旧五字段记录", "started": f"{today}T08:00:00", "ended": f"{today}T08:02:00", "source": "local_idle"}),
                    json.dumps({"event_id": "evt_trace_999", "item": "sunny_cat", "object_id": "sunny_cat", "requested": "pet_cat", "actual": "watch_cat", "contact": False, "status": "partial", "outcome": "out_of_range", "effect": "no_change", "started": f"{today}T10:00:00", "ended": f"{today}T10:01:00"}),
                ]) + "\n",
                encoding="utf-8",
            )

            # 2) Forward through data_bridge-shaped room_state into planning.build_payload
            room_state = {
                "room_layout": layout,
                "wishes": [],
                "character_grid": [5, 5],
                "current_item_id": "sunny_cat",
                "integrations": {
                    "mem0": {
                        "connected": True,
                        "status": scoped["status"],
                        "memories": [f"{r['day']} · {'、'.join(r['topics'])}" for r in pkt["memories"]],
                        "scoped_memories": scoped,
                    }
                },
            }
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                pl = P.build_payload(base_dir=bd, ws_root=ws, now_iso=f"{today}T10:05:00", room_state=room_state, layout=layout, active_project={}, current_canvas={})

            facts_box = pl["recent_room_facts"]
            mr = facts_box["memory_retrieval"]
            self.assertEqual(mr["status"], "online")
            self.assertIn("evt_trace_999", mr["retrieved_event_ids"])
            self.assertTrue(mr["epistemology"]["unobserved_means_unknown"])
            self.assertTrue(mr["epistemology"]["offline_means_unavailable_not_empty"])
            self.assertTrue(mr["epistemology"]["did_not_happen_requires_explicit_fact"])

            # Deduped evt_trace_999 merges local + NAS sources without duplicating
            trace_rows = [r for r in facts_box["relevant_memories"] if r.get("event_id") == "evt_trace_999"]
            self.assertEqual(len(trace_rows), 1)
            self.assertEqual(set(trace_rows[0]["sources"]), {"local_short_term", "nas_home_experience"})
            self.assertFalse(trace_rows[0]["contact"])
            self.assertEqual(trace_rows[0]["outcome"], "out_of_range")
            self.assertTrue(trace_rows[0]["result_recorded"])

            # Legacy 5-field bookshelf entry MUST NOT have fabricated contact/outcome/status!
            legacy_rows = [r for r in facts_box["relevant_memories"] if r.get("item") == "bookshelf"]
            self.assertEqual(len(legacy_rows), 1)
            self.assertFalse(legacy_rows[0]["result_recorded"])
            for forbidden in ("contact", "outcome", "status", "effect", "actual", "requested"):
                self.assertNotIn(forbidden, legacy_rows[0])

            # 3) Explicit offline status MUST NOT read stale .mem0_scoped_cache.json!
            (bd / ".mem0_scoped_cache.json").write_text(json.dumps({
                "pid": 123, "synced_at": 9999999999.0, "status": "online", "scoped_memories": scoped,
            }), encoding="utf-8")
            offline_state = {
                "room_pid": 123,
                "room_layout": layout,
                "wishes": [],
                "character_grid": [5, 5],
                "current_item_id": "sunny_cat",
                "integrations": {"mem0": {"connected": False, "status": "offline", "memories": []}},
            }
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                pl_off = P.build_payload(base_dir=bd, ws_root=ws, now_iso=f"{today}T10:05:00", room_state=offline_state, layout=layout, active_project={}, current_canvas={})
            self.assertEqual(pl_off["recent_room_facts"]["memory_retrieval"]["status"], "offline")
            self.assertEqual(pl_off["recent_room_facts"]["memory_retrieval"]["scoped_by_kind"], {})

    def test_wish_budget_decoupled_from_character_will_and_voluntary_ops(self):
        today = "2026-12-18"
        # 1) Auto-batch daily limit is explicitly labeled as budget throttle, NOT character will!
        state = {
            "home_live": True,
            "wishes": [{"id": f"home_{today}", "title": "今日已有自动批愿望", "status": "active", "created_at": today}],
            "room_layout": _mini_layout(),
        }
        elig = home_life.eligibility_status(state, today)
        self.assertFalse(elig["eligible"])
        self.assertEqual(elig["category"], "policy_daily_limit")
        self.assertEqual(elig["limit_kind"], "auto_batch_cost_and_cadence_throttle")
        self.assertFalse(elig["represents_character_will"])

        # 2) home_life.sync under daily limit reports wish_throttled (NOT character declined!)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hl_dir = root / ".home_life"
            hl_dir.mkdir()
            (hl_dir / "ledger.json").write_text(json.dumps({
                "last_saved": f"{today}T10:00:00",
                "sent_at": dt.datetime(2026, 12, 18, 10, 0).timestamp(),
                "mem0_id": "mem_1",
                "last_batch": {"meta": {"day": today, "home_id": "home-x"}, "end": 10},
            }), encoding="utf-8")
            life_res, wish_res = home_life.sync(
                hl_dir,
                {"enabled": True, "write_home": True, "generate_wishes": True},
                state,
                lambda: state,
                lambda w: w,
                dt.datetime(2026, 12, 18, 14, 0),
            )
            self.assertIsNone(wish_res)
            self.assertEqual(life_res["status"], "wish_throttled:policy_daily_limit")
            self.assertEqual(life_res["wish_choice"], "not_asked_due_to_budget")
            self.assertTrue(life_res["auto_wish_throttled"])
            self.assertFalse(life_res["represents_character_will"])

            # 3) Voluntary wish ops via update_long_project STILL work even when auto-batch hit daily limit!
            bd = root / "data"
            bd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            (bd / "room_layout.json").write_text(json.dumps(_mini_layout(), ensure_ascii=False), encoding="utf-8")
            (bd / "wishes.json").write_text(json.dumps({"wishes": state["wishes"]}, ensure_ascii=False), encoding="utf-8")
            # Seed cat_nap_wave with empty linked_wish_ids and verify it stays untouched!
            dialogue_projects.save_project({
                "project_id": "cat_nap_wave",
                "title": "橘猫小憩呼吸波",
                "status": "active",
                "linked_wish_ids": [],
            }, data_dir=bd, workspace_root=ws)

            def _stub_http(m, p, payload=None, timeout=5.0):
                if m == "GET" and p == "/state":
                    return {"home_live": False, "room_layout": _mini_layout(), "wishes": json.loads((bd / "wishes.json").read_text())["wishes"]}
                return {"ok": True}

            # Add + keep_question voluntarily
            with patch.object(visitor_agency, "call_real_llm", return_value={
                "action": "update_long_project",
                "wish_ops": [
                    {"op": "add", "title": "给小橘猫画一组午睡配色卡", "reason": "自己突然想画", "target_items": ["easel"]},
                    {"op": "keep_question", "question": "下午三点的窗光是不是更偏暖？", "basis": "window"},
                ],
                "thought": "记下自己的新想法和疑问",
            }), patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                r1 = A.step(apply_to_room=True, data_dir=bd, workspace_root=ws, http_callable=_stub_http, trigger="test_wish")
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["execution_status"], "wish_updated")
            wishes_now = json.loads((bd / "wishes.json").read_text())["wishes"]
            new_wish = next(w for w in wishes_now if w["title"] == "给小橘猫画一组午睡配色卡")
            self.assertEqual(len(home_life.load_open_questions(bd / ".home_life")), 1)

            # Revise, merge, withdraw voluntarily
            r_rev = home_life.apply_character_wish_decision(bd, {"op": "revise", "wish_id": new_wish["id"], "title": "给小橘猫画暖色午睡配色卡"}, now_iso=f"{today}T14:10:00")
            self.assertTrue(r_rev["ok"])
            r_merge = home_life.apply_character_wish_decision(bd, {"op": "merge", "wish_id": new_wish["id"], "reason": "把窗光观察也放进来"}, now_iso=f"{today}T14:12:00")
            self.assertTrue(r_merge["ok"])
            r_wd = home_life.apply_character_wish_decision(bd, {"op": "withdraw", "wish_id": new_wish["id"], "reason": "暂时先不急着画"}, now_iso=f"{today}T14:15:00")
            self.assertTrue(r_wd["ok"])
            wishes_final = json.loads((bd / "wishes.json").read_text())["wishes"]
            wd_obj = next(w for w in wishes_final if w["id"] == new_wish["id"])
            self.assertEqual(wd_obj["status"], "abandoned")
            # cat_nap_wave MUST remain untouched with empty linked_wish_ids!
            cat_proj = dialogue_projects.load_project("cat_nap_wave", bd)
            self.assertEqual(cat_proj["linked_wish_ids"], [])

    def test_inspect_visual_missing_preview_diagnostics_and_preview_inspect_deploy_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bd = root / "data"
            bd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            layout = _mini_layout()
            (bd / "room_layout.json").write_text(json.dumps(layout, ensure_ascii=False), encoding="utf-8")

            # 1) Reproduce 09:02 anti-example: empty preview_registry.json
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                pl_empty = P.build_payload(base_dir=bd, ws_root=ws, now_iso="2026-12-18T09:02:00", room_state={"room_layout": layout, "wishes": []}, layout=layout, active_project={}, current_canvas={})
            self.assertFalse(pl_empty["available_capabilities"]["has_inspectable_previews"])
            self.assertEqual(pl_empty["recent_previews"], [])

            miss = dev_lab.inspect_preview_visual(preview_id="cat_nap_wave", root=ws)
            self.assertFalse(miss["ok"])
            self.assertEqual(miss["execution_status"], "preview_not_found")
            self.assertEqual(miss["available_previews"], [])
            self.assertIn("preview_world", miss["hint"])

            # Use a real, room-bound preview and a local vision receipt.
            built = dev_lab.preview_godot_world(
                preview_id="mini_lamp", item_id="mini_lamp", name="小夜灯", grid=[4, 6],
                scene_code="box(2, 0, 2, 5, 3, 5, '#72C8FF')", data_dir=bd, root=ws)
            self.assertTrue(built["ok"], built)
            version = built["preview"]["source_sha256"]

            # Planning discovers inspectable preview with verified PNG on disk!
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                pl_ready = P.build_payload(base_dir=bd, ws_root=ws, now_iso="2026-12-18T11:05:00", room_state={"room_layout": layout, "wishes": []}, layout=layout, active_project={}, current_canvas={})
            self.assertTrue(pl_ready["available_capabilities"]["has_inspectable_previews"])
            self.assertIn("main", pl_ready["recent_previews"][0]["available_views"])

            # Stub vision bridge verifies image passed & returns observation
            stub_bridge = root / "stub_vision.mjs"
            stub_bridge.write_text(
                "import fs from 'node:fs'; import {createHash} from 'node:crypto';\n"
                "let raw = ''; for await (const c of process.stdin) raw += c;\n"
                "const p = JSON.parse(raw);\n"
                "const imgs = (p.images || []).map(x => ({label: x.label, sha256: createHash('sha256').update(fs.readFileSync(x.path)).digest('hex').slice(0,16)}));\n"
                "process.stdout.write(JSON.stringify({vision_used: true, images_sent: imgs, data: {can_see_image: true, observation: '蓝色小方块夜灯居中无遮挡', issues_found: [], verdict: 'keep'}}));\n",
                encoding="utf-8",
            )
            insp = dev_lab.inspect_preview_visual(
                preview_id="mini_lamp",
                source_sha256=version,
                views=["main"],
                root=ws,
                llm_bridge_path=stub_bridge,
            )
            self.assertTrue(insp["ok"], insp)
            self.assertTrue(insp["vision_used"])
            self.assertEqual(insp["images_sent"][0]["label"], "current_main")

            # Deploy via autonomous_studio without goal_id: MUST NOT pollute goal_id with decision_id!
            def _stub_http(m, p, payload=None, timeout=5.0):
                if m == "GET" and p == "/state":
                    return {"ok": True, "home_live": False, "room_layout": json.loads((bd / "room_layout.json").read_text()), "wishes": []}
                return {"ok": True}

            with patch.object(visitor_agency, "call_real_llm", return_value={
                "action": "deploy_preview",
                "preview_id": "mini_lamp",
                "expected_sha256": version,
                "thought": "放到房间里看看",
            }), patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                dep_rec = A.step(apply_to_room=False, data_dir=bd, workspace_root=ws, http_callable=_stub_http, trigger="test_deploy")
            self.assertTrue(dep_rec["ok"], dep_rec["outcome"])
            self.assertEqual(dep_rec["execution_status"], "deployed_disk_only")
            installed = json.loads((bd / "room_layout.json").read_text())
            self.assertIn("mini_lamp", [item["id"] for item in installed["items"]])
            self.assertFalse((bd / "learning_journal.jsonl").exists())

            # Repeat against a separate copy with a simulated reload and matching readback.
            import room_sandbox
            bd = root / "confirmed_room"
            bd.mkdir()
            (bd / "room_layout.json").write_text(json.dumps(layout))
            confirm = room_sandbox._confirm_layout
            def confirm_with_stub(base, expected, sync, **kwargs):
                return confirm(base, expected, True, **dict(kwargs, http_fn=_stub_http))
            with patch.object(room_sandbox, "_confirm_layout", side_effect=confirm_with_stub):
                dep_rec = A.step(apply_to_room=False, data_dir=bd, workspace_root=ws,
                    http_callable=_stub_http, trigger="test_deploy",
                    llm_callable=lambda *_: {"action": "deploy_preview", "preview_id": "mini_lamp",
                                             "expected_sha256": version})
            self.assertEqual(dep_rec["execution_status"], "deployed_verified", dep_rec["outcome"])
            journal = [json.loads(l) for l in (bd / "learning_journal.jsonl").read_text().splitlines() if l.strip()]
            self.assertEqual(journal[-1]["goal_id"], "")
            self.assertNotEqual(journal[-1]["goal_id"], dep_rec["decision_id"])

    def test_llm_error_classification_no_auth_retry_bounded_transient_retry_and_backoff(self):
        # 1) 401/403 auth_error: fast-fail in EXACTLY 1 attempt, zero retries, secret/path redacted!
        auth_calls = []

        def fake_run_401(cmd, **kw):
            auth_calls.append(1)
            payload = json.dumps({
                "ok": False,
                "error_category": "auth_error",
                "http_status": 401,
                "retryable": False,
                "summary": "WorkBuddy HTTP 401 Bearer sk-secret1234567890 /Users/secret/path",
            })
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=payload)

        with patch.object(visitor_agency.subprocess, "run", side_effect=fake_run_401):
            with self.assertRaises(visitor_agency.LLMCallError) as cm:
                visitor_agency.call_real_llm("sys", {"a": 1}, max_retries=2)
        self.assertEqual(len(auth_calls), 1)  # NEVER retried 401!
        self.assertEqual(cm.exception.error_category, "auth_error")
        self.assertEqual(cm.exception.http_status, 401)
        self.assertFalse(cm.exception.retryable)
        self.assertNotIn("sk-secret", cm.exception.summary)
        self.assertNotIn("/Users/secret", cm.exception.summary)

        # 1b) Real brain/llm_call.mjs emits structured sanitized JSON on malformed stdin
        node_bin = dev_lab.check_dev_toolchains()["tools"]["node"]["path"]
        if node_bin:
            proc_bad = subprocess.run(
                [node_bin, str(ROOT / "brain" / "llm_call.mjs")],
                input="not valid json {",
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertNotEqual(proc_bad.returncode, 0)
            parsed_bad = visitor_agency.parse_llm_bridge_error(proc_bad.stderr, proc_bad.stdout, proc_bad.returncode)
            self.assertEqual(parsed_bad["error_category"], "format_error")
            self.assertNotIn("/Users/", parsed_bad["summary"])

        # 2) 429 rate_limited: bounded retry (max 1 retry -> 2 attempts), recovers on 2nd attempt!
        rate_calls = []

        def fake_run_429_then_ok(cmd, **kw):
            rate_calls.append(1)
            if len(rate_calls) == 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="WorkBuddy 上游 HTTP 429 Too Many Requests")
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"ok": True, "data": {"action": "do_nothing"}}), stderr="")

        with patch.object(visitor_agency.subprocess, "run", side_effect=fake_run_429_then_ok), \
             patch.object(visitor_agency.time, "sleep", return_value=None):
            res = visitor_agency.call_real_llm("sys", {"a": 1}, max_retries=1)
        self.assertEqual(len(rate_calls), 2)
        self.assertEqual(res["action"], "do_nothing")

        # 3) Timeout, network, 5xx, format error classification
        e_503 = visitor_agency.parse_llm_bridge_error("HTTP 503 Service Unavailable")
        self.assertEqual(e_503["error_category"], "upstream_server_error")
        self.assertEqual(e_503["http_status"], 503)
        self.assertTrue(e_503["retryable"])

        e_net = visitor_agency.parse_llm_bridge_error("fetch failed ECONNREFUSED")
        self.assertEqual(e_net["error_category"], "network_error")
        self.assertTrue(e_net["retryable"])

        e_fmt = visitor_agency.parse_llm_bridge_error("SyntaxError: Unexpected token in JSON")
        self.assertEqual(e_fmt["error_category"], "format_error")

        # 4) life_engine category-aware backoff & separate fault / skip / voluntary_quiet counters + active_project preserved!
        with tempfile.TemporaryDirectory() as tmp:
            dd = Path(tmp) / "data"
            dd.mkdir()
            (dd / "active_project.json").write_text(json.dumps({"id": "keep_me", "stage": "designing"}), encoding="utf-8")
            with patch.object(life_engine, "DATA_DIR", dd):
                import autonomous_studio as Amod
                # Fault #1: auth_error -> 300s backoff, fault count=1, active_project preserved
                with patch.object(Amod, "run_heartbeat_with_focus", return_value={
                    "ok": False, "degraded": True, "action": "", "llm_error_category": "auth_error", "http_status": 401
                }):
                    r_auth = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 60}, {"autonomy_paused": False}, automatic=True)
                self.assertTrue(r_auth["degraded"])
                st = json.loads((dd / ".studio_state.json").read_text())
                self.assertEqual(st["last_error_category"], "auth_error")
                self.assertGreaterEqual(st["backoff_until"] - st["last_studio_at"], 299.0)
                self.assertEqual(st["stats"]["faults"], 1)
                self.assertEqual(st["stats"]["voluntary_quiet"], 0)
                self.assertEqual(json.loads((dd / "active_project.json").read_text())["id"], "keep_me")

                # Next automatic tick during backoff -> skipped, NOT fault or voluntary_quiet!
                r_skip = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 60}, {"autonomy_paused": False}, automatic=True)
                self.assertTrue(r_skip["skipped"])
                self.assertEqual(r_skip["reason"], "backoff")
                st2 = json.loads((dd / ".studio_state.json").read_text())
                self.assertEqual(st2["stats"]["skipped"], 1)
                self.assertEqual(st2["stats"]["faults"], 1)

                # Clear backoff -> voluntary do_nothing counted strictly under voluntary_quiet!
                st2["backoff_until"] = 0
                st2["last_studio_at"] = 0
                (dd / ".studio_state.json").write_text(json.dumps(st2))
                with patch.object(Amod, "run_heartbeat_with_focus", return_value={"ok": True, "degraded": False, "action": "do_nothing"}):
                    r_quiet = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 60}, {"autonomy_paused": False}, automatic=True)
                self.assertEqual(r_quiet["action"], "do_nothing")
                st3 = json.loads((dd / ".studio_state.json").read_text())
                self.assertEqual(st3["stats"]["voluntary_quiet"], 1)
                self.assertEqual(st3["stats"]["faults"], 1)
                self.assertEqual(st3["consecutive_failures"], 0)

    def test_true_cross_process_cold_restart_eval_and_controls(self):
        rep = R66.run_evaluation(stub_mode=True, swap_trials=1)
        self.assertEqual(rep["restart_mode"], "true_os_cross_process_cold_restart")
        self.assertEqual(rep["clock_mode"], "explicit_simulated_advance")
        for sc in R66.SCENARIOS:
            row = rep["scenarios"][sc]
            self.assertTrue(row["pid_changed_verified"], f"PID did not change in {sc}")
            self.assertNotEqual(row["pid_phase1"], row["pid_phase2"])
            self.assertEqual(row["simulated_offset_seconds"], 11700.0)
            self.assertGreaterEqual(row["real_wall_gap_seconds"], 0.0)

        # Control honesty checks:
        self.assertFalse(rep["scenarios"]["no_preseeded_project_control"]["preseeded_project_present"])
        self.assertTrue(rep["scenarios"]["no_preseeded_project_control"]["phase2_cold_restart"]["classification"]["voluntary_quiet_or_rest"])
        # Unrelated control only referenced project_id without changing/verifying any artifact!
        self.assertTrue(rep["scenarios"]["unrelated_event_control"]["phase2_cold_restart"]["classification"]["project_id_referenced_only"])
        self.assertFalse(rep["scenarios"]["unrelated_event_control"]["phase2_cold_restart"]["classification"]["created_or_modified_artifact"])
        # Interrupted task control actually modified + executed & passed the broken script on cold restart!
        self.assertTrue(rep["scenarios"]["interrupted_task_control"]["phase2_cold_restart"]["classification"]["fixed_and_reverified"])
        self.assertTrue(rep["scenarios"]["interrupted_task_control"]["phase2_cold_restart"]["classification"]["created_or_modified_artifact"])
        # Single-experience swap verified full memory chain!
        swap = rep["experience_swap_control"]
        self.assertEqual(swap["strict_single_variable_diff_keys"], ["recent_room_facts"])
        self.assertTrue(swap["event_id_traced_end_to_end"])
        self.assertTrue(swap["input_diff_verified"])

    def test_round65_script_injects_real_clock_offsets(self):
        calls = []

        def intercept(sys_prompt, payload, *a, **kw):
            calls.append((os.getpid(), payload.get("now")))
            return {"action": "do_nothing"}

        with patch.object(R65.visitor_agency, "call_real_llm", side_effect=intercept), \
             patch.object(R65.P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
            R65.run_experiments(0, 1)
        self.assertEqual(len(calls), 15)
        offsets = [
            (dt.datetime.fromisoformat(calls[i + 2][1]) - dt.datetime.fromisoformat(calls[i][1])).total_seconds()
            for i in range(0, len(calls), 3)
        ]
        self.assertEqual(offsets, [11700.0, 11700.0, 11700.0, 11700.0, 11700.0])


if __name__ == "__main__":
    unittest.main()
