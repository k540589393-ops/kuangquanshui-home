#!/usr/bin/env python3
"""
《矿泉水的家》三层自主开发环境 (Lab → Preview World → Formal World)

1. 实验室 (Lab):
   - 独立工作区（~/Documents/Kuangquanshui/workspace/）内的本地 Git 仓库与分支（隔离于宿主项目仓库，禁推远端）。
   - 工具链探测（python3 / node / git / godot / blender，缺项如实回报）。
   - 受控 Blender 5.x Python 建模、网格/材质检查与后台 GLB 导出。
2. 预览世界 (Preview World):
   - 独立 Godot 4 预览工程（<ws_root>/preview_world/），隔离端口与存档。
   - 真实编译并渲染 Shader、真实实例化运行 GDScript、真实加载 Blender GLB 与体素 scene_code，
     使用独立相机与光照渲染 384x288 PNG 截图、校验非空画面并计算前后像素差异。
3. 正式世界 (Formal World):
   - 支持体素 scene_code、Blender GLB 模型、Shader 材质与受控 GDScript 交互模块的独立加载、卸载、
     版本核验、碰撞/可达性/锁检查、快照保留与失败自动回滚。
"""
from __future__ import annotations

import ast
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import home_storage
import mac_workspace
import room_sandbox
import room_commit
from home_storage import atomic_write_json

ALLOWED_GIT_OPS = frozenset({"init", "status", "diff", "add", "commit", "branch", "checkout", "log", "show"})
FORBIDDEN_GIT_FLAGS = ("--git-dir", "--work-tree", "--exec-path", "-c", "remote", "push", "pull", "fetch", "clone", "submodule")

ALLOWED_BLENDER_IMPORTS = frozenset({"bpy", "bmesh", "math", "mathutils", "random", "colorsys", "itertools"})
FORBIDDEN_BLENDER_CALLS = frozenset({"open", "exec", "eval", "compile", "__import__", "input", "breakpoint"})

FORBIDDEN_GDSCRIPT_PATTERNS = (
    r"\bOS\s*\.\s*(execute|create_process|shell_open|kill|set_environment|get_environment)\b",
    r"\bDirAccess\b",
    r"\bFileAccess\b",
    r"\bHTTPRequest\b",
    r"\bHTTPClient\b",
    r"\bStreamPeerTCP\b",
    r"\bWebSocketPeer\b",
    r"\bJavaScriptBridge\b",
    r"\bGDExtension\b",
)

VALID_SHADER_TYPES = frozenset({"spatial", "canvas_item", "particles", "sky", "fog"})
MAX_PREVIEW_VOXELS = 8000
PREVIEW_VIEWS = ("main", "side", "closeup", "top", "back")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def check_dev_toolchains() -> dict:
    """Honestly probes available local engineering tools on this Mac."""
    tools = {}
    for name in ("python3", "node", "git", "godot", "blender"):
        found = shutil.which(name)
        if not found and name == "godot" and Path("/Applications/Godot.app/Contents/MacOS/Godot").exists():
            found = "/Applications/Godot.app/Contents/MacOS/Godot"
        if not found and name == "blender" and Path("/Applications/Blender.app/Contents/MacOS/Blender").exists():
            found = "/Applications/Blender.app/Contents/MacOS/Blender"
        tools[name] = {"available": bool(found), "path": found or ""}
    return {
        "ok": True,
        "tools": tools,
        "blender_note": (
            "本机 Blender 可用，支持后台 Python 建模、网格/材质检查、导出 GLB 并导入 Godot 预览与部署。"
            if tools["blender"]["available"]
            else "本机未安装 Blender；体素建模、GDScript 与 Shader 均可在 Godot 4 预览世界独立运行。"
        ),
    }


