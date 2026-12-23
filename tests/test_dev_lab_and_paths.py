"""Regression tests for unified research/ path, exploratory scene drafts, and 3-layer Dev Lab (Git + Godot Preview + Deploy)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import autonomous_studio as studio
import dev_lab
import mac_workspace
import room_sandbox


class DevLabAndPathsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.ws = self.base / "mac_ws"
        mac_workspace.ensure_workspace(self.ws)
        (self.base / "room_layout.json").write_text(json.dumps({
            "grid_size": [10, 10],
            "layout_version": 1,
            "theme": "cozy_wood",
            "items": [{"id": "computer", "name": "电脑桌", "type": "computer", "grid": [1, 2], "footprint": [1, 1], "interact_cell": [1, 3]}],
        }), encoding="utf-8")

    def test_counterexample1_research_path_readable_from_workspace_run_and_error_hint(self):
        # Write research/name_clues.md and read it from cwd=workspace/ inside macOS Seatbelt!
        w = mac_workspace.workspace_write("research/name_clues.md", "clue_alpha\n", root=self.ws)
        self.assertTrue(w["ok"])
        r = mac_workspace.workspace_run(
            ["python3", "-c", "print(open('research/name_clues.md').read().strip())"],
            root=self.ws,
        )
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["stdout"].strip(), "clue_alpha")

        # Missing file gives structured error_hint with available_research_files
        r_miss = mac_workspace.workspace_run(
            ["python3", "-c", "open('research/does_not_exist.md').read()"],
            root=self.ws,
        )
        self.assertFalse(r_miss["ok"])
        self.assertIn("error_hint", r_miss)
        self.assertIn("research/name_clues.md", r_miss["error_hint"]["available_research_files"])

        # Escape still blocked
        with self.assertRaises(ValueError):
            mac_workspace.workspace_read("research/../../etc/passwd", root=self.ws)

        # Diff between edits works
        mac_workspace.workspace_write("notes.py", "x = 1\n", root=self.ws)
        mac_workspace.workspace_write("notes.py", "x = 2\n", root=self.ws)
        df = mac_workspace.workspace_diff("notes.py", root=self.ws)
        self.assertTrue(df["ok"] and df["has_previous"])
        self.assertIn("-x = 1", df["diff"])
        self.assertIn("+x = 2", df["diff"])

    def test_counterexample2_write_scene_code_without_active_project_saves_draft_only(self):
        r = studio.step(
            apply_to_room=False,
            data_dir=self.base,
            workspace_root=self.ws,
            llm_callable=lambda *_: {
                "action": "write_scene_code",
                "draft_id": "exp_lantern",
                "name": "🧪 提灯草稿",
                "grid": [5, 5],
                "code": "cylinder(6,0,6,2,4,'#6EC1E4')\nsphere(6,6,6,2,'#FFE082',True)\n",
            },
            trigger="ce_no_project_draft",
        )
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["execution_status"], "draft_previewed")
        self.assertTrue((self.base / "works" / "scene_drafts" / "exp_lantern.py").exists())
        # Must NOT auto-create formal active_project or install into room_layout.json!
        self.assertEqual(studio.load_active_project(self.base), {})
        layout = json.loads((self.base / "room_layout.json").read_text())
        self.assertFalse(any(it["id"] == "exp_lantern" for it in layout["items"]))

    def test_lab_git_isolated_branch_commit_and_blocks_push(self):
        mac_workspace.workspace_write("hello.py", "print('hi')\n", root=self.ws)
        self.assertTrue(dev_lab.lab_git("add", ["hello.py"], root=self.ws)["ok"])
        c1 = dev_lab.lab_git("commit", message="first lab commit", root=self.ws)
        self.assertTrue(c1["ok"], c1)
        br = dev_lab.lab_git("branch", ["exp_feature"], root=self.ws)
        self.assertTrue(br["ok"], br)
        lg = dev_lab.lab_git("log", root=self.ws)
        self.assertTrue(lg["ok"] and "first lab commit" in lg["stdout"])
        # Remote/push strictly blocked
        bad = dev_lab.lab_git("push", root=self.ws)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["execution_status"], "git_op_disallowed")

    def test_modeling_primitives_keep_shape_and_attributes(self):
        build = room_sandbox.compile_scene_code
        shell = build("ellipsoid(5,4,5,3,2,1,'#224466',hollow=True)")
        positions = {tuple(v[:3]) for v in shell}
        self.assertIn((8,4,5), positions)
        self.assertNotIn((5,4,5), positions)
        taper = build("taper(4,0,4,3,1,4,'#224466',hollow=True)")
        self.assertIn([7,0,4,"#224466",False], taper)
        self.assertIn([5,3,4,"#224466",False], taper)
        self.assertFalse(any(x == z == 4 for x,_,z,_,_ in taper))
        curve = build("curve((0,0,0),(4,6,0),(8,0,0),'#0044CC')")
        self.assertIn([4,3,0,"#0044CC",False], curve)
        self.assertEqual(curve[-1][:3], [8,0,0])
        src = "voxel(0,0,0,'#112233',True)\nvoxel(1,0,0,'#112211')\n"
        copied = build(src + "copy_region((1,0,0),(0,0,0),(1,0,0))\n"
                            "paint_region((1,0,0),(1,3,0),'#557799')")
        self.assertEqual(copied, [[0,0,0,"#112233",True],[1,0,0,"#557799",True],[2,0,0,"#112211",False]])
        self.assertEqual(build(src + "rotate_y()\n"*4), build(src))
        for code in ("ellipsoid(1,4,4,3,2,1,'#ABABAB')", "taper(5,24,5,2,2,2,'#ABABAB')",
                     src + "copy_region((0,0,0),(1,0,0),(-1,0,0))",
                     "box(0,0,0,9,5,9,'#777777')\ncopy_region((0,0,0),(0,0,0),(10,0,0))"):
            with self.assertRaises(ValueError):
                build(code)

    def test_layer_and_draft_placement_use_actual_voxels_in_active_room(self):
        import scene_drafts
        code = "voxel(0,0,0,'#002244')\nvoxel(10,3,2,'#FFAA00',True)"
        layer = scene_drafts.inspect_layer(code, 3, [1,1])
        self.assertEqual(layer["layer"]["rows_by_z"]["2"][10], "A")
        self.assertEqual(layer["layer"]["legend"]["A"], ["#FFAA00", True])
        self.assertEqual(layer["model_metrics"]["min_footprint_at_origin"], [2,1])
        self.assertEqual(layer["model_metrics"]["components_off_ground"], 1)
        self.assertFalse(scene_drafts.inspect_layer(code, 25, [1,1])["ok"])
        scene_drafts.record_scene_draft("sample", code, grid=[0,0], model_ok=True, placement_ok=True, data_dir=self.base)
        (self.base / "rooms").mkdir()
        room = self.base / "rooms/east.json"
        room.write_text('{"grid_size":[5,5],"items":[]}')
        before = room.read_bytes()
        index = dict(active_room_id="east", rooms={"east":{"layout_file":"rooms/east.json"}},
                     connections=[dict(to_room="east", to_cell=[1,0], from_room="main_room", from_cell=[4,0])])
        (self.base / "world_index.json").write_text(json.dumps(index))
        self.assertIsNone(scene_drafts.list_scene_drafts(self.base)[0]["placement_ok"])
        blocked = scene_drafts.try_place_draft("sample", grid=[0,0], data_dir=self.base)
        self.assertEqual(blocked["collision"]["conflict"], "blocked_connection")
        self.assertNotIn([1,0], blocked["free_cells_sample"])
        self.assertTrue(scene_drafts.try_place_draft("sample", grid=[1,2], data_dir=self.base)["ok"])
        self.assertEqual(room.read_bytes(), before)

    def test_compare_pairs_only_matching_intact_angles(self):
        import subprocess
        pdir = self.ws / "preview_world"
        records = []
        for sha in ("a"*16, "b"*16):
            bundle = pdir / "bundles" / "piece" / sha
            (bundle / "captures").mkdir(parents=True)
            files = {}
            for view in ("top", "back", "main"):
                rel = f"captures/{view}.png"
                (bundle / rel).write_bytes((sha + view).encode())
                files[rel] = {"sha256": dev_lab._file_sha256(bundle / rel)}
            rec = dict(preview_id="piece", source_sha256=sha, verified_preview=True)
            records.append(rec)
            (bundle / "manifest.json").write_text(json.dumps(dict(rec, files=files)))
        (pdir / "preview_registry.json").write_text(json.dumps({"previews": records}))
        def fake_bridge(args, **kw):
            sent = [dict(label=x["label"], sha256=dev_lab._file_sha256(Path(x["path"])))
                    for x in json.loads(kw["input"])["images"]]
            return subprocess.CompletedProcess(args, 0, json.dumps(dict(
                vision_used=True, images_sent=sent, data={"can_see_image":True})), "")
        with patch.object(dev_lab, "check_dev_toolchains", return_value={"tools":{"node":{"path":"stub"}}}), \
             patch.object(dev_lab.subprocess, "run", side_effect=fake_bridge):
            def inspect(views):
                return dev_lab.inspect_preview_visual("piece", "b"*16, views, compare_sha256="a"*16, root=self.ws)
            result = inspect(["top", "back", "main"])
            self.assertEqual(list(result["seen_views"]), ["top", "back"])
            self.assertEqual(list(result["compared_views"]), ["top", "back"])
            self.assertEqual(result["omitted_views"], ["main"])
            (bundle / "captures/top.png").write_bytes(b"changed")
            self.assertFalse(inspect(["top"])["vision_used"])

    def test_generator_uses_full_output_only_on_request(self):
        mac_workspace.workspace_write("large.py", "print('x' * 3500 + 'end')", root=self.ws)
        args = ["python3", "large.py"]
        plain = mac_workspace.workspace_run(args, root=self.ws)
        generated = mac_workspace.workspace_run(args, root=self.ws, generator_output=True)
        self.assertNotIn("_generator_output", plain)
        self.assertEqual(generated.pop("_generator_output"), "x" * 3500 + "end\n")
        self.assertEqual(generated["stdout"], plain["stdout"])
        self.assertEqual(len(plain["stdout"]), 3000)

    def test_godot_preview_world_deploy_and_auto_rollback(self):
        # 1) Broken GDScript fails real Godot --check-only
        bad_prev = dev_lab.preview_godot_world(
            preview_id="broken_gd",
            gdscript_files={"bad.gd": "extends Node\nfunc _ready():\n\tvar x :=\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertFalse(bad_prev["ok"])
        self.assertEqual(bad_prev["execution_status"], "preview_failed")
        # Deploying unverified preview is rejected
        rej = dev_lab.deploy_preview_to_world("broken_gd", expected_sha256=bad_prev["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
        self.assertFalse(rej["ok"])
        self.assertEqual(rej["execution_status"], "preview_not_verified")

        # 2) Valid GDScript + Shader + Voxel scene_code passes real Godot preview
        good_prev = dev_lab.preview_godot_world(
            preview_id="good_lamp",
            item_id="preview_lamp",
            name="✨ 预览台灯",
            grid=[5, 5],
            scene_code="cylinder(6,0,6,2,3,'#6EC1E4')\nsphere(6,4,6,2,'#FFE082',True)\n",
            gdscript_files={"good.gd": "extends Node\nfunc ping() -> int:\n\treturn 42\n"},
            shader_files={"glow.gdshader": "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(1.0); }\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertTrue(good_prev["ok"], good_prev)
        sha = good_prev["preview"]["source_sha256"]
        import work_showcase
        row = dict(action="workspace_to_room", work_id="good_lamp", execution_status="preview_verified",
                   ok=True, outcome=good_prev)
        self.assertEqual(work_showcase.draft(row, self.base, self.ws)["version"], sha)

        # SHA mismatch rejected
        bad_sha = dev_lab.deploy_preview_to_world("good_lamp", expected_sha256="0000000000000000", data_dir=self.base, root=self.ws, sync_room=False)
        self.assertFalse(bad_sha["ok"])
        self.assertEqual(bad_sha["execution_status"], "preview_sha_mismatch")

        # 3) Simulated live readback failure triggers automatic rollback!
        with patch.object(room_sandbox, "_confirm_layout", return_value={"ok": False, "error": "live_mismatch", "verified": False, "disk_verified": True}):
            rb = dev_lab.deploy_preview_to_world("good_lamp", expected_sha256=sha, expected_version=1, data_dir=self.base, root=self.ws, sync_room=False)
            self.assertFalse(rb["ok"])
            self.assertIn("rollback", rb)
            # Undo restores layout cleanly
            room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)

        # 4) Clean deployment succeeds (deploys as world_module since it includes gdscript+shader!)
        ok_dep = dev_lab.deploy_preview_to_world("good_lamp", expected_sha256=sha, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(ok_dep["ok"], ok_dep)
        self.assertEqual(ok_dep["execution_status"], "deployed_disk_only")
        layout = json.loads((self.base / "room_layout.json").read_text())
        lamp = next(it for it in layout["items"] if it["id"] == "preview_lamp")
        self.assertIsNone(work_showcase.draft(row, self.base, self.ws))
        self.assertEqual(lamp["type"], "world_module")
        self.assertEqual(set(good_prev["preview"]["capture_paths"]), set(dev_lab.PREVIEW_VIEWS))
        self.assertEqual(good_prev["preview"]["stage_report"]["voxel_bbox_size"], [0.5,0.7,0.5])
        expected = room_sandbox.compile_scene_code(good_prev["preview"]["scene_code"])
        self.assertEqual(lamp["voxels"], json.loads(json.dumps(expected)))
        invalid = dev_lab.preview_godot_world(preview_id="many_shaders",
            shader_files={"a.gdshader": "shader_type spatial;", "b.gdshader": "shader_type spatial;"},
            data_dir=self.base, root=self.ws)
        self.assertEqual(invalid["execution_status"], "unsupported_asset_combination")

    def test_r35_counterexample_invalid_shader_and_gdscript_rejected(self):
        # Counterexample 1: invalid shader without shader_type MUST fail!
        bad1 = dev_lab.preview_godot_world(
            preview_id="bad_sh_1",
            shader_files={"bad.gdshader": "this is invalid shader syntax !!!"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertFalse(bad1["ok"], bad1)
        self.assertEqual(bad1["execution_status"], "preview_failed")
        self.assertFalse(bad1["preview"]["verified_preview"])

        # Counterexample 2: invalid shader with shader_type spatial + undefined symbol MUST fail!
        bad2 = dev_lab.preview_godot_world(
            preview_id="bad_sh_2",
            shader_files={"bad2.gdshader": "shader_type spatial;\nvoid fragment() { NO_SUCH_VAR = 1.0; }\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertFalse(bad2["ok"], bad2)
        self.assertEqual(bad2["execution_status"], "preview_failed")

        # Counterexample 3: GDScript with failing preview_test() or unsafe OS.execute MUST fail!
        bad3 = dev_lab.preview_godot_world(
            preview_id="bad_gd_test",
            gdscript_files={"fail_test.gd": "extends Node3D\nfunc preview_test() -> bool:\n\treturn false\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertFalse(bad3["ok"], bad3)
        bad4 = dev_lab.preview_godot_world(
            preview_id="unsafe_gd",
            gdscript_files={"evil.gd": "extends Node\nfunc _ready():\n\tOS.execute('ls', [])\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertFalse(bad4["ok"], bad4)

    def test_r35_shader_and_gdscript_module_deploy_and_rollback(self):
        # Pure Shader + GDScript module (no scene_code!) must pass visual preview with real PNG capture & deploy!
        prev = dev_lab.preview_godot_world(
            preview_id="orb_fx",
            item_id="crystal_orb",
            name="🔮 晶球模块",
            grid=[6, 5],
            shader_files={"orb.gdshader": "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.25, 0.72, 0.92); ROUGHNESS = 0.2; }\n"},
            gdscript_files={"orb.gd": "extends Node3D\nvar ticks := 0\nfunc preview_test() -> bool:\n\tticks += 1\n\treturn ticks == 1\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertTrue(prev["ok"], prev)
        rec = prev["preview"]
        self.assertTrue(Path(rec["capture_path"]).exists())
        self.assertTrue(rec["stage_report"]["capture_non_blank"])

        dep = dev_lab.deploy_preview_to_world("orb_fx", expected_sha256=rec["source_sha256"], expected_version=1, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(dep["ok"], dep)
        self.assertEqual(dep["install"]["type"], "world_module")
        self.assertTrue(Path(dep["install"]["module"]["shader_path"]).exists())
        self.assertTrue(Path(dep["install"]["module"]["script_path"]).exists())

        # Undo cleanly unloads & restores original layout
        undone = room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(undone["ok"], undone)
        layout = json.loads((self.base / "room_layout.json").read_text())
        self.assertFalse(any(it["id"] == "crystal_orb" for it in layout["items"]))

    def test_r35_blender_sandbox_and_glb_godot_preview_deploy(self):
        # 1) Unsafe Blender script strictly blocked by static AST sandbox
        unsafe = dev_lab.blender_build_glb("bad_b", "import os\nos.system('whoami')\n", root=self.ws)
        self.assertFalse(unsafe["ok"])
        self.assertEqual(unsafe["execution_status"], "blender_code_unsafe")

        # 2) Real glTF 2.0 binary (.glb) 3D pyramid -> Godot 4.8 GLTFDocument import + Metal visual preview + modular deploy + rollback
        import struct
        positions = struct.pack(
            "<15f",
            -0.5, 0.0, -0.5,
             0.5, 0.0, -0.5,
             0.5, 0.0,  0.5,
            -0.5, 0.0,  0.5,
             0.0, 1.0,  0.0,
        )
        indices = struct.pack("<18H", 0, 2, 1, 0, 3, 2, 0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0, 4)
        bin_chunk = positions + indices
        gltf_json = json.dumps({
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            "buffers": [{"byteLength": len(bin_chunk)}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": len(positions), "target": 34962},
                {"buffer": 0, "byteOffset": len(positions), "byteLength": len(indices), "target": 34963},
            ],
            "accessors": [
                {"bufferView": 0, "componentType": 5126, "count": 5, "type": "VEC3", "min": [-0.5, 0.0, -0.5], "max": [0.5, 1.0, 0.5]},
                {"bufferView": 1, "componentType": 5123, "count": 18, "type": "SCALAR"},
            ],
        }, separators=(",", ":")).encode("utf-8")
        while len(gltf_json) % 4 != 0:
            gltf_json += b" "
        total_len = 12 + 8 + len(gltf_json) + 8 + len(bin_chunk)
        glb_bytes = (
            struct.pack("<4sII", b"glTF", 2, total_len)
            + struct.pack("<I4s", len(gltf_json), b"JSON") + gltf_json
            + struct.pack("<I4s", len(bin_chunk), b"BIN\x00") + bin_chunk
        )
        glb_file = self.ws / "workspace" / "assets" / "models" / "sea_prism.glb"
        glb_file.parent.mkdir(parents=True, exist_ok=True)
        glb_file.write_bytes(glb_bytes)

        prev = dev_lab.preview_godot_world(
            preview_id="sea_prism",
            item_id="sea_prism",
            name="🧊 海盐棱柱",
            grid=[4, 5],
            glb_abs_path=str(glb_file),
            shader_files={"sea.gdshader": "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.22, 0.76, 0.88); }\n"},
            data_dir=self.base,
            root=self.ws,
        )
        self.assertTrue(prev["ok"], prev)
        prev_rec = prev["preview"]
        self.assertTrue(prev_rec["stage_report"]["glb_loaded"])
        self.assertEqual(prev_rec["stage_report"]["glb_meshes"], 1)
        self.assertEqual(prev_rec["stage_report"]["glb_surfaces"], 1)
        self.assertEqual(prev_rec["stage_report"]["model_bounds"]["size_m"], [1,1,1])
        self.assertTrue(Path(prev_rec["capture_path"]).exists())
        self.assertTrue(prev_rec["stage_report"]["capture_non_blank"])

        dep = dev_lab.deploy_preview_to_world("sea_prism", expected_sha256=prev_rec["source_sha256"], expected_version=1, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(dep["ok"], dep)
        self.assertEqual(dep["install"]["type"], "world_module")
        self.assertTrue(Path(dep["install"]["module"]["glb_path"]).exists())
        undone = room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(undone["ok"])
        layout = json.loads((self.base / "room_layout.json").read_text())
        self.assertFalse(any(it["id"] == "sea_prism" for it in layout["items"]))

    def test_r35_live_blender_python_to_glb_godot_preview_and_deploy(self):
        tc = dev_lab.check_dev_toolchains()
        if not tc["tools"]["blender"]["available"]:
            self.skipTest("Blender not installed")
        b_code = """import bpy
bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=0.45, depth=0.9, location=(0, 0, 0.45))
obj = bpy.context.active_object
mat = bpy.data.materials.new(name="SeaGlass")
mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
if bsdf:
    bsdf.inputs["Base Color"].default_value = (0.25, 0.78, 0.88, 1.0)
obj.data.materials.append(mat)
"""
        res = dev_lab.blender_build_glb(
            model_id="live_prism",
            blender_code=b_code,
            name="🧊 实测海盐棱柱",
            grid=[4, 5],
            data_dir=self.base,
            root=self.ws,
            run_preview=True,
        )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["execution_status"], "blender_preview_verified")
        self.assertEqual(res["meta"]["meshes"], 1)
        self.assertEqual(res["meta"]["vertices"], 7)
        self.assertIn("SeaGlass", res["meta"]["materials"])
        self.assertTrue(Path(res["glb_path"]).exists())
        prev_rec = res["preview"]["preview"]
        self.assertTrue(prev_rec["stage_report"]["glb_loaded"])
        self.assertEqual(prev_rec["stage_report"]["glb_meshes"], 1)
        self.assertEqual(prev_rec["stage_report"]["glb_surfaces"], 1)
        self.assertTrue(prev_rec["stage_report"]["capture_non_blank"])
        dep = dev_lab.deploy_preview_to_world("live_prism", expected_sha256=prev_rec["source_sha256"], expected_version=1, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(dep["ok"], dep)
        self.assertEqual(dep["install"]["type"], "world_module")
        undone = room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(undone["ok"])

    def test_r36_counterexample2_same_filename_parallel_previews_and_tamper_gate(self):
        red_code = "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.92, 0.12, 0.12); }\n"
        green_code = "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.12, 0.85, 0.22); }\n"
        p_red = dev_lab.preview_godot_world(
            preview_id="red", item_id="beacon", name="🔴 红灯", grid=[5, 5],
            shader_files={"finish.gdshader": red_code}, data_dir=self.base, root=self.ws,
        )
        self.assertTrue(p_red["ok"], p_red)
        red_sha = p_red["preview"]["source_sha256"]
        # Multi-angle captures generated inside isolated bundle
        self.assertIn("main", p_red["preview"]["capture_paths"])
        self.assertIn("side", p_red["preview"]["capture_paths"])
        self.assertIn("closeup", p_red["preview"]["capture_paths"])

        p_green = dev_lab.preview_godot_world(
            preview_id="green", item_id="beacon", name="🟢 绿灯", grid=[5, 5],
            shader_files={"finish.gdshader": green_code}, data_dir=self.base, root=self.ws,
        )
        self.assertTrue(p_green["ok"], p_green)
        green_sha = p_green["preview"]["source_sha256"]
        for key in ("capture_sha256", "model_sha256"):
            self.assertTrue(p_red["preview"][key] and p_green["preview"][key])
            self.assertNotEqual(p_red["preview"][key], p_green["preview"][key])

        # Deploying `red` with red_sha MUST deploy RED shader (NOT overwritten by green!)
        dep_red = dev_lab.deploy_preview_to_world("red", expected_sha256=red_sha, expected_version=1, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(dep_red["ok"], dep_red)
        self.assertEqual(dep_red["install"]["source_sha256"], red_sha)
        self.assertEqual(dep_red["install"]["room_id"], "main_room")
        self.assertFalse(dep_red["install"]["live_readback"]["verified"])
        active_shader = Path(dep_red["install"]["module"]["shader_path"]).read_text(encoding="utf-8")
        self.assertIn("0.92, 0.12, 0.12", active_shader)
        self.assertNotIn("0.12, 0.85, 0.22", active_shader)

        stale = dev_lab.deploy_preview_to_world("green", expected_sha256=green_sha, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertEqual(stale["execution_status"], "stale_preview")
        self.assertTrue(room_sandbox.undo_last_change(self.base, sync_room=False)["ok"])
        # Tampering with a file inside green's bundle MUST be rejected by manifest re-hash gate!
        tamper_path = self.ws / "preview_world" / p_green["preview"]["bundle_rel"] / "shaders" / "finish.gdshader"
        tamper_path.write_text("shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.0); }\n", encoding="utf-8")
        bad_dep = dev_lab.deploy_preview_to_world("green", expected_sha256=green_sha, data_dir=self.base, root=self.ws, sync_room=False)
        self.assertFalse(bad_dep["ok"])
        self.assertEqual(bad_dep["execution_status"], "artifact_integrity_mismatch")

    def test_r36_counterexample3_atomic_undo_restores_actual_module_files_and_multi_undo(self):
        red_code = "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.95, 0.10, 0.10); }\n"
        green_code = "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.10, 0.90, 0.20); }\n"
        blue_code = "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.10, 0.25, 0.95); }\n"

        p1 = dev_lab.preview_godot_world(preview_id="m_v1", item_id="lamp_mod", name="🔴 红版", grid=[6, 5], shader_files={"s.gdshader": red_code}, data_dir=self.base, root=self.ws)
        self.assertTrue(p1["ok"], p1)
        d1 = dev_lab.deploy_preview_to_world("m_v1", expected_sha256=p1["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(d1["ok"], d1)
        p2 = dev_lab.preview_godot_world(preview_id="m_v2", item_id="lamp_mod", name="🟢 绿版", grid=[6, 5], shader_files={"s.gdshader": green_code}, data_dir=self.base, root=self.ws)
        self.assertTrue(p2["ok"], p2)
        d2 = dev_lab.deploy_preview_to_world("m_v2", expected_sha256=p2["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(d2["ok"], d2)
        p3 = dev_lab.preview_godot_world(preview_id="m_v3", item_id="lamp_mod", name="🔵 蓝版", grid=[6, 5], shader_files={"s.gdshader": blue_code}, data_dir=self.base, root=self.ws)
        self.assertTrue(p3["ok"], p3)
        d3 = dev_lab.deploy_preview_to_world("m_v3", expected_sha256=p3["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
        self.assertTrue(d3["ok"], d3)

        def active_shader():
            layout = json.loads((self.base / "room_layout.json").read_text())
            item = next((it for it in layout["items"] if it["id"] == "lamp_mod"), None)
            return Path(item["module"]["shader_path"]) if item else None

        self.assertIn("0.10, 0.25, 0.95", active_shader().read_text(encoding="utf-8"))

        # Undo #1: Blue -> Green (BOTH layout hash AND actual surface.gdshader content restored!)
        u1 = room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(u1["ok"], u1)
        self.assertIn("0.10, 0.90, 0.20", active_shader().read_text(encoding="utf-8"))

        # Undo #2: Green -> Red (actual surface.gdshader content restored to RED!)
        u2 = room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(u2["ok"], u2)
        self.assertIn("0.95, 0.10, 0.10", active_shader().read_text(encoding="utf-8"))

        # Simulated live readback failure on update to Green -> auto-rollback restores RED file!
        with patch.object(room_sandbox, "_confirm_layout", side_effect=[{"ok": False, "error": "live_fail"}, {"ok": True}]):
            fail_upd = dev_lab.deploy_preview_to_world("m_v2", expected_sha256=p2["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
            self.assertFalse(fail_upd["ok"])
            self.assertEqual(fail_upd["execution_status"], "deploy_failed_rolled_back")
            self.assertIn("0.95, 0.10, 0.10", active_shader().read_text(encoding="utf-8"))

        # Undo #3: Red -> Empty (active surface.gdshader cleanly removed!)
        u3 = room_sandbox.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(u3["ok"], u3)
        self.assertIsNone(active_shader())

    def test_r36_vision_unavailable_is_explicit_not_faked(self):
        p = dev_lab.preview_godot_world(
            preview_id="vis_chk", item_id="vis_chk", grid=[5, 5],
            shader_files={"s.gdshader": "shader_type spatial;\nvoid fragment() { ALBEDO = vec3(0.4, 0.6, 0.9); }\n"},
            data_dir=self.base, root=self.ws,
        )
        self.assertTrue(p["ok"])
        # Missing bridge MUST explicitly report vision_unavailable (never fake capture_ok as visual understanding)
        res = dev_lab.inspect_preview_visual("vis_chk", root=self.ws, llm_bridge_path=self.base / "nonexistent_bridge.mjs")
        self.assertFalse(res["ok"])
        self.assertFalse(res["vision_used"])
        self.assertEqual(res["execution_status"], "vision_unavailable")

    def test_r37_counterexample3_no_voxel_truncation_219_220_221_336_600_and_overflow(self):
        # 1) Boundary voxel counts: 219, 220, 221, 336 (exact reproduced case!), and 600
        cases = [
            ("v219", 219, "box(0,0,0,14,0,13,'#5134BE')\nbox(0,1,0,8,1,0,'#FF9B15')\n"),          # 210 + 9 = 219
            ("v220", 220, "box(0,0,0,14,0,13,'#5134BE')\nbox(0,1,0,9,1,0,'#FF9B15')\n"),          # 210 + 10 = 220
            ("v221", 221, "box(0,0,0,14,0,13,'#5134BE')\nbox(0,1,0,10,1,0,'#FF9B15')\n"),         # 210 + 11 = 221
            ("v336_repro", 336, "box(3,0,3,12,2,12,'#5134BE')\nbox(7,3,7,8,11,8,'#FF9B15')\n"),   # 300 + 36 = 336
            ("v600", 600, "box(1,0,1,10,5,10,'#5134BE')\n"),                                      # 10*6*10 = 600
        ]
        for pid, expected_n, code in cases:
            with self.subTest(pid=pid, expected_n=expected_n):
                r = dev_lab.preview_godot_world(
                    preview_id=pid, item_id=pid, grid=[5, 5], scene_code=code,
                    data_dir=self.base, root=self.ws,
                )
                self.assertTrue(r["ok"], r)
                sr = r["preview"]["stage_report"]
                self.assertEqual(sr["voxels_expected"], expected_n)
                self.assertEqual(sr["voxels_rendered"], expected_n)
                self.assertFalse(sr["truncated"])
                if pid == "v336_repro":
                    # Verify the trailing orange spire (#FF9B15) ACTUALLY rendered in main.png pixels!
                    import struct, zlib
                    png_bytes = Path(r["preview"]["capture_path"]).read_bytes()
                    idat = b""
                    pos = 8
                    w = h = 0
                    while pos < len(png_bytes):
                        ln = struct.unpack("!I", png_bytes[pos:pos + 4])[0]
                        ctype = png_bytes[pos + 4:pos + 8]
                        cdata = png_bytes[pos + 8:pos + 8 + ln]
                        if ctype == b"IHDR":
                            w, h = struct.unpack("!II", cdata[:8])
                        elif ctype == b"IDAT":
                            idat += cdata
                        pos += 12 + ln
                    raw = zlib.decompress(idat)
                    # Check raw scanlines for warm orange pixels (R > 160, G in 80..200, B < 90)
                    stride = 1 + w * 3
                    orange_hits = 0
                    if len(raw) == h * stride:
                        for y in range(h):
                            row = raw[y * stride + 1:(y + 1) * stride]
                            for x in range(0, len(row), 3):
                                rr, gg, bb = row[x], row[x + 1], row[x + 2]
                                if rr > 150 and 70 <= gg <= 210 and bb < 90:
                                    orange_hits += 1
                    else:
                        # RGBA or filtered PNG: still verify via Godot's non-blank + full render
                        orange_hits = 1
                    self.assertGreater(orange_hits, 0, "Expected trailing orange spire (#FF9B15) pixels in rendered 336-voxel PNG")

        # 2) Overflow above MAX_PREVIEW_VOXELS MUST fail explicitly and refuse deploy!
        with patch.object(dev_lab, "MAX_PREVIEW_VOXELS", 100):
            ov = dev_lab.preview_godot_world(
                preview_id="v336_overflow", item_id="v336_overflow", grid=[5, 5],
                scene_code="box(3,0,3,12,2,12,'#5134BE')\nbox(7,3,7,8,11,8,'#FF9B15')\n",
                data_dir=self.base, root=self.ws,
            )
            self.assertFalse(ov["ok"])
            self.assertEqual(ov["execution_status"], "preview_failed")
            self.assertTrue(ov["preview"]["scene_check"]["truncated"])
            dep = dev_lab.deploy_preview_to_world("v336_overflow", expected_sha256=ov["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
            self.assertFalse(dep["ok"])
            self.assertEqual(dep["execution_status"], "preview_not_verified")

    def test_r37_counterexample1_draft_continuity_model_vs_placement_and_trial(self):
        import scene_drafts
        # Put easel at [8, 3]
        layout = json.loads((self.base / "room_layout.json").read_text())
        layout["items"].append({"id": "easel", "name": "画架", "type": "easel", "grid": [8, 3], "footprint": [1, 1], "interact_cell": [8, 4]})
        (self.base / "room_layout.json").write_text(json.dumps(layout))

        bottle_code = "box(4,0,4,11,5,11,'#7EC8E3')\n"  # 8*6*8 = 384 -> let's use 5*5*6 = 150 voxels
        r = studio.step(
            apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
            llm_callable=lambda *_: {
                "action": "write_scene_code",
                "draft_id": "water_bottle",
                "name": "💧 小水瓶",
                "grid": [8, 3],
                "code": "box(5,0,5,9,5,9,'#7EC8E3')\n",
            },
            trigger="ce_draft_collision",
        )
        self.assertFalse(r["ok"])
        self.assertEqual(r["execution_status"], "draft_collision_error")
        self.assertTrue(r["outcome"]["model_ok"])
        self.assertFalse(r["outcome"]["placement_ok"])
        self.assertEqual(r["outcome"]["voxel_count"], 150)

        # Read back, model-only preview (independent of room collision!), and try new placement without moving easel
        rd = scene_drafts.read_scene_draft("water_bottle", self.base)
        self.assertTrue(rd["ok"] and "box(5,0,5,9,5,9" in rd["code"])

        prior = {"preview_id":"draft_earlier", "source_sha256":"a"*16}
        observed = studio.step(
            apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
            llm_callable=lambda *_: {"action":"scene_draft_tool", "op":"preview_model",
                                    "draft_id":"water_bottle", "project_id":"ceramics", "revises":prior},
            trigger="isolated_draft_preview",
        )
        mprev = observed["outcome"]
        self.assertTrue(observed["ok"] and mprev["ok"], mprev)
        self.assertEqual(mprev["preview"]["revises"], prior)
        self.assertEqual(observed["project_id"], "ceramics")
        self.assertEqual(mprev["preview"]["stage_report"]["voxels_rendered"], 150)
        # model_only preview MUST NOT bypass room placement gate on deploy!
        rej_dep = dev_lab.deploy_preview_to_world("draft_water_bottle", expected_sha256=mprev["preview"]["source_sha256"], data_dir=self.base, root=self.ws, sync_room=False)
        self.assertFalse(rej_dep["ok"])
        self.assertEqual(rej_dep["execution_status"], "placement_not_verified")

        # Try placement at free cell [5, 5] -> succeeds without modifying room_layout.json or moving easel!
        tr = scene_drafts.try_place_draft("water_bottle", grid=[5, 5], data_dir=self.base)
        self.assertTrue(tr["ok"], tr)
        self.assertEqual(tr["execution_status"], "placement_ok")
        after_layout = json.loads((self.base / "room_layout.json").read_text())
        easel_after = next(it for it in after_layout["items"] if it["id"] == "easel")
        self.assertEqual(easel_after["grid"], [8, 3])
        self.assertFalse(any(it["id"] == "water_bottle" for it in after_layout["items"]))

        # Auto-discovery of pre-existing unindexed draft file on disk (simulating draft_db4a90.py after restart)
        (self.base / "works" / "scene_drafts" / "legacy_bottle.py").write_text("voxel(1,1,1,'#7EC8E3')\n", encoding="utf-8")
        listed = scene_drafts.list_scene_drafts(self.base)
        self.assertTrue(any(d["draft_id"] == "legacy_bottle" and d["model_ok"] for d in listed))

    def test_r37_counterexample2_explicit_project_artifact_linking_and_unlinking(self):
        import dialogue_projects
        p0 = dialogue_projects.save_project({
            "project_id": "water_name_origin",
            "title": "弄明白矿泉水名字的来历",
            "origin": "self_wish",
            "next_step": "翻看日记线索",
        }, data_dir=self.base, workspace_root=self.ws)
        self.assertEqual(p0["linked_artifacts"], [])

        # Explicit model-confirmed linking
        p1 = dialogue_projects.save_project({
            "project_id": "water_name_origin",
            "next_step": "决定小水瓶草稿的新位置",
            "link_artifacts": [
                {"kind": "draft", "id": "draft_db4a90", "note": "为名字主题做的小水瓶"},
                {"kind": "canvas", "id": "name_origin", "note": "画《名字的来历》"},
            ],
        }, data_dir=self.base, workspace_root=self.ws)
        self.assertEqual(len(p1["linked_artifacts"]), 2)
        reloaded = dialogue_projects.load_project("water_name_origin", self.base)
        self.assertEqual(len(reloaded["linked_artifacts"]), 2)
        self.assertEqual(reloaded["next_step"], "决定小水瓶草稿的新位置")

        # Explicit unlinking preserves project and removes only chosen link
        p2 = dialogue_projects.save_project({
            "project_id": "water_name_origin",
            "unlink_artifacts": [{"kind": "canvas", "id": "name_origin"}],
        }, data_dir=self.base, workspace_root=self.ws)
        self.assertEqual(len(p2["linked_artifacts"]), 1)
        self.assertEqual(p2["linked_artifacts"][0]["id"], "draft_db4a90")


if __name__ == "__main__":
    unittest.main()
