"""All records are synthetic, in disposable directories."""
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import funnel_report as report
from studio.workspace import _test_digest


def event(n, action, status="", **o):
    return dict(timestamp=f"2026-12-20T12:00:{n:02}", decision_id=str(n),
                trigger_source="scheduled_heartbeat", work_id="piece", action=action,
                ok=True, execution_status=status, outcome=o)


class Receipts(unittest.TestCase):
    def check(self, rows, events=(), ledger=()):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for path, data in (("studio_history.jsonl", rows), (".home_life/2026-12-20.jsonl", events),
                               ("tools/reuse_ledger.jsonl", ledger)):
                file = base / path
                file.parent.mkdir(exist_ok=True)
                file.write_text("".join(json.dumps(row)+"\n" for row in data))
            self.rep = report.generate_funnel_report(base, base)
            return [i for i, v in enumerate(self.rep["round55_natural_milestones"].values(), 1) if v["passed"]]

    def test_sources(self):
        r = event(1, "propose_project")
        self.check([r, r, dict(r, decision_id="2", trigger_source="focus_continuation"),
                    dict(r, decision_id="3", trigger_source="unmapped")])
        self.assertEqual(self.rep["totals"]["natural"]["idea"], 1)
        self.assertEqual(self.rep["totals"]["unknown"]["idea"], 2)
        self.check([r, dict(r, trigger_source="manual")])
        self.assertEqual(self.rep["totals"]["natural"]["idea"], 0)

    def test_legacy_write_is_traceable_but_not_a_test(self):
        self.assertEqual(report._version(dict(write=dict(ok=True, path="sample.py", source_sha256="v"),
                                              source_sha256="v")), (True, False))
        self.assertEqual(report._version(dict(write=dict(ok=True, path="sample.md", source_sha256="v"),
                                              source_sha256="v")), (False, False))

    def test_code_revision(self):
        def code(n, sha, test="assert f(1) == 1"):
            argv = ["python3", "f.py"]
            ok = n > 1
            run = dict(ok=ok, returncode=0 if ok else 1, script_rel_path="f.py", script_sha256=sha, run_argv=argv)
            return dict(event(n, "code_workspace", "executed_passed" if ok else "executed_failed",
                        write=dict(ok=True, source_sha256=sha), run=run, tested=True, ran_written_version=True,
                        run_argv=argv, source_sha256=sha, written_sha256=sha, written_rel_path="f.py",
                        run_script_rel_path="f.py", run_script_sha256=sha, test_passed=ok,
                        test_digest=_test_digest(test)), ok=ok, project_id="one")
        first, good = code(1, "a"), code(2, "b")
        self.assertEqual(self.check([first, good]), [1])
        written = dict(good, execution_status="written_untested",
                       outcome=dict(good["outcome"], tested=False, ran_written_version=False, run={}))
        later = code(3, "b")
        later["outcome"].update(write={"skipped": True}, written_sha256="", written_rel_path="")
        self.assertEqual(self.check([first, written, later]), [1])
        self.assertEqual(self.check([first, dict(written, project_id="other"), later]), [])
        self.assertEqual(self.check([first, later]), [])
        early = dict(first["outcome"]["run"], assert_digest="", unreached_assert_digest=first["outcome"]["test_digest"])
        self.assertEqual(self.check([dict(first, outcome=dict(first["outcome"], run=early)), good]), [1])
        for bad in (code(2, "a"), code(2, "b", "assert True"), code(2, "b", "print(1)"),
                    dict(good, project_id="two"), dict(good, trigger_source="manual")):
            self.assertEqual(self.check([first, bad]), [])
        for k, v in (("ran_written_version", False), ("run_script_rel_path", "other.py"),
                     ("written_sha256", ""), ("test_digest", "")):
            self.assertEqual(self.check([first, dict(good, outcome={**good["outcome"], k:v})]), [])

    def test_real_isolated_fix_never_counts_as_natural(self):
        import autonomous_studio
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            (base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')
            ws = Path(tmp) / "ws"
            import dialogue_projects
            dialogue_projects.save_project(dict(project_id="calc", linked_goal_id="example",
                                                next_step="review the output"), base, ws)
            receipts = []
            for value in (0, 1):
                plan = dict(action="code_workspace", goal_id="example", path="calc.py",
                            content=f"def f(): return {value}\nassert f() == 1\n",
                            run_argv=["python3","calc.py"])
                r = autonomous_studio.step(apply_to_room=False, data_dir=base, workspace_root=ws,
                        trigger="scheduled_heartbeat", llm_callable=lambda *_:plan)
                receipts.append(r["outcome"])
            self.assertEqual([o["run"]["returncode"] for o in receipts], [1,0])
            self.assertTrue(all(report._version(o) == (True,True) for o in receipts))
            self.assertNotEqual(receipts[0]["written_sha256"], receipts[1]["written_sha256"])
            self.assertTrue(receipts[0]["test_digest"])
            self.assertEqual(receipts[0]["test_digest"], receipts[1]["test_digest"])
            rep = report.generate_funnel_report(base, ws)
            self.assertEqual(rep["totals"]["isolated"]["test_passed"], 1)
            self.assertEqual(rep["totals"]["natural"]["heartbeats"], 0)
            self.assertFalse(any(m["passed"] for m in rep["round55_natural_milestones"].values()))

            # A fresh interpreter must find the executed source, not a read or a planned edit.
            script = """
from pathlib import Path
import sys,json,hashlib
import dialogue_projects
from studio import planning
base,ws = map(Path,sys.argv[1:])
index = dialogue_projects.list_projects(base)
project, = planning._build_goals_and_projects_view(base,ws,[],index)["projects_progress"]
v = project["last_verified_version"]
digest = hashlib.sha256((ws/"workspace"/v["path"]).read_bytes()).hexdigest()[:16]
print(json.dumps([v["decision_id"],v["sha256"],digest,project["next_step"],project["status"]]))
"""
            output = subprocess.check_output(
                [sys.executable, "-B", "-c", script, str(base),str(ws)],
                cwd=Path(__file__).resolve().parents[1]/"brain", text=True, timeout=15)
            sha = receipts[1]["written_sha256"]
            self.assertEqual(json.loads(output), [r["decision_id"],sha,sha,"review the output","active"])

    def test_project_handoff_tracks_only_real_versions(self):
        import dialogue_projects as projects
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            ws = Path(tmp) / "ws"
            proj = dict(project_id="probe", linked_goal_id="shared", title="probe")
            projects.save_project(proj, base, ws)

            def record(row):
                return projects.record_project_execution_receipt(
                    explicit_project_id="probe", record=row, data_dir=base, workspace_root=ws)

            preview = event(1, "preview_world", "preview_verified", preview=dict(
                preview_id="piece", source_sha256="v1", verified_preview=True))
            self.assertTrue(record(preview)["updated"])
            self.assertFalse(record(preview)["updated"])
            record(event(2, "workspace_to_room", "previewed", install=dict(ok=True, id="piece")))
            record(event(3, "world_expand", "world_expanded", room_id="loft", disk_state="written",
                         sync_state="synced", live_sync={"skipped":True}))
            record(event(4, "code_workspace", "executed_passed", run={"returncode":0}))
            for i in range(5, 21):
                record(event(i, "read_workspace", "read"))
            projects.save_project(dict(proj, last_verified_version={"sha256":"unsupported"},
                                       add_versions=[{"sha256":"unsupported"}]), base, ws)
            restored = projects.load_project("probe", base)
            self.assertEqual(len(restored["version_history"]), 1)
            self.assertEqual(restored["last_verified_version"]["sha256"], "v1")
            self.assertEqual(restored["work_locations"], [{"kind":"preview", "id":"piece", "sha256":"v1"}])
            self.assertEqual(restored["status"], "active")
            projects.save_project(dict(proj, project_id="other"), base, ws)
            result = projects.record_project_execution_receipt(goal_id="shared", record=event(22,"read_workspace"),
                                                                 data_dir=base, workspace_root=ws)
            self.assertEqual(result["reason"], "ambiguous_goal")

    def test_preview(self):
        def view(n, source, model, picture):
            return event(n, "preview_world", "preview_verified", preview=dict(
                preview_id="piece", source_sha256=source, model_sha256=model,
                capture_sha256=picture, verified_preview=True))
        before = [view(1, "a", "mesh1", "img1"), event(2, "inspect_visual", vision_used=True, source_sha256="a", visual={"seen_views":{"main":"img1"}})]
        for retry in (view(3, "a", "mesh1", "img1"), view(3, "b", "mesh1", "img2"),
                      view(3, "b", "mesh2", "img1"), view(3, "b", "mesh2", "")):
            self.assertEqual(self.check(before + [retry]), [])
        self.assertEqual(self.check(before + [view(3, "b", "mesh2", "img2")]), [2])
        old, look = [dict(r, project_id="one") for r in before]
        after = dict(view(3, "b", "mesh2", "img2"), project_id="one", work_id="renamed")
        old["outcome"]["preview"]["item_id"] = "vase"
        after["outcome"]["preview"].update(preview_id="renamed", item_id="vase")
        self.assertEqual(self.check([old, look, after]), [2])
        self.assertEqual(self.check([old, dict(look, project_id="two"), after]), [])
        duplicate = dict(old, project_id="two", decision_id="other")
        self.assertEqual(self.check([old, duplicate, look, after]), [2])
        self.assertEqual(self.check([old, duplicate, dict(look, project_id=""), after]), [])
        self.assertEqual(self.check([old, look, dict(after, project_id="two")]), [])
        after["outcome"]["preview"]["item_id"] = "new_vase"
        self.assertEqual(self.check([old, look, after]), [])
        after["outcome"]["preview"]["revises"] = dict(preview_id="piece", source_sha256="a")
        self.assertEqual(self.check([old, look, after]), [2])
        self.check([dict(event(4, "blender_model", "blender_unavailable"), ok=False)])
        self.assertEqual(self.rep["totals"]["natural"]["code_written"], 0)

    def test_optional_draft_predecessor(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from studio import projects

        first = dict(preview_id="draft_one", source_sha256="a" * 64)
        prior = event(1, "scene_draft_tool", "preview_verified", op="preview_model",
                      preview=dict(first, item_id="one", verified_preview=True,
                                   model_sha256="mesh1", capture_sha256="photo1"))
        prior.update(work_id="one", project_id="clay")
        look = event(2, "inspect_visual", vision_used=True, source_sha256=first["source_sha256"],
                     visual={"seen_views":{"main":"photo1"}})
        look.update(work_id="draft_one", project_id="clay")
        new = dict(preview_id="draft_two", source_sha256="b" * 64, item_id="two",
                   verified_preview=True, model_sha256="mesh2", capture_sha256="photo2")
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(base_dir=Path(tmp), ws_root=Path(tmp), thought="",
                                  send_room_move=lambda *_: (True, {}))
            for link, project, expected in [
                (None, "clay", []), (dict(first, source_sha256=["invalid"]), "clay", []), (dict(first, source_sha256="c"*64), "clay", []),
                (first, "other", []), (dict(first, extra="drop"), "clay", [2]),
            ]:
                plan = dict(op="preview_model", draft_id="two", project_id=project, revises=link)
                response = dict(ok=True, execution_status="preview_verified", preview=new)
                with patch.object(projects.scene_drafts, "preview_draft_model_only", return_value=response):
                    result = projects.scene_draft_tool(ctx, plan)
                after = event(3, "scene_draft_tool", "preview_verified")
                after.update(work_id=result.work_id, project_id=project, outcome=result.outcome)
                self.assertEqual(self.check([prior, look, after]), expected)
                if not link or isinstance(link["source_sha256"], list):
                    self.assertNotIn("revises", result.outcome["preview"])
                if expected:
                    self.assertEqual(result.outcome["preview"]["revises"], first)
                    self.assertEqual(self.check([prior, after]), [])
                self.assertNotIn("revises", new)

    def test_room_chain(self):
        rb = dict(ok=True, synced=True, verified=True, disk_verified=True, live_item_versions={"piece":"v"}, room_id="new", live_room_id="new")
        install = dict(ok=True, id="piece", source_sha256="v", room_id="new", live_readback=rb)
        use = event(4, "daily_activity", "accepted", item_id="piece")
        e = dict(event_id="receipt", decision_id="4", object_id="piece", source="autonomous_studio",
                 room_id="new", status="completed", reached_target=True, source_sha256="v", actual="sit", contact=True,
                 started=use["timestamp"], ended="2026-12-20T12:00:10")
        for op in ("expand_from_script", "deploy_expansion"):
            def sync(rid):
                return dict(synced=True, readback=dict(ok=True, active_room_id=rid, world_version=2,
                                                       room_count=2, character_grid=[1,1]))
            chain = [event(1, "world_expand", op=op, room_id="new", disk_state="written", sync_state="synced",
                           live_sync=sync("main"), world_version=2, expansion=dict(ok=True,room_id="new",world_version=2)),
                     event(2, "world_expand", op="enter_room", room_id="new", sync_state="synced",
                           live_sync=sync("new"), result=dict(ok=True,room_id="new",grid=[1,1])),
                     event(3, "workspace_to_room", "installed", install=install, scene_sha256="v",
                           script_sha256="s", run=dict(ok=True, returncode=0, script_sha256="s",
                                                      script_rel_path="build.py")), use]
            self.assertEqual(self.check(chain), [])
            self.assertEqual(self.check(chain, [e]), [3,4])
            self.assertEqual(self.rep["totals"]["natural"]["entered_room"], 2)
            undo = event(5, "deploy_preview", "undone", undo=dict(room_id="new", restored_versions={"piece": "v"}))
            rollback = event(6, "world_expand", op="rollback_expansion", result=dict(removed_room_ids=["other"]))
            undo["timestamp"] = rollback["timestamp"] = chain[2]["timestamp"]
            self.assertEqual(self.check(chain[:-1] + [undo, rollback, use], [e]), [3, 4])
            if op == "deploy_expansion":
                pending = dict(chain[0], ok=False, outcome=dict(chain[0]["outcome"], sync_state="pending_sync",
                               live_sync={}, expansion_sha256="x", expansion=dict(ok=True, room_id="new",
                               expansion_sha256="x", world_version=2)))
                reconcile = event(0, "world_expand", op="reconcile_world", world_version=2, sync_state="synced",
                                  confirmed_expansions={"new": "x"}, live_sync=sync("main"))
                reconcile["timestamp"] = pending["timestamp"]
                self.assertEqual(self.check([pending, reconcile] + chain[1:], [e]), [3, 4])
                reconcile["outcome"]["confirmed_expansions"]["new"] = "wrong"
                self.assertEqual(self.check([pending, reconcile] + chain[1:], [e]), [3])
            for bad in (dict(e, actual="idle"), dict(e, status="partial"), dict(e, room_id="wrong"), dict(e, contact=False),
                        dict(e, decision_id="other"), dict(e, reached_target=False)):
                self.assertEqual(self.check(chain, [bad]), [])
            self.assertEqual(self.check(chain, [dict(e, source_sha256="old")]), [4])
            self.assertEqual(self.check(chain[::2]+[use], [e]), [3])
            self.assertEqual(self.check(chain[:2]+[event(5,"world_expand", op="rollback_expansion"),use], [e]), [])
            rb["live_item_versions"]["piece"] = "older"
            self.assertEqual(self.check(chain, [e]), [4])
            rb["live_item_versions"]["piece"] = "v"
            rb["live_room_id"] = "old"
            self.assertEqual(self.check(chain,[e]), [4])
            rb["live_room_id"] = "new"
            chain[1]["outcome"]["live_sync"] = sync("old")
            self.assertEqual(self.check(chain,[e]), [3])
            chain[1]["outcome"]["live_sync"] = sync("new")
            chain[0]["outcome"]["live_sync"]["skipped"] = True
            self.assertEqual(self.check(chain,[e]), [3])
            chain[0]["outcome"]["live_sync"] = sync("main")
            chain[0]["outcome"]["disk_state"] = "preview"
            self.assertEqual(self.check(chain,[e]), [3])

    def test_reuse(self):
        receipt = dict(ok=True, tool=dict(id="piece",verified=True,source_sha256="v"),
                       verify=dict(ok=True,returncode=0,script_sha256="v"))
        save = event(1, "save_reusable_tool", "tool_verified_saved", verified=True, source_sha256="v",tool=receipt)
        tool = dict(id="piece", actual_sha256="v", source_sha256="v", verified=True, invoked=True,
                    loaded_from_tools=True, call_count=1)
        args = dict(script_sha256="s", script_rel_path="build.py", run_argv=["python3","build.py"])
        run = dict(**args, ok=True, returncode=0, reused_tools=[tool])
        calls = [event(i, "code_workspace", run=run) for i in (2,3)]
        ledger = [dict(**args, call_count=1, decision_id=h["decision_id"], timestamp=h["timestamp"],
                       tool_id="piece", tool_sha256="v", provenance=h["trigger_source"], output_sha256="o",
                       input_signature=h["decision_id"], input_evidence="captured_full_arg_digest") for h in calls]
        for h, row in zip(calls,ledger):
            bound = dict(tool, **{k:row[k] for k in ("input_signature","input_evidence","output_sha256")})
            h["outcome"]["run"] = dict(run, reused_tools=[bound])
        self.assertEqual(self.check([save]+calls, ledger=ledger*2), [5])
        self.assertEqual(self.rep["totals"]["natural"]["reused"], 2)
        self.assertEqual(self.check(calls+[save], ledger=ledger), [])
        self.assertEqual(self.check([save,calls[0],dict(calls[1],trigger_source="focus_continuation",
                         focus_root_decision_id="2")], ledger=ledger), [])
        for key, val in (("input_signature","2"), ("input_evidence","unknown"), ("call_count",0),
                         ("tool_sha256","other"), ("provenance","manual"), ("script_sha256","other")):
            self.assertEqual(self.check([save]+calls, ledger=[ledger[0],{**ledger[1], key:val}]), [])

    def test_view_receipt_binds_observed_angle_and_version(self):
        def preview(n, version):
            return event(n, "preview_world", "preview_verified", preview=dict(
                preview_id="piece", source_sha256=version, model_sha256="mesh"+version,
                capture_sha256="fixed", view_hashes={"main":"fixed", "side":version}, verified_preview=True))
        for seen, expected in (({}, []), ({"side":"old"}, []), ({"main":"fixed"}, []), ({"side":"a"}, [2])):
            look = event(2, "inspect_visual", vision_used=True, source_sha256="a", visual={"seen_views":seen})
            self.assertEqual(self.check([preview(1, "a"), look, preview(3, "b")]), expected)

    def test_tool_recovery_preserves_unrecognized_files(self):
        import base64
        import hashlib
        from studio.tool_versions import recover_tool
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            journal = base / "state/tool_versions/demo/pending.json"
            journal.parent.mkdir(parents=True)
            target = base / "tools/demo.py"
            target.parent.mkdir()
            old = dict(id="demo", source_sha256=hashlib.sha256(b"old").hexdigest()[:16])
            new_hash = hashlib.sha256(b"new").hexdigest()
            (base / "tools/registry.json").write_text(json.dumps({"tools":[old]}))
            journal.write_text(json.dumps(dict(file=target.name, before=old,
                after=dict(old, source_sha256=new_hash[:16]), new_digest=new_hash,
                previous=base64.b64encode(b"old").decode())))
            target.write_bytes(b"independent")
            self.assertFalse(recover_tool(base, "demo")["ok"])
            self.assertEqual(target.read_bytes(), b"independent")
            self.assertTrue(journal.exists())
            target.write_bytes(b"new")
            self.assertTrue(recover_tool(base, "demo")["ok"])
            self.assertEqual(target.read_bytes(), b"old")
            self.assertFalse(journal.exists())

    def test_project_switch_keeps_draft_and_rejects_uninstalled_verdict(self):
        from types import SimpleNamespace
        from studio import projects, state
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            draft = dict(id="piece", stage="coding", retry_count=4, code="unfinished")
            state.save_active_project(draft, base)
            ctx = SimpleNamespace(base_dir=base, active_project=draft)
            self.assertFalse(projects.evaluate_project(ctx, {"verdict": "keep"}).outcome["ok"])
            self.assertTrue(projects.propose_project(ctx, {"op": "shelve"}).outcome["ok"])
            ctx.active_project = state.load_active_project(base)
            self.assertFalse(ctx.active_project)
            self.assertTrue(projects.propose_project(ctx, {"op": "resume", "id": "piece"}).outcome["ok"])
            self.assertEqual(state.load_active_project(base), draft)
            self.assertEqual(state.shelved_projects(base), {})

    def test_optional_checks_require_matching_evidence(self):
        import autonomous_studio
        with tempfile.TemporaryDirectory() as tmp:
            base, ws = Path(tmp) / "data", Path(tmp) / "ws"
            base.mkdir()
            (base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')
            folder = ws / "workspace"
            folder.mkdir(parents=True)
            def step(content, **extra):
                plan = dict(action="code_workspace", path="calc.py", content=content,
                            run_argv=["python3", "calc.py"], goal_id="calc", **extra)
                return autonomous_studio.step(apply_to_room=False, data_dir=base, workspace_root=ws,
                    trigger="isolated_test", llm_callable=lambda *_: plan)["outcome"]
            self.assertFalse(step("def skipped(): assert 1 == 2")["test_digest"])
            self.assertTrue(step("def check():\n    assert 1 == 1\ncheck()")["test_digest"])
            (folder / "expected.txt").write_text("42\n")
            bad, good = (step(f"print({n})", expected_stdout_path="expected.txt") for n in (41, 42))
            self.assertFalse(bad["test_passed"])
            self.assertTrue(good["test_passed"])
            self.assertTrue(report._check_identity(good))
            self.assertEqual(report._check_identity(bad), report._check_identity(good))
            driver = folder / "driver.py"
            driver.write_text("import calc\nassert calc is not None")
            args = ["python3", driver.name]
            self.assertFalse(step("def f(): return 42", test_argv=args)["test_digest"])
            driver.write_text("import calc\nassert calc.f() == 42")
            early = step("def f(:", test_argv=args)
            self.assertTrue(early["test_run"]["not_started"])
            bad, good = (step(f"def f(): return {n}", test_argv=args) for n in (41, 42))
            self.assertFalse(bad["test_passed"])
            self.assertTrue(good["test_passed"])
            self.assertTrue(report._check_identity(good))
            self.assertEqual(report._check_identity(bad), report._check_identity(good))

            self.assertEqual(report._check_identity(early), report._check_identity(good))

    def test_python_tool_needs_direct_call_and_other_pending_tool_does_not_block(self):
        import mac_workspace
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            mac_workspace.workspace_write("helper.py", "class C:\n    def __init__(self): pass\ndef f(n): return n", root=ws)
            saved = mac_workspace.tool_save("helper", "helper", "helper.py", "example",
                                           verified_cmd=["python3", "helper.py"], root=ws)
            self.assertTrue(saved["verified"], saved)
            pending = ws / "state/tool_versions/other/pending.json"
            pending.parent.mkdir(parents=True)
            pending.write_text("{}")
            def run(line):
                mac_workspace.workspace_write("caller.py", "import helper\n" + line, root=ws)
                result = mac_workspace.workspace_run(["python3", "caller.py"], root=ws, provenance="isolated_test")
                self.assertTrue(result["ok"], result)
                return result["reused_tools"]
            self.assertEqual(run("helper.C()"), [])
            self.assertEqual(run("helper.f(1)")[0]["call_count"], 1)
            self.assertFalse(run("helper.f(1)\nhelper.f(object())")[0]["input_signature"])

    def test_node_call_requires_explicit_invocation_and_complete_input(self):
        import mac_workspace
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            mac_workspace.workspace_write("helper.mjs", "export const twice = n => n * 2", root=ws)
            saved = mac_workspace.tool_save("helper", "helper", "helper.mjs", "double",
                                           verified_cmd=["node", "helper.mjs"], root=ws)
            self.assertTrue(saved["verified"], saved)
            def run(source):
                mac_workspace.workspace_write("caller.mjs", source, root=ws)
                result = mac_workspace.workspace_run(["node", "caller.mjs"], root=ws, provenance="isolated_test")
                self.assertTrue(result["ok"], result)
                return result["reused_tools"]
            self.assertEqual(run("import '../tools/helper.mjs'"), [])
            signatures = [run(f"await globalThis.callTool('helper','twice',{n})")[0]["input_signature"]
                          for n in ("1", "2", "1", "NaN")]
            self.assertTrue(signatures[0])
            self.assertNotEqual(signatures[0], signatures[1])
            self.assertEqual(signatures[0], signatures[2])
            self.assertFalse(signatures[3])