def _check_safe_blender_code(code: str) -> tuple[bool, str]:
    """Static AST safety gate for Blender Python scripts (blocks host FS/shell/network)."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"SyntaxError at line {exc.lineno}: {exc.msg}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top not in ALLOWED_BLENDER_IMPORTS:
                    return False, f"Disallowed import in Blender sandbox: {alias.name!r} (allowed: {sorted(ALLOWED_BLENDER_IMPORTS)})"
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if top not in ALLOWED_BLENDER_IMPORTS:
                return False, f"Disallowed import-from in Blender sandbox: {node.module!r}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_BLENDER_CALLS:
                return False, f"Disallowed call in Blender sandbox: {node.func.id}()"
            if isinstance(node.func, ast.Attribute) and node.func.attr in ("save_as_mainfile", "open_mainfile", "quit_blender"):
                return False, f"Disallowed bpy call in Blender sandbox: {node.func.attr}()"
    return True, ""


def _check_safe_gdscript(code: str) -> tuple[bool, str]:
    """Static safety gate for user-generated GDScript modules deployed into the formal room."""
    for pat in FORBIDDEN_GDSCRIPT_PATTERNS:
        m = re.search(pat, code)
        if m:
            return False, f"Disallowed host/network API in room module GDScript: {m.group(0)}"
    return True, ""


def lab_git(
    op: str,
    args: list[str] | None = None,
    message: str = "",
    root: Path | None = None,
) -> dict:
    """
    Executes safe local-only Git operations strictly jailed to <ws_root>/workspace/.
    Never touches the host project's Git repository, global Git config, or any remote.
    """
    base = mac_workspace.ensure_workspace(root)
    ws_dir = (base / "workspace").resolve()
    git_bin = shutil.which("git")
    if not git_bin:
        return {"ok": False, "execution_status": "git_unavailable", "error": "git binary not found"}

    op_clean = str(op or "").strip().lower()
    if op_clean not in ALLOWED_GIT_OPS:
        return {
            "ok": False,
            "execution_status": "git_op_disallowed",
            "error": f"Disallowed git operation {op_clean!r} (allowed: {sorted(ALLOWED_GIT_OPS)})",
        }

    extra = [str(a) for a in (args or [])]
    for a in extra:
        if any(a == bad or a.startswith(bad + "=") for bad in FORBIDDEN_GIT_FLAGS) or ".." in Path(a).parts:
            return {"ok": False, "execution_status": "git_arg_disallowed", "error": f"Disallowed git argument: {a!r}"}

    clean_env = {
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(base),
        "LANG": "en_US.UTF-8",
        "GIT_DIR": str(ws_dir / ".git"),
        "GIT_WORK_TREE": str(ws_dir),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }

    if op_clean != "init" and not (ws_dir / ".git").exists():
        subprocess.run([git_bin, "init", "-b", "main"], cwd=str(ws_dir), env=clean_env, capture_output=True, text=True, timeout=8.0)

    if op_clean == "init":
        cmd = [git_bin, "init", "-b", "main"]
    elif op_clean == "commit":
        msg = str(message or "lab checkpoint").strip()[:160]
        cmd = [
            git_bin,
            "-c", "user.name=Kuangquanshui",
            "-c", "user.email=kuangquanshui@localhost",
            "commit", "-m", msg,
        ] + extra
    elif op_clean == "status":
        cmd = [git_bin, "status", "--short"] + extra
    elif op_clean == "log":
        cmd = [git_bin, "log", "--oneline", "-n", "10"] + extra
    else:
        cmd = [git_bin, op_clean] + extra

    try:
        proc = subprocess.run(cmd, cwd=str(ws_dir), env=clean_env, capture_output=True, text=True, timeout=10.0)
        ok = proc.returncode == 0
        out = mac_workspace._sanitize_text(proc.stdout, 3000)
        err = mac_workspace._sanitize_text(proc.stderr, 2000)
        mac_workspace.update_computer_live(
            mode="code",
            title=f"Git · {op_clean}",
            lines=(out or err or f"exit {proc.returncode}").splitlines()[:6],
            status="成功" if ok else f"失败 (exit {proc.returncode})",
            source="workspace/.git",
            root=base,
        )
        return {
            "ok": ok,
            "op": op_clean,
            "returncode": proc.returncode,
            "repo_dir": str(ws_dir),
            "stdout": out,
            "stderr": err,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "op": op_clean, "execution_status": "timeout", "error": "git command timed out"}


def _ensure_preview_project(base: Path) -> Path:
    pdir = base / "preview_world"
    for sub in ("scripts", "shaders", "scenes", "models", "captures", "bundles"):
        (pdir / sub).mkdir(parents=True, exist_ok=True)
    main_scene = pdir / "scenes" / "PreviewMain.tscn"
    if not main_scene.exists():
        main_scene.write_text('[gd_scene format=3]\n\n[node name="PreviewMain" type="Node3D"]\n', encoding="utf-8")
    proj_file = pdir / "project.godot"
    proj_text = (
        'config_version=5\n\n[application]\nconfig/name="KuangquanshuiPreviewWorld"\n'
        'run/main_scene="res://scenes/PreviewStage.tscn"\n'
        'config/features=PackedStringArray("4.8", "Forward Plus")\n\n'
        '[display]\nwindow/size/viewport_width=384\nwindow/size/viewport_height=288\n'
        'window/size/borderless=true\nwindow/size/unfocusable=true\nwindow/size/no_focus=true\n'
    )
    proj_file.write_text(proj_text, encoding="utf-8")
    reg_file = pdir / "preview_registry.json"
    if not reg_file.exists():
        atomic_write_json(reg_file, {"previews": []})
    return pdir


def _write_preview_stage(pdir: Path) -> None:
    """Writes the real 3D camera + lighting + model/voxel/shader/GDScript visual verification runner."""
    source = Path(__file__).resolve().parents[1]
    room_sandbox._atomic_copy_file(source / "scripts/voxel/voxel_mesh_builder.gd", pdir / "scripts/room_voxel_mesh.gd")
    room_sandbox._atomic_copy_file(source / "shaders/voxel_sunny_bright.gdshader", pdir / "shaders/voxel_sunny_bright.gdshader")
    runner_gd = r'''extends Node3D

const RoomMesh = preload("res://scripts/room_voxel_mesh.gd")

func _xyz(v: Vector3) -> Array:
	return [snappedf(v.x, 0.0001), snappedf(v.y, 0.0001), snappedf(v.z, 0.0001)]

func _frame_model(cam: Camera3D, bounds: AABB, view: String) -> void:
	var direction := Vector3(1.0, 0.73, 1.0).normalized()
	var up := Vector3.UP
	match view:
		"side": direction = Vector3.LEFT
		"back": direction = Vector3.FORWARD
		"top":
			direction = Vector3.UP
			up = Vector3.FORWARD
		"closeup": direction = Vector3(0.30, 0.18, 1.0).normalized()
	var center := bounds.get_center()
	var axes := Basis.looking_at(-direction, up)
	var aspect := get_viewport().get_visible_rect().size.aspect()
	var margin := 1.035 if view == "closeup" else 1.15
	var tangent := tan(deg_to_rad(38.0) * 0.5)
	var half_height := 0.001
	var distance := 0.001
	var depth := 0.0
	# Project all eight corners. Perspective needs clearance for the nearest corner too.
	for i in range(8):
		var q := axes.transposed() * (bounds.get_endpoint(i) - center)
		var need := maxf(absf(q.y), absf(q.x) / aspect) * margin
		half_height = maxf(half_height, need)
		depth = maxf(depth, absf(q.z))
		distance = maxf(distance, q.z + need / tangent)
	if view in ["side", "top", "back"]:
		distance = depth + maxf(1.0, half_height)
		cam.set_orthogonal(2.0 * half_height, 0.001, distance + depth + 1.0)
	else:
		distance = maxf(distance, depth + 0.01)
		cam.set_perspective(38.0, maxf(0.001, (distance - depth) * 0.25), distance + depth + 1.0)
	cam.global_transform = Transform3D(axes, center + direction * distance)

func _ready() -> void:
	var cfg_path := ProjectSettings.globalize_path("res://preview_job.json")
	var cfg := {}
	if FileAccess.file_exists(cfg_path):
		var parsed = JSON.parse_string(FileAccess.get_file_as_string(cfg_path))
		if parsed is Dictionary:
			cfg = parsed

	# 1. Real Environment + Lighting + Camera3D
	var world_env := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.84, 0.91, 0.96)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(0.95, 0.96, 1.0)
	env.ambient_light_energy = 0.65
	world_env.environment = env
	add_child(world_env)

	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-42.0, 36.0, 0.0)
	sun.light_energy = 1.35
	sun.shadow_enabled = true
	add_child(sun)

	var cam := Camera3D.new()
	cam.position = Vector3(2.4, 1.9, 2.4)
	cam.fov = 38.0
	add_child(cam)
	cam.look_at(Vector3(0.0, 0.55, 0.0), Vector3.UP)

	var subject_root := Node3D.new()
	var fp: Array = cfg.get("footprint", [1, 1])
	subject_root.name = "WorldModuleRoot"
	subject_root.rotation_degrees.y = float(cfg.get("rotation", 0))
	add_child(subject_root)

	var report := {
		"glb_loaded": false,
		"glb_meshes": 0,
		"glb_surfaces": 0,
		"voxel_nodes": 0,
		"shaders_checked": [],
		"scripts_executed": [],
		"errors": [],
		"capture_ok": false,
		"capture_width": 0,
		"capture_height": 0,
		"capture_non_blank": false,
		"capture_mean_rgb": [0.0, 0.0, 0.0],
	}

	# 2. Load GLB model if specified
	var glb_rel := str(cfg.get("glb_rel", ""))
	var mesh_targets: Array[GeometryInstance3D] = []
	if glb_rel != "":
		var glb_abs := ProjectSettings.globalize_path("res://" + glb_rel)
		var doc := GLTFDocument.new()
		var st := GLTFState.new()
		var err := doc.append_from_file(glb_abs, st)
		if err != OK:
			report["errors"].append("GLTFDocument.append_from_file failed: err=" + str(err))
		else:
			var scene := doc.generate_scene(st)
			if scene == null:
				report["errors"].append("GLTFDocument.generate_scene returned null")
			else:
				subject_root.add_child(scene)
				var stack: Array[Node] = [scene]
				while stack.size() > 0:
					var n: Node = stack.pop_back()
					if n is MeshInstance3D and n.mesh != null:
						mesh_targets.append(n)
						report["glb_meshes"] = int(report["glb_meshes"]) + 1
						report["glb_surfaces"] = int(report["glb_surfaces"]) + n.mesh.get_surface_count()
					for c in n.get_children():
						stack.append(c)
				if int(report["glb_meshes"]) == 0:
					report["errors"].append("GLB imported 0 MeshInstance3D nodes")
				else:
					report["glb_loaded"] = true

	# 3. Use the room's actual face culling, vertex colors and material paths.
	var voxels: Array = cfg.get("voxels", [])
	var voxels_expected := int(cfg.get("voxels_expected", voxels.size()))
	report["voxels_expected"] = voxels_expected
	report["voxels_rendered"] = 0
	report["truncated"] = false
	if not voxels.is_empty():
		var builder := RoomMesh.new(0.1)
		for v in voxels:
			if v is Array and v.size() >= 4:
				builder.set_voxel(int(v[0]), int(v[1]), int(v[2]), Color(str(v[3])), v.size() >= 5 and bool(v[4]))
		var geom := builder.build_mesh_node("CustomVoxelItem")
		geom.position = Vector3(-0.5 * float(fp[0]), 0.0, -0.5 * float(fp[1]))
		subject_root.add_child(geom)
		for child in geom.get_children():
			if child is MeshInstance3D and child.mesh != null:
				mesh_targets.append(child)
		var built := builder._voxels.size()
		report["voxel_nodes"] = built
		report["voxels_rendered"] = built if not mesh_targets.is_empty() else 0
		if int(report["voxels_rendered"]) != voxels_expected:
			report["truncated"] = true
			report["errors"].append("Voxel mesh does not match submitted geometry")

	# Fallback geometry so shader-only or script-only previews genuinely render on a 3D surface
	if mesh_targets.is_empty() and voxels.is_empty() and glb_rel.is_empty():
		var sphere := MeshInstance3D.new()
		var sm := SphereMesh.new()
		sm.radius = minf(float(fp[0]), float(fp[1])) * 0.32
		sm.height = sm.radius * 2.0
		sphere.mesh = sm
		sphere.position = Vector3(0.0, sm.radius + 0.05, 0.0)
		subject_root.add_child(sphere)
		mesh_targets.append(sphere)

	# 4. Real Shader compilation & material attachment
	var shader_rels: Array = cfg.get("shader_files", [])
	for srel in shader_rels:
		var spath := ProjectSettings.globalize_path("res://" + str(srel))
		var stxt := FileAccess.get_file_as_string(spath)
		var sh_ok := true
		var sh_err := ""
		var has_type := false
		for valid_t in ["shader_type spatial", "shader_type canvas_item", "shader_type particles", "shader_type sky", "shader_type fog"]:
			if stxt.find(valid_t) != -1:
				has_type = true
				break
		if not has_type:
			sh_ok = false
			sh_err = "SHADER ERROR: missing valid shader_type declaration"
			report["errors"].append(str(srel) + ": " + sh_err)
		else:
			var sh := Shader.new()
			sh.code = stxt
			var mat := ShaderMaterial.new()
			mat.shader = sh
			for mi in mesh_targets:
				mi.material_override = mat
		report["shaders_checked"].append({"file": str(srel), "header_ok": sh_ok, "error": sh_err})

	# 5. Real GDScript instantiation & execution in the preview scene
	var script_rels: Array = cfg.get("gdscript_files", [])
	for gdrel in script_rels:
		var gd_res = load("res://" + str(gdrel))
		if gd_res == null:
			report["errors"].append("Failed to load GDScript: " + str(gdrel))
			report["scripts_executed"].append({"file": str(gdrel), "ok": false, "error": "load returned null"})
			continue
		var inst = gd_res.new()
		var exec_info := {"file": str(gdrel), "ok": true, "called": []}
		if inst is Node:
			inst.name = "ModuleBehavior"
			subject_root.add_child(inst)
			exec_info["called"].append("_ready")
		else:
			report["errors"].append("Module behavior must extend Node")
		if inst != null and inst.has_method("preview_test"):
			var test_res = inst.call("preview_test")
			exec_info["called"].append("preview_test")
			exec_info["preview_test_result"] = str(test_res)
			if test_res is bool and not test_res:
				exec_info["ok"] = false
				report["errors"].append("preview_test() returned false in " + str(gdrel))
		report["scripts_executed"].append(exec_info)

	# 6. Wait 3 rendered frames so Metal/Forward+ compiles shaders and draws geometry
	await get_tree().process_frame
	await get_tree().process_frame
	await get_tree().process_frame

	# 7. Measure after transforms and behavior setup, including off-origin GLB nodes.
	var bounds := AABB()
	var local_bounds := AABB()
	var have_bounds := false
	for target in mesh_targets:
		if not is_instance_valid(target) or not target.is_inside_tree() or not target.is_visible_in_tree():
			continue
		var box: AABB = target.global_transform * target.get_aabb()
		if not box.is_finite() or box.size.length_squared() <= 0.0:
			continue
		var local_box: AABB = (subject_root.global_transform.affine_inverse() * target.global_transform) * target.get_aabb()
		bounds = bounds.merge(box) if have_bounds else box
		local_bounds = local_bounds.merge(local_box) if have_bounds else local_box
		have_bounds = true
	report["captured_views"] = {}
	var cap_views: Array = []
	if not have_bounds:
		report["errors"].append("No visible geometry with measurable bounds")
	else:
		var dims := _xyz(bounds.size)
		report["model_bounds"] = {"size_m": dims, "min_m": _xyz(bounds.position), "max_m": _xyz(bounds.end)}
		if not voxels.is_empty():
			report["voxel_bbox_size"] = dims
		elif glb_rel != "":
			# GLB origin is the center of the declared footprint. Report overhang without moving the art.
			var width := 2.0 * maxf(absf(local_bounds.position.x), absf(local_bounds.end.x))
			var length_z := 2.0 * maxf(absf(local_bounds.position.z), absf(local_bounds.end.z))
			report["model_bounds"]["min_centered_footprint"] = [maxi(1, ceili(width - 0.0001)), maxi(1, ceili(length_z - 0.0001))]
			report["model_bounds"]["extends_footprint"] = width > float(fp[0]) + 0.0001 or length_z > float(fp[1]) + 0.0001
		var extra: Dictionary = cfg.get("extra_captures", {})
		var paths := {"main": str(cfg.get("capture_rel", ""))}
		paths.merge(extra)
		for view in paths:
			if not str(paths[view]).is_empty():
				cap_views.append({"name": view, "rel": paths[view]})
	for vcfg in cap_views:
		_frame_model(cam, bounds, str(vcfg["name"]))
		await get_tree().process_frame
		await RenderingServer.frame_post_draw
		var img := get_viewport().get_texture().get_image()
		if img == null or img.get_width() <= 0 or img.get_height() <= 0:
			report["errors"].append("Viewport capture failed (" + str(vcfg["name"]) + "): empty image")
			continue
		var w := img.get_width()
		var h := img.get_height()
		var r_sum := 0.0
		var g_sum := 0.0
		var b_sum := 0.0
		var samples := 0
		# A saturated surface can have the same luminance as the background.
		var low := Vector3.ONE
		var high := Vector3.ZERO
		for y in range(0, h, 4):
			for x in range(0, w, 4):
				var c := img.get_pixel(x, y)
				r_sum += c.r
				g_sum += c.g
				b_sum += c.b
				var rgb := Vector3(c.r, c.g, c.b)
				low = low.min(rgb)
				high = high.max(rgb)
				samples += 1
		var cap_abs := ProjectSettings.globalize_path("res://" + str(vcfg["rel"]))
		var save_err := img.save_png(cap_abs)
		var spread := high - low
		var v_non_blank := maxf(spread.x, maxf(spread.y, spread.z)) > 0.02
		report["captured_views"][str(vcfg["name"])] = {"ok": save_err == OK, "non_blank": v_non_blank, "width": w, "height": h}
		if str(vcfg["name"]) == "main":
			report["capture_ok"] = (save_err == OK)
			report["capture_width"] = w
			report["capture_height"] = h
			report["capture_non_blank"] = v_non_blank
			if samples > 0:
				report["capture_mean_rgb"] = [snapped(r_sum / samples, 0.001), snapped(g_sum / samples, 0.001), snapped(b_sum / samples, 0.001)]
			if not v_non_blank:
				report["errors"].append("Captured preview frame is blank/uniform (all RGB channel ranges <= 0.02)")

	var out_path := ProjectSettings.globalize_path("res://preview_report.json")
	var f := FileAccess.open(out_path, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(report, "  "))
		f.close()
	print("PREVIEW_STAGE_DONE")
	get_tree().quit(0)
'''
    (pdir / "scenes" / "preview_runner.gd").write_text(runner_gd, encoding="utf-8")
    stage_tscn = (
        '[gd_scene load_steps=2 format=3]\n\n'
        '[ext_resource type="Script" path="res://scenes/preview_runner.gd" id="1"]\n\n'
        '[node name="PreviewStage" type="Node3D"]\n'
        'script = ExtResource("1")\n'
    )
    (pdir / "scenes" / "PreviewStage.tscn").write_text(stage_tscn, encoding="utf-8")


def blender_build_glb(
    model_id: str,
    blender_code: str,
    name: str = "",
    grid: list[int] | None = None,
    footprint: list[int] | None = None,
    rotation: int = 0,
    shader_files: dict[str, str] | None = None,
    gdscript_files: dict[str, str] | None = None,
    proposal: str = "",
    data_dir: Path | None = None,
    root: Path | None = None,
    run_preview: bool = True,
    interaction: dict | None = None,
    model_only: bool = False,
) -> dict:
    """
    Controlled Blender 5.x Python modeling -> mesh/material inspection -> GLB export -> Godot visual preview.
    Strictly restricted to <ws_root>/workspace/assets/models/ with static AST safety check & timeout.
    """
    base = mac_workspace.ensure_workspace(root)
    blender_bin = check_dev_toolchains()["tools"]["blender"]["path"]
    if not blender_bin:
        return {"ok": False, "execution_status": "blender_unavailable", "error": "Blender binary not found on this Mac"}

    safe_id = re.sub(r"[^a-z0-9_]", "_", str(model_id or f"model_{int(datetime.datetime.now().timestamp())}").lower()).strip("_") or "model_1"
    ok_ast, ast_err = _check_safe_blender_code(str(blender_code or ""))
    if not ok_ast:
        return {"ok": False, "execution_status": "blender_code_unsafe", "error": ast_err, "model_id": safe_id}

    models_dir = base / "workspace" / "assets" / "models"
    jobs_dir = base / "workspace" / "blender_jobs"
    models_dir.mkdir(parents=True, exist_ok=True)
    jobs_dir.mkdir(parents=True, exist_ok=True)

    # Save versioned source script inside workspace so she can diff/git/iterate
    src_rel = f"assets/models/{safe_id}_build.py"
    write_res = mac_workspace.workspace_write(src_rel, str(blender_code), root=base)
    source_sha256 = hashlib.sha256(str(blender_code).encode()).hexdigest()[:16]
    if not write_res.get("ok") or write_res.get("source_sha256") != source_sha256:
        return {"ok": False, "execution_status": "blender_source_not_saved", "model_id": safe_id,
                "error": write_res.get("error") or "Saved source does not match the submitted model"}

    glb_path = models_dir / f"{safe_id}.glb"
    blend_path = models_dir / f"{safe_id}.blend"
    meta_path = jobs_dir / f"{safe_id}_meta.json"
    runner_path = jobs_dir / f"{safe_id}_runner.py"

    # Build isolated Blender runner
    runner_src = f"""import bpy, json, traceback, sys
from mathutils import Vector

bpy.ops.wm.read_factory_settings(use_empty=True)
meta = {{"ok": False, "model_id": {safe_id!r}, "meshes": 0, "vertices": 0, "faces": 0, "materials": [], "bbox_size": [0,0,0], "error": ""}}
try:
    user_code = open({str(base / 'workspace' / src_rel)!r}, "r", encoding="utf-8").read()
    exec(compile(user_code, {src_rel!r}, "exec"), {{"bpy": bpy}})
    bpy.context.view_layer.update()
    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    meta["meshes"] = len(mesh_objs)
    if not mesh_objs:
        raise ValueError("Blender script produced 0 MESH objects")
    verts = 0
    faces = 0
    mats = set()
    mins = [1e9, 1e9, 1e9]
    maxs = [-1e9, -1e9, -1e9]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for o in mesh_objs:
        ev = o.evaluated_get(depsgraph)
        me = ev.to_mesh()
        verts += len(me.vertices)
        faces += len(me.polygons)
        for m in me.materials:
            if m:
                mats.add(m.name)
        for corner in ev.bound_box:
            wc = ev.matrix_world @ Vector(corner)
            for i in range(3):
                mins[i] = min(mins[i], float(wc[i]))
                maxs[i] = max(maxs[i], float(wc[i]))
        ev.to_mesh_clear()
    if verts == 0:
        raise ValueError("Blender MESH objects have 0 vertices")
    meta["vertices"] = verts
    meta["faces"] = faces
    meta["materials"] = sorted(mats)
    meta["bbox_size"] = [round(maxs[i] - mins[i], 4) for i in range(3)]
    bpy.ops.wm.save_as_mainfile(filepath={str(blend_path)!r})
    has_shape_keys = any(o.data.shape_keys is not None for o in mesh_objs)
    exported = bpy.ops.export_scene.gltf(filepath={str(glb_path)!r}, export_format="GLB", export_materials="EXPORT", export_apply=not has_shape_keys)
    if "FINISHED" not in exported:
        raise ValueError("GLB export did not finish")
    meta["ok"] = True
except Exception as exc:
    meta["error"] = f"{{type(exc).__name__}}: {{exc}}"
    meta["traceback"] = traceback.format_exc()[-1200:]
with open({str(meta_path)!r}, "w", encoding="utf-8") as mf:
    json.dump(meta, mf, ensure_ascii=False, indent=2)
sys.exit(0 if meta["ok"] else 1)
"""
    meta_path.unlink(missing_ok=True)
    runner_path.write_text(runner_src, encoding="utf-8")

    clean_env = {
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(base),
        "LANG": "en_US.UTF-8",
    }
    try:
        proc = subprocess.run(
            [blender_bin, "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(runner_path)],
            cwd=str(models_dir),
            env=clean_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=45.0,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "execution_status": "blender_timeout", "error": "Blender execution timed out (45s)", "model_id": safe_id}

    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {"ok": False, "error": "no meta produced"}
    if proc.returncode != 0 or not meta.get("ok") or not glb_path.is_file() or not glb_path.stat().st_size:
        mac_workspace.update_computer_live(
            mode="tool",
            title=f"Blender 建模失败 · {safe_id}",
            lines=[str(meta.get("error", "unknown error"))[:80]],
            status="建模报错（可修改后重试）",
            source=src_rel,
            root=base,
        )
        return {
            "ok": False,
            "execution_status": "blender_build_failed",
            "model_id": safe_id,
            "source_file": src_rel,
            "source_sha256": source_sha256,
            "meta": meta,
            "stderr": mac_workspace._sanitize_text(proc.stderr, 1000),
        }

    glb_sha = hashlib.sha256(glb_path.read_bytes()).hexdigest()[:16]
    mac_workspace.update_computer_live(
        mode="tool",
        title=f"Blender 导出 GLB · {safe_id}",
        lines=[
            f"网格: {meta['meshes']} · 顶点: {meta['vertices']} · 面: {meta['faces']}",
            f"尺寸: {meta['bbox_size']} · 材质: {', '.join(meta['materials']) or '默认'}",
            f"产物: assets/models/{safe_id}.glb ({glb_path.stat().st_size} bytes)",
        ],
        status="GLB 导出成功",
        source=src_rel,
        root=base,
    )

    preview_res = None
    if run_preview:
        preview_res = preview_godot_world(
            preview_id=safe_id,
            item_id=safe_id,
            name=name or f"🧊 {safe_id}",
            grid=grid,
            footprint=footprint,
            rotation=rotation,
            glb_abs_path=str(glb_path), model_only=model_only,
            interaction=interaction,
            shader_files=shader_files,
            gdscript_files=gdscript_files,
            proposal=proposal,
            data_dir=data_dir,
            root=base,
        )

    ok_all = bool(meta.get("ok")) and (True if preview_res is None else bool(preview_res.get("ok")))
    return {
        "ok": ok_all,
        "execution_status": ("blender_exported" if preview_res is None and ok_all else
                             "blender_preview_verified" if ok_all else "blender_exported_preview_failed"),
        "model_id": safe_id,
        "source_file": src_rel,
        "source_sha256": source_sha256,
        "glb_rel": f"assets/models/{safe_id}.glb",
        "glb_path": str(glb_path),
        "glb_sha256": glb_sha,
        "blend_path": str(blend_path),
        "meta": meta,
        "preview": preview_res,
    }


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _verify_bundle_manifest(bundle_dir: Path, expected_sha256: str = "") -> tuple[bool, str, dict]:
    """Recomputes SHA-256 of every file in an immutable preview bundle against manifest.json."""
    man_path = bundle_dir / "manifest.json"
    if not man_path.exists():
        return False, f"Missing immutable manifest.json in {bundle_dir}", {}
    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    if expected_sha256 and str(manifest.get("source_sha256", "")) != expected_sha256:
        return False, f"Manifest source_sha256 mismatch: expected {expected_sha256}, got {manifest.get('source_sha256')}", manifest
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    for rel, info in files.items():
        fp = bundle_dir / rel
        if not fp.resolve().is_relative_to(bundle_dir.resolve()) or not fp.is_file():
            return False, f"Missing artifact file in bundle: {rel}", manifest
        actual_sha = _file_sha256(fp)
        if actual_sha != str(info.get("sha256", "")):
            return False, f"Tampered/mismatched artifact {rel}: expected {info.get('sha256')}, got {actual_sha}", manifest
    return True, "", manifest


def preview_godot_world(
    preview_id: str = "",
    item_id: str = "",
    name: str = "",
    grid: list[int] | None = None,
    footprint: list[int] | None = None,
    rotation: int = 0,
    scene_code: str = "",
    gdscript_files: dict[str, str] | None = None,
    shader_files: dict[str, str] | None = None,
    glb_abs_path: str = "",
    proposal: str = "",
    model_only: bool = False,
    data_dir: Path | None = None,
    root: Path | None = None,
    generator: dict | None = None,
    interaction: dict | None = None,
) -> dict:
    """
    Real Visual + Runtime Godot 4 Preview World Verification with Immutable Versioned Bundles:
      1. Computes deterministic `source_sha256` and isolates EVERY file inside
         `preview_world/bundles/<preview_id>/<source_sha256>/` (zero cross-preview overwrites!).
      2. Validates voxel `scene_code` via room_sandbox (geometry + collision + BFS) if provided.
      3. Runs `--check-only` on all GDScripts + static host-safety check.
      4. Runs real Metal/Forward+ Godot 4 `PreviewStage.tscn` capturing perspective and orthographic views,
         compiling & attaching every Shader, instantiating & running every GDScript (`_ready` + `preview_test()`),
         and rejecting blank frames or any SHADER/SCRIPT/GLTF errors!
      5. Writes immutable `manifest.json` with per-file SHA-256 and indexes `preview_registry.json` by `(preview_id, source_sha256)`.
    """
    if (len(shader_files or {}) > 1 or len(gdscript_files or {}) > 1
            or (scene_code.strip() and glb_abs_path)):
        return {"ok": False, "execution_status": "unsupported_asset_combination",
                "error": "Choose one geometry (voxels or GLB), up to one shader and one behavior."}
    if not (scene_code.strip() or glb_abs_path or shader_files or gdscript_files):
        return {"ok": False, "execution_status": "empty_preview_artifact", "error": "No model source"}
    base = mac_workspace.ensure_workspace(root)
    pdir = _ensure_preview_project(base)
    _write_preview_stage(pdir)

    pid = re.sub(r"[^a-z0-9_]", "_", str(preview_id or item_id or f"prev_{int(datetime.datetime.now().timestamp())}").lower()).strip("_") or "preview_1"
    iid = re.sub(r"[^a-z0-9_]", "_", str(item_id or pid).lower()).strip("_") or pid
    gxy = [int(grid[0]), int(grid[1])] if (isinstance(grid, list) and len(grid) == 2) else [5, 5]
    fp = [int(footprint[0]), int(footprint[1])] if (isinstance(footprint, list) and len(footprint) == 2) else [1, 1]

    # Pre-compute deterministic source_sha256 BEFORE writing files so bundle path is content-addressed & isolated!
    hasher = hashlib.sha256()
    stamp = room_commit.binding(data_dir) if not model_only else {}
    interaction = {k: v for k, v in (interaction or {}).items()
                   if k in ("interact_label", "interact_pose", "walkable")}
    if (interaction.get("interact_pose", "idle") not in ("idle", "inspect_low", "read", "paint", "work", "sleep")
            or not isinstance(interaction.get("interact_label", ""), str)
            or type(interaction.get("walkable", False)) is not bool):
        return {"ok": False, "execution_status": "invalid_interaction",
                "error": "Invalid interact_pose, interact_label or walkable"}
    placement = [stamp, iid, name or f"✨ {iid}", gxy, fp, int(rotation), proposal, interaction]
    hasher.update(room_commit.fingerprint(placement).encode())
    # Keep earlier captures addressable when the preview pipeline changes.
    for resource in ("scenes/preview_runner.gd", "scripts/room_voxel_mesh.gd", "shaders/voxel_sunny_bright.gdshader"):
        hasher.update((pdir / resource).read_bytes())
    hasher.update(scene_code.encode("utf-8"))
    if generator:
        hasher.update(json.dumps({k: v for k, v in generator.items() if k != "decision_id"}, sort_keys=True).encode())
    norm_scripts: list[tuple[str, str]] = []
    script_safety_errors: list[str] = []
    for fname, content in sorted((gdscript_files or {}).items()):
        safe_f = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(fname).name)
        if not safe_f.endswith(".gd"):
            safe_f += ".gd"
        ok_safe, safe_err = _check_safe_gdscript(str(content))
        if not ok_safe:
            script_safety_errors.append(f"{safe_f}: {safe_err}")
        norm_scripts.append((safe_f, str(content)))
        hasher.update(safe_f.encode("utf-8"))
        hasher.update(str(content).encode("utf-8"))

    norm_shaders: list[tuple[str, str]] = []
    for fname, content in sorted((shader_files or {}).items()):
        safe_f = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(fname).name)
        if not safe_f.endswith(".gdshader"):
            safe_f += ".gdshader"
        norm_shaders.append((safe_f, str(content)))
        hasher.update(safe_f.encode("utf-8"))
        hasher.update(str(content).encode("utf-8"))

    src_glb: Path | None = None
    if glb_abs_path:
        cand = Path(glb_abs_path)
        if not cand.is_absolute():
            cand = (base / "workspace" / glb_abs_path).resolve()
        if not cand.is_file() or not cand.resolve().is_relative_to(base.resolve()):
            return {"ok": False, "execution_status": "missing_glb_artifact", "error": "Workspace GLB unavailable"}
        src_glb = cand
        glb_bytes = src_glb.read_bytes()
        hasher.update(glb_bytes)

    source_sha256 = hasher.hexdigest()[:16]

    # Write ALL artifacts strictly inside isolated immutable bundle directory
    bundle_rel = f"bundles/{pid}/{source_sha256}"
    bundle_dir = pdir / bundle_rel
    for sub in ("scripts", "shaders", "models", "captures"):
        (bundle_dir / sub).mkdir(parents=True, exist_ok=True)

    manifest_files: dict[str, dict] = {}
    if scene_code.strip():
        sc_path = bundle_dir / "scene_code.py"
        sc_path.write_text(scene_code, encoding="utf-8")
        manifest_files["scene_code.py"] = {"sha256": _file_sha256(sc_path), "bytes": sc_path.stat().st_size}

    saved_scripts: list[str] = []
    for safe_f, content in norm_scripts:
        dst = bundle_dir / "scripts" / safe_f
        dst.write_text(content, encoding="utf-8")
        saved_scripts.append(f"{bundle_rel}/scripts/{safe_f}")
        manifest_files[f"scripts/{safe_f}"] = {"sha256": _file_sha256(dst), "bytes": dst.stat().st_size}

    saved_shaders: list[str] = []
    for safe_f, content in norm_shaders:
        dst = bundle_dir / "shaders" / safe_f
        dst.write_text(content, encoding="utf-8")
        saved_shaders.append(f"{bundle_rel}/shaders/{safe_f}")
        manifest_files[f"shaders/{safe_f}"] = {"sha256": _file_sha256(dst), "bytes": dst.stat().st_size}

    saved_glb_rel = ""
    if src_glb is not None:
        dst_glb = bundle_dir / "models" / "model.glb"
        dst_glb.write_bytes(glb_bytes)
        saved_glb_rel = f"{bundle_rel}/models/model.glb"
        manifest_files["models/model.glb"] = {"sha256": _file_sha256(dst_glb), "bytes": dst_glb.stat().st_size}

    # 1. Voxel scene_code validation (NEVER silently truncate! Explicit failure if > MAX_PREVIEW_VOXELS)
    scene_check: dict = {"skipped": True}
    scene_ok = True
    voxels_for_stage: list = []
    voxels_expected = 0
    truncated_error = ""
    if scene_code.strip():
        try:
            compiled = room_sandbox.compile_scene_code(scene_code)
            voxels_expected = len(compiled)
            if voxels_expected > MAX_PREVIEW_VOXELS:
                scene_ok = False
                truncated_error = f"Preview incomplete: compiled {voxels_expected} voxels exceeds MAX_PREVIEW_VOXELS ({MAX_PREVIEW_VOXELS}); cannot mark verified."
                scene_check = {"ok": False, "truncated": True, "voxels_expected": voxels_expected, "max_preview_voxels": MAX_PREVIEW_VOXELS, "error": truncated_error}
            elif model_only:
                scene_ok = voxels_expected > 0
                voxels_for_stage = compiled
                scene_check = {
                    "ok": scene_ok,
                    "model_only": True,
                    "placement_checked": False,
                    "voxel_count": voxels_expected,
                    "error": "" if scene_ok else "Scene code produced 0 voxels",
                }
            else:
                scene_check = room_sandbox.build_and_install_from_code(
                    item_id=iid,
                    name=name or f"✨ {iid}",
                    grid_xy=gxy,
                    code=scene_code,
                    proposal=proposal,
                    footprint=fp,
                    rotation=int(rotation),
                    preview_only=True,
                    **interaction,
                    data_dir=data_dir,
                    sync_room=False,
                )
                scene_ok = bool(scene_check.get("ok"))
                # Even if room placement collided, still pass full compiled voxels to stage if requested,
                # while keeping scene_ok=False so placement failure cannot masquerade as deployable!
                voxels_for_stage = compiled
        except Exception as exc:
            scene_ok = False
            scene_check = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    if model_only:
        scene_check.update(model_only=True, placement_checked=False)
    if scene_code.strip() and (saved_scripts or saved_shaders) and scene_ok:
        geometry = bundle_dir / "voxels.json"
        atomic_write_json(geometry, {"voxels": voxels_for_stage})
        manifest_files["voxels.json"] = {"sha256": _file_sha256(geometry), "bytes": geometry.stat().st_size}
    if not model_only and not scene_code.strip() and (saved_glb_rel or saved_scripts or saved_shaders):
        rid, layout_path, index = room_sandbox.resolve_room_target(data_dir)
        layout = json.loads(layout_path.read_text())
        blocked = any(t.get("id") == iid and (t.get("locked") or t.get("owner_locked"))
                      for t in layout.get("items", []))
        check = room_sandbox.check_placement_collision(gxy, fp, layout=layout, ignore_id=iid, rotation=int(rotation),
                                                       entrances=room_sandbox.connection_cells(index, rid))
        if blocked or not check.get("ok"):
            scene_ok = False
            scene_check = {"ok": False, "error": "item_locked" if blocked else check.get("error")}

    # 2. Real Godot 4 validation (syntax check + real 3D Metal render stage + multi-angle PNG capture)
    godot_bin = check_dev_toolchains()["tools"]["godot"]["path"]
    godot_checks: list[dict] = []
    godot_ok = True
    capture_rel = f"{bundle_rel}/captures/main.png"
    extra_captures = {v: f"{bundle_rel}/captures/{v}.png" for v in PREVIEW_VIEWS[1:]}
    capture_abs = pdir / capture_rel
    stage_report: dict = {}

    if scene_code.strip() and not voxels_for_stage:
        godot_ok = False
        godot_checks.append({"ok": False, "error": scene_check.get("error") or "Missing voxel geometry"})
    elif script_safety_errors:
        godot_ok = False
        godot_checks.append({"safety_gate": True, "ok": False, "errors": script_safety_errors})
    elif not godot_bin:
        godot_ok = False
        godot_checks.append({"ok": False, "error": "godot binary not found"})
    else:
        g_env = {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin", "HOME": str(base), "LANG": "en_US.UTF-8"}
        for rel_s in saved_scripts:
            r = subprocess.run(
                [godot_bin, "--headless", "--path", str(pdir), "--check-only", "--script", f"res://{rel_s}"],
                env=g_env, capture_output=True, text=True, timeout=25.0,
            )
            comb = (r.stdout + "\n" + r.stderr).strip()
            has_err = (r.returncode != 0) or ("SCRIPT ERROR:" in comb) or ("Parse Error:" in comb) or ("ERROR:" in comb)
            godot_checks.append({"script_check": rel_s, "ok": not has_err, "returncode": r.returncode, "output": mac_workspace._sanitize_text(comb, 800)})
            if has_err:
                godot_ok = False

        job_path = pdir / "preview_job.json"
        report_path = pdir / "preview_report.json"
        if report_path.exists():
            report_path.unlink()
        atomic_write_json(job_path, {
            "preview_id": pid,
            "glb_rel": saved_glb_rel,
            "voxels": voxels_for_stage,
            "voxels_expected": voxels_expected,
            "shader_files": saved_shaders,
            "gdscript_files": saved_scripts if godot_ok else [],
            "capture_rel": capture_rel,
            "extra_captures": extra_captures,
            "footprint": fp, "rotation": int(rotation),
        })
        if godot_ok and not truncated_error:
            r = subprocess.run(
                [godot_bin, "--path", str(pdir), "--position", "-3000,-3000", "--resolution", "384x288"],
                env=g_env, capture_output=True, text=True, timeout=30.0,
            )
            comb = (r.stdout + "\n" + r.stderr).strip()
            if report_path.exists():
                stage_report = json.loads(report_path.read_text(encoding="utf-8"))
            err_markers = ("SHADER ERROR:", "Shader compilation failed", "SCRIPT ERROR:", "Parse Error:", "ERROR:")
            has_console_err = (r.returncode != 0) or any(m in comb for m in err_markers)
            stage_errors = list(stage_report.get("errors", []))
            voxels_match = (voxels_expected == 0) or (
                int(stage_report.get("voxels_rendered", 0)) == voxels_expected and not bool(stage_report.get("truncated", False))
            )
            capture_ok = bool(stage_report.get("capture_ok")) and bool(stage_report.get("capture_non_blank")) and capture_abs.exists()
            stage_ok = (not has_console_err) and (not stage_errors) and voxels_match and capture_ok and ("PREVIEW_STAGE_DONE" in comb)
            godot_checks.append({
                "visual_stage": True,
                "ok": stage_ok,
                "returncode": r.returncode,
                "capture_ok": capture_ok,
                "voxels_expected": voxels_expected,
                "voxels_rendered": int(stage_report.get("voxels_rendered", 0)),
                "truncated": bool(stage_report.get("truncated", False)),
                "stage_errors": stage_errors,
                "output": mac_workspace._sanitize_text(comb, 1200),
            })
            if not stage_ok:
                godot_ok = False
        elif truncated_error:
            godot_ok = False
            godot_checks.append({"visual_stage": True, "ok": False, "truncated": True, "error": truncated_error})

    # Record captured views in immutable manifest
    capture_paths: dict[str, str] = {}
    for vname, vrel in {"main": capture_rel, **extra_captures}.items():
        vp = pdir / vrel
        shot = stage_report.get("captured_views", {}).get(vname) or {}
        if shot.get("ok") and shot.get("non_blank") and vp.is_file():
            capture_paths[vname] = str(vp)
            manifest_files[f"captures/{vname}.png"] = {"sha256": _file_sha256(vp), "bytes": vp.stat().st_size}

    verified = bool(scene_ok and godot_ok and "main" in capture_paths
                    and (model_only or room_commit.binding(data_dir) == stamp))
    manifest = {
        "preview_id": pid,
        "item_id": iid,
        "source_sha256": source_sha256,
        "verified_preview": verified,
        "bundle_rel": bundle_rel,
        "files": manifest_files,
        "placement_sha256": room_commit.fingerprint(placement),
        "created_at": _now_iso(),
    }
    atomic_write_json(bundle_dir / "manifest.json", manifest)

    # Compare with previous capture of the same preview_id if any
    reg_path = pdir / "preview_registry.json"
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    prev_same = [x for x in reg.get("previews", []) if x.get("preview_id") == pid and x.get("source_sha256") != source_sha256]
    prev_capture = str((prev_same[-1] if prev_same else {}).get("capture_path", ""))
    capture_changed = bool(prev_capture and "main" in capture_paths and Path(prev_capture).exists() and (Path(prev_capture).read_bytes() != capture_abs.read_bytes()))

    # Ignore filenames, comments in voxel code and the framing of the camera.
    model_parts = {
        "voxels": sorted(json.dumps(v, sort_keys=True) for v in voxels_for_stage),
        "glb": manifest_files.get("models/model.glb", {}).get("sha256", ""),
        "shaders": sorted(content for _, content in norm_shaders),
        "behaviors": sorted(content for _, content in norm_scripts),
    }
    model_digest = hashlib.sha256(json.dumps(model_parts, sort_keys=True).encode()).hexdigest()
    record = {
        "model_sha256": model_digest if any(model_parts.values()) else "",
        "view_hashes": {view: _file_sha256(Path(path)) for view, path in capture_paths.items()},
        "capture_sha256": _file_sha256(capture_abs) if "main" in capture_paths else "",
        "preview_id": pid,
        "item_id": iid,
        "name": name or f"✨ {iid}",
        "grid": gxy,
        "footprint": fp,
        "rotation": int(rotation),
        "proposal": proposal,
        "bundle_rel": bundle_rel,
        "scene_code": scene_code,
        "glb_rel": saved_glb_rel,
        "gdscript_files": saved_scripts,
        "shader_files": saved_shaders,
        "source_sha256": source_sha256,
        "verified_preview": verified,
        "capture_path": capture_paths.get("main", ""),
        "capture_paths": capture_paths,
        "previous_capture_path": prev_capture,
        "previous_source_sha256": prev_same[-1].get("source_sha256", "") if prev_same else "",
        "generator": generator or {},
        "room_binding": stamp,
        "interaction": interaction,
        "capture_changed_from_previous": capture_changed,
        "model_metrics": (scene_check.get("model_metrics") or room_sandbox.model_metrics(voxels_for_stage, fp)),
        "stage_report": stage_report,
        "scene_check": scene_check,
        "godot_checks": godot_checks,
        "updated_at": _now_iso(),
    }
    # Preserve older verified versions keyed by (preview_id, source_sha256)!
    others = [
        x for x in reg.get("previews", [])
        if not (x.get("preview_id") == pid and x.get("source_sha256") == source_sha256)
    ]
    others.append(record)
    for old in others[:-60]:
        pid_old, sha_old = old.get("preview_id", ""), old.get("source_sha256", "")
        if re.fullmatch("[a-z0-9_]+", pid_old) and re.fullmatch("[a-f0-9]{16}", sha_old):
            atomic_write_json(pdir / "archive" / pid_old / (sha_old + ".json"), old)
    reg["previews"] = others[-60:]
    atomic_write_json(reg_path, reg)

    mac_workspace.update_computer_live(
        mode="tool",
        title=f"可视化预览 · {pid}",
        lines=[
            f"版本哈希: {source_sha256} · 多视角截图: {len(capture_paths)} 张",
            f"Godot 渲染/编译: {'通过' if godot_ok else '失败'} · 体素: {'通过' if scene_ok else '失败'}",
            f"GLB: {'有' if saved_glb_rel else '无'} · 脚本: {len(saved_scripts)} · Shader: {len(saved_shaders)}",
        ],
        status="可视化预览通过（可看图审视或决定发布）" if verified else "预览未通过（含编译或渲染错误）",
        source=bundle_rel,
        root=base,
    )
    return {
        "ok": verified,
        "execution_status": "preview_verified" if verified else "preview_failed",
        "preview": record,
    }


def _deploy_world_module(
    rec: dict,
    pdir: Path,
    expected_version: int | None,
    data_dir: Path | None,
    sync_room: bool,
    verified_files: dict,
) -> dict:
    """Publish room-specific immutable files by switching one layout reference."""
    base = Path(data_dir) if data_dir is not None else room_sandbox.DATA_DIR
    rid, layout_path, _ = room_sandbox.resolve_room_target(base)
    layout = json.loads(layout_path.read_text(encoding="utf-8")) if layout_path.exists() else {"grid_size": [10, 10], "layout_version": 1, "items": []}
    cur_ver = int(layout.get("layout_version", 1))
    if expected_version is not None and int(expected_version) != cur_ver:
        return {
            "ok": False,
            "conflict": "layout_version_conflict",
            "expected_version": int(expected_version),
            "current_version": cur_ver,
            "error": f"Layout version mismatch: expected {expected_version}, current {cur_ver}",
        }

    iid = str(rec["item_id"])
    if any(it.get("id") == iid and it.get("locked") for it in layout.get("items", [])):
        return {"ok": False, "conflict": "item_locked", "id": iid}
    sha = str(rec["source_sha256"])
    gxy = list(rec.get("grid", [5, 5]))
    fp = list(rec.get("footprint", [1, 1]))
    rot = int(rec.get("rotation", 0))

    existing = next((it for it in layout.get("items", []) if it.get("id") == iid), None)
    if existing and (existing.get("locked") or existing.get("owner_locked")):
        return {"ok": False, "conflict": "item_locked", "id": iid, "error": f"Item {iid} is locked"}

    voxels = []
    if "voxels.json" in verified_files:
        geometry = pdir / rec["bundle_rel"] / "voxels.json"
        raw = geometry.read_bytes()
        if hashlib.sha256(raw).hexdigest()[:16] != verified_files["voxels.json"]["sha256"]:
            return {"ok": False, "conflict": "module_geometry_changed"}
        voxels = json.loads(raw)["voxels"]
        if not voxels:
            return {"ok": False, "conflict": "missing_voxel_geometry"}
    col = room_sandbox.check_placement_collision(gxy, fp, layout=layout, ignore_id=iid, rotation=rot, voxels=voxels,
        entrances=room_sandbox.connection_cells(room_sandbox.resolve_room_target(base, rid)[2], rid))
    if not col.get("ok"):
        return {"ok": False, "conflict": "placement_blocked", "collision": col, "error": col.get("error") or col.get("reason", "Placement blocked")}

    # Never modify artifacts referenced by a visible layout. Only the layout selects a version.
    if not all(re.fullmatch(r"[a-z0-9_]+", part) for part in (rid, iid)):
        return {"ok": False, "conflict": "invalid_module_scope"}
    folder = base / "works" / "room_modules" / rid / iid
    folder.resolve().relative_to(base.resolve())
    folder.mkdir(parents=True, exist_ok=True)
    ver_dir = folder / sha
    mod_meta = {"module_id": iid, "room_id": rid, "storage": "room_version",
                "preview_id": rec["preview_id"], "source_sha256": sha,
                "version_dir": str(ver_dir), "file_hashes": {}, "deployed_at": _now_iso()}
    assets = (("model.glb", "glb_path", rec.get("glb_rel")),
              ("surface.gdshader", "shader_path", next(iter(rec.get("shader_files") or []), "")),
              ("behavior.gd", "script_path", next(iter(rec.get("gdscript_files") or []), "")))
    bundle = pdir / rec["bundle_rel"]
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp) / "version"
        stage.mkdir()
        for fname, key, rel in assets:
            if not rel:
                continue
            src = pdir / rel
            part = str(src.resolve().relative_to(bundle.resolve()))
            if key == "script_path":
                safe, reason = _check_safe_gdscript(src.read_text())
                if not safe:
                    return {"ok": False, "conflict": "unsafe_gdscript_module", "error": reason}
            room_sandbox._atomic_copy_file(src, stage / fname)
            digest = _file_sha256(stage / fname)
            if digest != verified_files.get(part, {}).get("sha256"):
                return {"ok": False, "conflict": "module_source_changed"}
            mod_meta["file_hashes"][fname] = digest
            mod_meta[key] = str(ver_dir / fname)
        atomic_write_json(stage / "manifest.json", mod_meta)
        if not ver_dir.exists():
            stage.rename(ver_dir)
        if (ver_dir.is_symlink() or any(not (ver_dir / n).is_file() or (ver_dir / n).is_symlink()
                or _file_sha256(ver_dir / n) != h for n, h in mod_meta["file_hashes"].items())):
            return {"ok": False, "conflict": "module_snapshot_mismatch"}

    if not room_commit.unchanged(base, rec["room_binding"], sync_room):
        return {"ok": False, "conflict": "stale_preview"}
    conflict = room_sandbox.edit_conflict(base, rid, layout, sync_room, occupied=col["occupied_cells"], item_id=iid)
    if conflict:
        return {"ok": False, "conflict": conflict, "error": conflict}
    ckpt = room_sandbox.push_undo_checkpoint(f"deploy_module_{iid}", data_dir=base, room_id=rid)
    interact_cell = list(col.get("interact_cell") or [gxy[0], min(int(layout.get("grid_size", [10, 10])[1]) - 1, gxy[1] + fp[1])])
    item_entry = {
        "id": iid,
        "name": str(rec.get("name") or f"✨ {iid}"),
        "type": "world_module",
        **({"voxels": voxels} if voxels else {}),
        **rec.get("interaction", {}),
        "grid": gxy,
        "footprint": fp,
        "interact_cell": interact_cell,
        "rotation": rot,
        "module": mod_meta,
        "source_sha256": sha,
        "proposal": str(rec.get("proposal", "")),
        "created_by": "kuangquanshui_autonomous",
    }
    items = [it for it in layout.get("items", []) if it.get("id") != iid]
    items.append(item_entry)
    layout["items"] = items
    layout["layout_version"] = cur_ver + 1
    room_commit.seal(ckpt, layout)
    atomic_write_json(layout_path, layout)

    room_sandbox._sync_world_index_layout_version(base, rid, layout["layout_version"])
    confirm = room_sandbox._confirm_layout(base, layout, sync_room, room_id=rid, layout_path=layout_path)
    return {
        "ok": bool(confirm.get("ok")),
        "id": iid,
        "type": "world_module",
        "layout_version": layout["layout_version"],
        "undo_checkpoint": ckpt,
        "module": mod_meta,
        "confirm": confirm,
        "live_readback": confirm,
        "room_id": rid,
        "source_sha256": sha,
    }


def _archived_preview(pdir, pid, sha):
    if not re.fullmatch("[a-z0-9_]+", pid) or not re.fullmatch("[a-f0-9]{16}", sha):
        return None
    path = pdir / "archive" / pid / (sha + ".json")
    try:
        data = json.loads(path.read_text())
    except (ValueError, OSError):
        return None
    if isinstance(data, dict) and data.get("preview_id") == pid and data.get("source_sha256") == sha:
        return data
    return None


@room_commit.serialized
def deploy_preview_to_world(
    preview_id: str,
    expected_sha256: str = "",
    expected_version: int | None = None,
    data_dir: Path | None = None,
    root: Path | None = None,
    sync_room: bool = True,
) -> dict:
    """
    Controlled deployment from verified Immutable Preview Bundle → Formal World:
      - Resolves exact `(preview_id, expected_sha256)` bundle (never confused by newer/parallel previews!)
      - Recomputes SHA-256 of EVERY file in the bundle against `manifest.json` right before deploy
      - Deploys into immutable `versions/<sha>/` + atomic active sync with snapshot & live readback
      - Automatically rolls back BOTH layout and module files via `undo_last_change` if readback fails!
    """
    base = mac_workspace.ensure_workspace(root)
    pdir = base / "preview_world"
    reg_path = pdir / "preview_registry.json"
    if not reg_path.exists():
        return {"ok": False, "execution_status": "preview_not_found", "error": f"Preview not found: {preview_id}"}
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    matches = [x for x in reg.get("previews", []) if x.get("preview_id") == preview_id]
    if expected_sha256 and not any(x.get("source_sha256") == expected_sha256 for x in matches):
        archived = _archived_preview(pdir, preview_id, expected_sha256)
        if archived:
            matches.append(archived)
    if not matches:
        return {"ok": False, "execution_status": "preview_not_found", "error": f"Preview not found: {preview_id}"}

    if not expected_sha256:
        return {"ok": False, "execution_status": "explicit_preview_version_required"}
    rec = next((x for x in reversed(matches) if str(x.get("source_sha256", "")) == expected_sha256), None)
    if rec is None:
        return {
            "ok": False,
            "execution_status": "preview_sha_mismatch",
            "expected_sha256": expected_sha256,
            "actual_sha256": matches[-1].get("source_sha256", ""),
            "error": "Requested preview source_sha256 not found in immutable preview registry.",
        }
    if not rec.get("verified_preview"):
        return {"ok": False, "execution_status": "preview_not_verified", "error": "Cannot deploy an unverified preview"}
    if isinstance(rec.get("scene_check"), dict) and rec["scene_check"].get("model_only") and not rec["scene_check"].get("placement_checked", True):
        return {
            "ok": False,
            "execution_status": "placement_not_verified",
            "error": "Preview was rendered in model_only mode without room placement check; run placement check or re-preview with a valid grid before deploying.",
        }

    stamp = rec.get("room_binding")
    if not room_commit.unchanged(data_dir or room_sandbox.DATA_DIR, stamp, sync_room):
        return {"ok": False, "execution_status": "stale_preview", "error": "Re-preview in current room"}
    # Strict pre-deploy integrity re-hash check against immutable bundle manifest.json!
    bundle_rel = str(rec.get("bundle_rel", ""))
    if (not re.fullmatch(r"[a-z0-9_]+", preview_id) or not re.fullmatch(r"[0-9a-f]{16}", expected_sha256)
            or bundle_rel != f"bundles/{preview_id}/{expected_sha256}"):
        return {"ok": False, "execution_status": "invalid_preview_location"}
    if bundle_rel:
        ok_int, int_err, manifest = _verify_bundle_manifest(pdir / bundle_rel, expected_sha256=str(rec.get("source_sha256", "")))
        if not ok_int:
            return {
                "ok": False,
                "execution_status": "artifact_integrity_mismatch",
                "preview_id": preview_id,
                "source_sha256": rec.get("source_sha256", ""),
                "error": int_err,
            }

    placement = [stamp, rec["item_id"], rec["name"], rec["grid"], rec["footprint"],
                 rec["rotation"], rec["proposal"], rec.get("interaction", {})]
    files = manifest.get("files", {})
    artifacts = set(rec.get("gdscript_files", []) + rec.get("shader_files", []))
    if rec.get("glb_rel"):
        artifacts.add(rec["glb_rel"])
    expected = {f"{bundle_rel}/{k}" for k in files if k.startswith(("scripts/", "models/", "shaders/"))}
    if (not manifest.get("verified_preview") or manifest.get("preview_id") != preview_id
            or manifest.get("placement_sha256") != room_commit.fingerprint(placement) or artifacts != expected):
        return {"ok": False, "execution_status": "preview_metadata_changed"}
    scene_code = (pdir / bundle_rel / "scene_code.py").read_text() if "scene_code.py" in files else ""
    has_module_assets = bool(rec.get("glb_rel") or rec.get("shader_files") or rec.get("gdscript_files"))

    if (len(rec.get("shader_files") or []) > 1 or len(rec.get("gdscript_files") or []) > 1
            or (scene_code and rec.get("glb_rel"))
            or bool(scene_code and has_module_assets) != ("voxels.json" in files)):
        return {"ok": False, "execution_status": "preview_requires_rebuild",
                "error": "Re-preview the complete model before deployment"}
    if scene_code and not has_module_assets:
        inst = room_sandbox.build_and_install_from_code(
            item_id=str(rec["item_id"]),
            name=str(rec["name"]),
            grid_xy=list(rec["grid"]),
            code=scene_code,
            proposal=str(rec.get("proposal", "")),
            footprint=list(rec.get("footprint", [1, 1])),
            rotation=int(rec.get("rotation", 0)),
            expected_version=expected_version,
            preview_binding=rec["scene_check"].get("preview_binding") or {},
            **rec.get("interaction", {}),
            preview_only=False,
            data_dir=data_dir,
            sync_room=sync_room,
        )
    elif has_module_assets:
        inst = _deploy_world_module(
            rec=rec,
            pdir=pdir,
            verified_files=files,
            expected_version=expected_version,
            data_dir=data_dir,
            sync_room=sync_room,
        )
    else:
        return {
            "ok": False,
            "execution_status": "empty_preview_artifact",
            "error": "Preview has no scene_code, GLB, Shader, or GDScript artifact to deploy.",
        }

    if inst.get("ok"):
        return {
            "ok": True,
            "execution_status": "deployed_verified" if (inst.get("live_readback") or {}).get("verified") else "deployed_disk_only",
            "preview_id": preview_id,
            "source_sha256": rec["source_sha256"],
            "install": inst,
        }

    rollback = {"skipped": True}
    if inst.get("undo_checkpoint"):
        rollback = room_sandbox.undo_last_change(data_dir=data_dir, sync_room=sync_room,
                                                  expected_checkpoint=inst["undo_checkpoint"])
    return {
        "ok": False,
        "execution_status": "deploy_failed_rolled_back" if rollback.get("ok") else str(inst.get("conflict", "deploy_failed")),
        "preview_id": preview_id,
        "source_sha256": rec["source_sha256"],
        "install": inst,
        "rollback": rollback,
    }


def list_available_previews(root: Path | None = None, limit: int = 8) -> list[dict]:
    """Return existing registered previews verified against actual PNG files on disk."""
    base = mac_workspace.ensure_workspace(root)
    reg_path = base / "preview_world" / "preview_registry.json"
    if not reg_path.exists():
        return []
    try:
        items = json.loads(reg_path.read_text(encoding="utf-8")).get("previews", [])
    except (ValueError, OSError):
        return []
    out: list[dict] = []
    for x in items[-limit:]:
        if not isinstance(x, dict):
            continue
        cap_map = x.get("capture_paths") if isinstance(x.get("capture_paths"), dict) else {}
        if not cap_map and x.get("capture_path"):
            cap_map = {"main": x.get("capture_path")}
        views = [
            str(v)
            for v in PREVIEW_VIEWS
            if cap_map.get(v) and Path(str(cap_map.get(v))).exists()
        ]
        out.append({
            "preview_id": str(x.get("preview_id", "")),
            "item_id": str(x.get("item_id", "")),
            "source_sha256": str(x.get("source_sha256", "")),
            "verified_preview": bool(x.get("verified_preview", False)),
            "has_capture": bool(views),
            "room_bound": bool(x.get("room_binding")),
            "model_only": bool((x.get("scene_check") or {}).get("model_only")),
            "available_views": views,
            "updated_at": str(x.get("updated_at", "")),
        })
    return out


def inspect_preview_visual(
    preview_id: str,
    source_sha256: str = "",
    views: list[str] | None = None,
    compare_preview_id: str = "",
    compare_sha256: str = "",
    design_intent: str = "",
    question: str = "",
    root: Path | None = None,
    llm_bridge_path: Path | None = None,
) -> dict:
    """
    Real Multimodal Vision Inspection of preview capture PNG(s) via `brain/llm_call.mjs`.
    - Sends ONLY verified preview PNG(s) + neutral design intent/question (NEVER leaks filenames, RGB stats, or preset answers).
    - Returns verifiable `images_sent` SHA-256 hashes, `vision_used`, observation, issues, and verdict.
    - Explicitly returns `vision_unavailable` if vision model fails (never fakes screenshot existence as visual understanding).
    """
    base = mac_workspace.ensure_workspace(root)
    pdir = base / "preview_world"
    reg_path = pdir / "preview_registry.json"
    available = list_available_previews(base, limit=8)
    inspectable = [p for p in available if p.get("has_capture")]
    empty_hint = (
        "当前工作区尚无已渲染的 3D/体素预览图；可先使用 preview_world、blender_model 或 "
        "scene_draft_tool(op='preview_model') 生成预览图后再调用 inspect_visual。"
    )
    if not reg_path.exists():
        return {
            "ok": False,
            "vision_used": False,
            "execution_status": "preview_not_found",
            "error": "preview_registry.json missing (no 3D/voxel preview rendered yet)",
            "available_previews": [],
            "hint": empty_hint,
        }
    reg = json.loads(reg_path.read_text(encoding="utf-8"))

    def _find_rec(pid: str, sha: str) -> dict | None:
        ms = [x for x in reg.get("previews", []) if x.get("preview_id") == pid]
        if sha:
            return (next((x for x in reversed(ms) if str(x.get("source_sha256", "")) == sha), None)
                    or _archived_preview(pdir, pid, sha))
        return ms[-1] if ms else None

    rec = _find_rec(preview_id, source_sha256)
    if rec is None:
        avail_ids = [p["preview_id"] for p in inspectable if p.get("preview_id")]
        hint = (
            f"当前可查看的 preview_id 有：{', '.join(avail_ids)}"
            if avail_ids
            else empty_hint
        )
        return {
            "ok": False,
            "vision_used": False,
            "execution_status": "preview_not_found",
            "error": f"Preview not found: {preview_id}",
            "available_previews": inspectable,
            "hint": hint,
        }

    want_views = list(dict.fromkeys(str(v) for v in (views or ["main"]) if str(v) in PREVIEW_VIEWS))
    comparing = bool(compare_preview_id or compare_sha256)
    prior = _find_rec(compare_preview_id or preview_id, compare_sha256) if comparing else None
    if comparing and (not prior or prior.get("source_sha256") == rec.get("source_sha256")):
        return {"ok": False, "vision_used": False, "execution_status": "comparison_unavailable",
                "error": "Choose a different saved preview version", "available_previews": inspectable}

    def capture(version, view):
        # Always check the exact file against its immutable bundle before sending it.
        pid, sha = version.get("preview_id", ""), version.get("source_sha256", "")
        if not re.fullmatch("[a-z0-9_]+", pid) or not re.fullmatch("[0-9a-f]{16}", sha):
            return None
        bundle = pdir / "bundles" / pid / sha
        rel = f"captures/{view}.png"
        path = bundle / rel
        try:
            if path.resolve() != pdir.resolve() / "bundles" / pid / sha / rel:
                return None
            manifest = json.loads((bundle / "manifest.json").read_text())
            digest = manifest["files"][rel]["sha256"]
            if (manifest["preview_id"] == pid and manifest["source_sha256"] == sha
                    and digest == (version.get("view_hashes") or {}).get(view, digest)
                    and _file_sha256(path) == digest):
                return str(path), digest
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    # The vision bridge accepts four images. Pair only corresponding angles.
    images_payload: list[dict] = []
    expected_images = {}
    for view in want_views:
        current = capture(rec, view)
        other = capture(prior, view) if comparing else None
        if not current or (comparing and not other):
            continue
        for prefix, shot in (("current_", current), ("comparison_", other)):
            if shot:
                images_payload.append({"path": shot[0], "label": prefix + view})
                expected_images[prefix + view] = shot[1]
        if len(images_payload) == 4:
            break

    if not images_payload:
        return {
            "ok": False,
            "vision_used": False,
            "execution_status": "no_preview_capture",
            "error": "No matching intact PNG for the requested view(s) and version(s)",
            "available_previews": inspectable,
            "hint": empty_hint if not inspectable else f"请从有渲染图的预览中选择：{', '.join(p['preview_id'] for p in inspectable)}",
        }

    node_bin = check_dev_toolchains()["tools"]["node"]["path"]
    bridge = llm_bridge_path or (Path(__file__).resolve().parent / "llm_call.mjs")
    if not node_bin or not bridge.exists():
        return {"ok": False, "vision_used": False, "execution_status": "vision_unavailable", "error": "Node or llm_call.mjs unavailable"}

    sys_prompt = (
        "你是矿泉水的视觉观察模块。请只根据实际看到的图像回答，不要猜测未看到的细节。"
        "只输出一个合法 JSON 对象："
        '{"can_see_image":true,"observation":"客观描述你看到的形状、比例、材质、颜色、遮挡或构图变化",'
        '"issues_found":["具体问题列表，若无则空数组"],'
        '"differences_from_comparison":"若提供了对比图，客观指出两图具体差异，否则空字符串",'
        '"verdict":"keep|iterate|undo","suggested_adjustment":"若需改进，给出具体方向"}'
    )
    user_text = (
        f"请观察这 {len(images_payload)} 张作品渲染图（按顺序为: {', '.join(x['label'] for x in images_payload)}）。\n"
        + (f"设计意图：{design_intent}\n" if design_intent else "")
        + (f"重点观察问题：{question}\n" if question else "请评估比例、材质、光影、遮挡和整体美感。")
    )
    req_body = json.dumps({"system": sys_prompt, "user": user_text, "images": images_payload}, ensure_ascii=False)
    import visitor_agency
    try:
        proc = subprocess.run(
            [node_bin, str(bridge)],
            input=req_body,
            capture_output=True,
            text=True,
            timeout=35.0,
        )
        if proc.returncode != 0:
            err_info = visitor_agency.parse_llm_bridge_error(proc.stderr or proc.stdout, proc.returncode)
            return {
                "ok": False,
                "vision_used": False,
                "execution_status": "vision_unavailable",
                "error_category": err_info.get("error_category", "unknown_error"),
                "http_status": err_info.get("http_status"),
                "retryable": bool(err_info.get("retryable", False)),
                "error": err_info.get("summary", "vision_bridge_failed"),
            }
        resp = json.loads(proc.stdout)
        data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
        sent = {image.get("label"): image.get("sha256") for image in resp.get("images_sent") or []
                if isinstance(image, dict) and isinstance(image.get("label"), str)}
        confirmed = {key for key, digest in expected_images.items() if sent.get(key) == digest}
        seen_views = {v: sent["current_" + v] for v in want_views if "current_" + v in confirmed
                      and (not comparing or "comparison_" + v in confirmed)}
        seen = (bool(resp.get("vision_used")) and data.get("can_see_image") is True
                and bool(seen_views) and len(confirmed) == len(expected_images))
        return {
            "ok": seen,
            "vision_used": seen,
            "seen_views": seen_views if seen else {},
            "compared_views": {v: sent["comparison_" + v] for v in seen_views} if seen and comparing else {},
            "comparison_sha256": prior["source_sha256"] if seen and comparing else "",
            "omitted_views": [v for v in want_views if v not in seen_views],
            "error": "" if seen else "current_image_unconfirmed",
            "execution_status": "visual_inspected" if seen else "vision_unavailable",
            "preview_id": preview_id,
            "source_sha256": rec.get("source_sha256", ""),
            "images_sent": resp.get("images_sent", []),
            "observation": data.get("observation", "") if seen else "",
            "issues_found": data.get("issues_found", []) if seen else [],
            "differences_from_comparison": data.get("differences_from_comparison", "") if seen and comparing else "",
            "verdict": data.get("verdict", "") if seen else "",
            "suggested_adjustment": data.get("suggested_adjustment", "") if seen else "",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "vision_used": False,
            "execution_status": "vision_unavailable",
            "error_category": "timeout",
            "http_status": None,
            "retryable": True,
            "error": "vision_bridge_timeout(35s)",
        }
    except Exception as exc:
        return {
            "ok": False,
            "vision_used": False,
            "execution_status": "vision_unavailable",
            "error_category": "format_error" if isinstance(exc, ValueError) else "unknown_error",
            "error": visitor_agency.sanitize_llm_error_text(f"{type(exc).__name__}: {exc}"),
        }
