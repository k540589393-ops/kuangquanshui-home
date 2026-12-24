"""Exercise bubble navigation and privacy on a disconnected, synthetic nine-room home."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
import home_rooms


PROBE = r'''
extends SceneTree
const Content := preload("res://scripts/ui/bubble_content.gd")
var m
var c
var a
var b
var k
var p

func _initialize():
	call_deferred("run")

func check():
	b._process(0.05)
	assert(b.visible,str(c._current_pose, " ",b._title," ",root.size))
	assert(root.get_visible_rect().encloses(b.get_global_rect()),str(b.get_global_rect()))
	assert(not b._title.contains("SECRET") and not str(b._notes).contains("SECRET"))

func click():
	var point = b.get_global_rect().get_center()
	var down := InputEventMouseButton.new()
	down.button_index = MOUSE_BUTTON_LEFT
	down.pressed = true
	down.position = point
	root.push_input(down)
	down.pressed = false
	root.push_input(down)

func ask(kind: String, extra := {}):
	var order := {"action":"ask","kind":kind,"op":"prep","rev":k.snapshot().collab.rev,"note":"SECRET"}
	order.merge(extra)
	assert(k.prep_action("resident",order).ok)
	m._refresh_kitchen()
	check()

func dining(action: String, extra := {}):
	var order := {"action":action,"op":"dining","rev":k.snapshot().dining.rev}
	order.merge(extra)
	assert(k.dining_action("resident",order).ok)
	m._refresh_kitchen()

func run():
	root.size=Vector2i(1280,800)
	m=load("res://scenes/Main.tscn").instantiate()
	root.add_child(m)
	current_scene=m
	a=m.autonomy
	c=m.character
	b=m.life_bubble
	k=a.kitchen.ledger
	p=m.kitchen_panel
	assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
	a.set_process(false)
	c.set_process(false)
	m.showcase.set_process(false)
	a.is_paused=false
	m._focus_zone(1)
	m._camera_pivot.position=m._follow_target()
	m._update_camera_transform()
	await process_frame
	assert(c._thought_label.layers==0)
	c.set_activity_pose("watch_cat","SECRET")
	check()
	assert(b._icon=="cat" and not b.capture_blocked)
	b._age=10
	b._process(0.02)
	assert(b.visible and not b._full)
	click()
	check()
	assert(b._full and a._pending_owner_event.is_empty() and not p.visible)
	c.set_activity_pose("eat","SECRET")
	b._process(0.02)
	assert(not b.visible)
	c.set_interaction_context(m.room_builder,"stove","cook",{"cooking":{"op":"cook","method":"炒"}})
	c.set_activity_pose("cook","SECRET")
	b._process(0.02)
	assert(not b.visible)
	a._active_event_id="synthetic"
	a._kitchen_decision="synthetic"
	a._active_reached_target=true
	check()
	assert(b._title=="翻炒中")
	c.set_interaction_context(m.room_builder,"lounge_sofa","water_sip")
	c.set_activity_pose("water_sip","SECRET")
	for moment in [[.5,"双手捧杯"],[3.5,"捧杯喝水"],[6.1,"放下杯子"]]:
		c._counter_started=c._anim_time-moment[0]
		assert(Content.activity(c,a,"lounge_sofa")==["tea",moment[1]])
		c._update_face_expression()
		if moment[0]==3.5:
			assert(c._face_mat.get_shader_parameter("blink_amount")>.8)
	a._active_event_id=""
	assert(Content.activity(c,a,"lounge_sofa").is_empty())
	a._active_event_id="synthetic"
	c.set_interaction_context(m.room_builder,"photo_wall","paint_inspect",{"facility":{"op":"hang_art"}})
	c.set_activity_pose("paint_inspect","SECRET")
	assert(Content.activity(c,a,"photo_wall")==["paint","挂上画框"])
	c.set_interaction_context(m.room_builder,"fridge","read",{"facility":{"op":"list_missing"}})
	c.set_activity_pose("read","SECRET")
	assert(Content.activity(c,a,"fridge")==["book","在冰箱留缺料单"])
	c.set_interaction_context(m.room_builder,"storage_box","paint_inspect",{"facility":{"op":"print_piece"}})
	c.set_activity_pose("paint_inspect","SECRET")
	assert(Content.activity(c,a,"storage_box")==["paint","印上家具图案"])
	assert(not c._brush_prop.visible)
	c.clear_facility()
	c.set_activity_pose("eat","")
	a._active_event_id=""
	a._kitchen_decision=""
	b._process(0.02)
	assert(not b.visible)
	c.set_interaction_context(null,"")
	c.set_activity_pose("idle","SECRET")
	assert(c.express_to_observer("wave","你好呀"))
	check()
	assert(b._title=="你好呀" and b.capture_blocked)
	c.finish_greeting()
	b._process(0.02)
	assert(not b.visible and b._title=="" and b.capture_blocked)
	assert(c.express_to_observer("nod",""))
	b._process(0.02)
	assert(not b.visible)
	c.finish_greeting()
	var start = k.snapshot()
	ask("deliver",{"ingredients":["米饭","草莓"],"servings":1})
	assert(b._target.route=="prep" and b._icon=="fridge" and b.capture_blocked)
	assert(m.http_bridge._handle_capture_preview({}).error=="private_overlay")
	assert(not b.activate(Vector2(-100,-100)))
	var before = k.snapshot()
	click()
	assert(p.visible and p._tab==4 and p._prep._tab==0)
	assert(k.snapshot()==before and a._pending_owner_event.is_empty())
	var rev = before.collab.rev
	var req = before.collab.request
	m._on_kitchen_order({"op":"prep","action":"help","id":req.id,"rev":rev-1})
	assert(b._left==0 and k.snapshot()==before)
	m._on_kitchen_order({"op":"prep","action":"help","id":req.id,"rev":rev})
	assert(b._left>0 and b._receipt.contains("你"))
	assert(k.snapshot().stock["米饭"]==start.stock["米饭"]-1)
	m._on_kitchen_order({"op":"prep","action":"help","id":req.id,"rev":rev})
	assert(b._left==0 and not b.visible and b._receipt.is_empty())
	assert(k.snapshot().stock["米饭"]==start.stock["米饭"]-1)
	p.dismiss()
	assert(not b.visible and b._left==0)
	ask("wash")
	var shown = b.get_global_rect().get_center()
	req=k.snapshot().collab.request
	assert(k.prep_action("resident",{"op":"prep","action":"cancel","id":req.id,"rev":k.snapshot().collab.rev}).ok)
	assert(b.activate(shown) and not p.visible and not b.visible)
	var expire = int(Time.get_unix_time_from_system())
	var fake := [{"route":"prep","id":"expired","until":expire},{"route":"offer","id":"ok"}]
	assert(Content.current(fake,expire).id=="ok")
	assert(Content.current(fake.slice(0,1),expire).is_empty())
	assert(Content.notices({"available":true,"dining":{"invite":{"author":"guest","status":"pending"}}}).is_empty())
	dining("invite",{"text":"SECRET","minutes":1})
	check()
	assert(b._target.route=="invite")
	before=k.snapshot()
	m._wallpaper_active=true
	m.hud.toggle_hud_visibility(true)
	check()
	assert(b.activate(b.get_global_rect().get_center(),true))
	assert(not p.visible and k.snapshot()==before and a._pending_owner_event.is_empty())
	m._wallpaper_active=false
	m.hud.toggle_hud_visibility()
	check()
	m.showcase.position=b.position-Vector2(20,10)
	m.showcase.visible=true
	m.showcase._show_card({"status":"empty"},true)
	b._process(0.02)
	assert(not b.visible or not b.get_global_rect().intersects(m.showcase.get_global_rect()))
	m.showcase._hide_card()
	m.showcase.visible=false
	check()
	click()
	assert(p.visible and p._tab==3 and p._dining._tab==1)
	assert(k.snapshot()==before and not k.snapshot().dining.guest_seated)
	p.dismiss()
	check()
	m._set_public_view(true)
	assert(not b.visible and b._title.is_empty())
	m._set_public_view(false)
	check()
	m.privacy_veil.set_active(true,false)
	assert(not b.visible)
	m.privacy_veil.set_active(false,false)
	check()
	c.set_private_use(true)
	assert(not b.visible)
	c.set_private_use(false)
	check()
	a.silent_until=Time.get_unix_time_from_system()+200
	b._process(0.02)
	assert(not b.visible)
	a.silent_until=0
	c.set_silent_display(true)
	b._process(0.02)
	assert(not b.visible)
	c.set_silent_display(false)
	assert(c._thought_label.layers==0)
	check()
	a.is_paused=true
	b._process(0.02)
	assert(not b.visible)
	a.is_paused=false
	m._is_live_mode=false
	b._process(0.02)
	assert(not b.visible)
	m._is_live_mode=true
	m.hud.toggle_hud_visibility()
	b._process(0.02)
	assert(not b.visible)
	m.hud.toggle_hud_visibility()
	check()
	b.enabled=false
	b._process(0.02)
	assert(not b.visible and b._title=="")
	b.enabled=true
	check()
	var pos=c.global_position
	c.global_position=m._camera.global_position+m._camera.global_basis.z*2
	b._process(0.02)
	assert(not b.visible)
	c.global_position=pos
	for dims in [Vector2i(390,720),Vector2i(820,590),Vector2i(1440,960),Vector2i(2940,1912)]:
		root.size=dims
		m._wallpaper_active=true
		if not m.hud.is_hud_hidden():
			m.hud.toggle_hud_visibility(true)
		await process_frame
		m._camera_pivot.position=m._follow_target()
		m._update_camera_transform()
		check()
	m._wallpaper_active=false
	m.hud.toggle_hud_visibility()
	dining("cancel",{"id":before.dining.invite.id})
	assert(k.supply({"op":"meal"}).ok)
	dining("offer",{"id":k.snapshot().stored[0].id,"text":"SECRET"})
	check()
	assert(b._target.route=="offer")
	before=k.snapshot()
	click()
	assert(p.visible and p._tab==3 and p._dining._tab==0 and k.snapshot()==before)
	assert(not a._pending_owner_event and not a._active_event_id and c.global_position==pos)
	print("LIFE_BUBBLE_OK")
	quit()
'''


DESKTOP = r"""
extends SceneTree
var m
func _initialize():
	call_deferred("run")

func tap(index):
	m._sync_desktop_toolbar()
	var bar = m.desktop_toolbar
	assert(bar.visible)
	var at = bar.get_global_transform() * Vector2(4+(index+0.5)*bar.CELL,21)
	hit(at)

func hit(at):
	var normalized = at * 10000.0 / root.get_visible_rect().size
	m._wallpaper_click((roundi(normalized.x)<<16) | roundi(normalized.y))

func run():
	root.size = Vector2i(1280,800)
	m = load("res://scenes/Main.tscn").instantiate()
	root.add_child(m)
	current_scene = m
	var a = m.autonomy
	var c = m.character
	assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
	a.set_process(false)
	c.set_process(false)
	a.is_paused = false
	m.desktop_mode.set_mode(0)
	await process_frame
	var pos = c.global_position
	var ledger = a.kitchen.ledger.snapshot()
	m._sync_desktop_toolbar()
	m.play_dock.choose(6)
	for i in 7:
		tap(i)
		var panel = [m.kitchen_panel,m.foyer_panel,m.art_panel,m.workshop_panel,m.workshop_panel,m.workshop_panel,m.workshop_panel][i]
		assert(panel.visible and m._return_to_wallpaper and not m._wallpaper_active,str(i))
		var locked = m._house_zoom
		m._zoom_camera(-1.0)
		assert(m._house_zoom == locked)
		panel.dismiss()
		assert(m._wallpaper_active and not m._return_to_wallpaper)
	m._sync_desktop_toolbar()
	var side = m.life_sidebar
	assert(side.visible and m.desktop_toolbar.LABELS == ["厨房","玄关","画室","工具区","电脑","书架","起居"])
	var cat_at = m._camera.unproject_position(m.lounge.cat.anchor().global_position + Vector3.UP*0.22)
	hit(cat_at)
	assert(m.lounge_panel.visible and m._return_to_wallpaper)
	m.lounge_panel.dismiss()
	m._sync_desktop_toolbar()
	hit(side.get_global_transform()*Vector2(249,side.size.y-25))
	m._sync_desktop_toolbar()
	assert(side._tools)
	var api = m.api_panel
	api._dir = ProjectSettings.globalize_path("res://.kqs-test-private")
	hit(side.get_global_transform()*Vector2(60,194))
	assert(api.visible and api.capture_blocked and api._key.secret and m._return_to_wallpaper)
	api._model.text = "test-model"
	api._base.text = "http://example.invalid"
	assert(api._profile().is_empty())
	api._base.text = "https://example.invalid/v1"
	api._key.text = "test-placeholder"
	api._post()
	assert(api._saved.configured and api._key.text.is_empty())
	api._base.text = "https://different.invalid/v1"
	assert(api._profile().is_empty())
	api._reset()
	assert(api._saved.configured)
	api._reset()
	assert(not api._saved.configured and not api._saved.has("key"))
	api.dismiss()
	m._sync_desktop_toolbar()
	assert(m._wallpaper_active)
	hit(side.get_global_transform()*Vector2(249,side.size.y-25))
	assert(side._tools)
	m._sync_desktop_toolbar()
	hit(side.get_global_transform()*Vector2(60,109))
	assert(m.hud.need_panel.pinned)
	hit(side.get_global_transform()*Vector2(60,109))
	assert(not m.hud.need_panel.visible)
	hit(side.get_global_transform()*Vector2(109,109))
	var details=m.hud.need_panel
	assert(details.visible and not details.pinned)
	hit(details.get_global_rect().get_center())
	assert(details.visible and c.global_position==pos and not c._is_walking)
	hit(details.get_global_rect().position+Vector2(details.size.x-20,24))
	assert(not details.visible)
	m._sync_desktop_toolbar()
	hit(side.get_global_transform()*Vector2(249,side.size.y-25))
	m._sync_desktop_toolbar()
	assert(side._tools)
	hit(side.get_global_transform()*Vector2(210,109))
	assert(not m.life_bubble.enabled)
	hit(side.get_global_transform()*Vector2(210,109))
	hit(side.get_global_transform()*Vector2(60,72))
	assert(m.appearance_panel.visible)
	m.appearance_panel.dismiss()
	m._sync_desktop_toolbar()
	assert(side._folded and not side._tools)
	var goal = m.goal_panel
	hit(side.get_global_transform()*Vector2(78,25))
	assert(goal.visible and goal.capture_blocked and m._return_to_wallpaper and goal._send.disabled)
	goal._picks.get_child(0).pressed.emit()
	assert(goal._kind=="paint" and not goal._send.disabled)
	goal._send.pressed.emit()
	assert(goal._request.kind=="paint" and not goal._draft.visible)
	goal._withdraw.pressed.emit()
	assert(goal._request.state=="cancelled" and goal._draft.visible)
	goal._picks.get_child(1).pressed.emit()
	assert(goal._kind=="design")
	goal._draft.text = "试着设计一个笔筒"
	goal._count()
	goal._post()
	assert(goal._request.kind=="custom" and not goal._draft.visible)
	goal.dismiss()
	m._sync_desktop_toolbar()
	assert(m._wallpaper_active)
	hit(side.get_global_transform()*Vector2(46,25))
	m._sync_desktop_toolbar()
	assert(not side._folded and side.size.y >= 102)
	hit(side.get_global_transform()*Vector2(169,25))
	assert(goal.visible and goal._request.text=="试着设计一个笔筒")
	var prior = goal._request.id
	var ack = FileAccess.open("res://data/.owner_goal/progress.json",FileAccess.WRITE)
	ack.store_string(JSON.stringify({"id":prior,"state":"review","at":"2026-12-22T13:01:01","steps":1,"result":"design","message":"做好了"}))
	ack.close()
	goal._process(2.1)
	assert(goal._confirm.visible and goal._again.visible and not goal._send.visible)
	goal._confirm.pressed.emit()
	assert(goal._request.state=="done" and goal._draft.visible)
	goal._picks.get_child(2).pressed.emit()
	assert(goal._kind=="run")
	goal._draft.text = "试着设计一个笔筒"
	goal._count()
	goal._send.pressed.emit()
	assert(goal._request.id!=prior and goal._request.state=="open" and not goal._confirm.visible)
	goal.dismiss()
	m._sync_desktop_toolbar()
	var stamp = Time.get_datetime_string_from_system(false,false)
	var expiry = Time.get_datetime_string_from_unix_time(Time.get_unix_time_from_datetime_string(stamp)+180)
	var note = FileAccess.open("res://data/audience_live.json",FileAccess.WRITE)
	note.store_string(JSON.stringify({"schema_version":5,"privacy_veil":false,"decision_id":"note","mind_decision_id":"note",
		"updated_at":stamp,"mind_expires_at":expiry,"mind_card":{"decision_id":"note","expires_at":expiry,"intent":"画木纹"}}))
	note.close()
	side._next_read=0
	m._sync_desktop_toolbar()
	hit(side.get_global_transform()*Vector2(107,26))
	assert(side._ideas and side._shared.size()==1 and side._shared[0].text=="画木纹")
	a.silent_until=Time.get_unix_time_from_system()+120
	m._sync_desktop_toolbar()
	assert(side._shared.is_empty())
	a.silent_until=0
	hit(side.get_global_transform()*Vector2(43,26))
	assert(not side._ideas)
	hit(side.get_global_transform()*Vector2(46,side.size.y-24))
	assert(not m._wallpaper_active and not m.hud.is_hud_hidden())
	var click := InputEventMouseButton.new()
	click.button_index = MOUSE_BUTTON_LEFT
	click.pressed = true
	click.position = m.desktop_toolbar.get_global_transform()*Vector2(42,21)
	root.push_input(click)
	assert(m.kitchen_panel.visible)
	m.kitchen_panel.dismiss()
	for zone in [0,1,2]:
		m._focus_zone(zone)
		var start = m._cam_distance
		m._zoom_camera(-1.0)
		assert(m._cam_distance < start)
		m._zoom_camera(1.0)
		assert(is_equal_approx(m._cam_distance,start))
	m._set_public_view(true)
	m._sync_desktop_toolbar()
	assert(not m.desktop_toolbar.visible and not m.life_sidebar.visible)
	m._set_public_view(false)
	c.set_activity_pose("watch_cat","")
	c.rotation.y = m._camera_pivot.rotation.y
	var facing = c.rotation
	c._glance_wait = 0.0
	c._screen_glance(0.6)
	assert(c._head_pivot.rotation.x < -0.15 and c._glance_time > 0)
	c._screen_glance(1.6)
	assert(c._glance_time == 0 and c._glance_wait > 40)
	for pose in ["sleep","walk","cook","pet_cat","read"]:
		c.set_activity_pose(pose,"")
		c._glance_wait = 0.0
		c._screen_glance(0.6)
		assert(c._glance_time == 0)
	assert(not c.greeting_active() and c.global_position == pos and c.rotation == facing)
	assert(a.kitchen.ledger.snapshot() == ledger and a._pending_owner_event.is_empty())
	print("DESKTOP_OK")
	quit()
"""


class LifeBubbleTest(unittest.TestCase):
    def test_bubble_privacy_navigation_and_real_receipts(self):
        self.check_scene(PROBE, "LIFE_BUBBLE_OK")

    def test_expired_seat_is_physical_only(self):
        self.check_scene(r"""
extends SceneTree
func _initialize():
	call_deferred("run")

func run():
	var ledger = load("res://scripts/integrations/lounge.gd").new()
	ledger.setup()
	assert(ledger.arrive("original").ok and ledger.finish("original","sit").ok)
	var before = ledger.snapshot()
	var record := {"source":"autonomous_studio","decision_id":"old","lock_until":1,
			"status":"no_op","current_item_id":"lounge_sofa","target_item_id":"lounge_sofa",
			"character_grid":[1,2],"activity_name":"在沙发上小坐"}
	var path := "res://data/active_decision_state.json"
	var f := FileAccess.open(path,FileAccess.WRITE)
	f.store_string(JSON.stringify(record))
	f.close()
	var world := "res://data/world_index.json"
	var index = JSON.parse_string(FileAccess.get_file_as_string(world))
	index.character_pose.grid = [1,2]
	f = FileAccess.open(world,FileAccess.WRITE)
	f.store_string(JSON.stringify(index))
	f.close()
	var m = load("res://scenes/Main.tscn").instantiate()
	root.add_child(m)
	current_scene = m
	var decision = m.autonomy.get_active_decision_summary()
	assert(not decision.locked and decision.decision_id.is_empty())
	assert(m.character._current_pose == "lounge_sit" and m.lounge.ledger.snapshot() == before)
	assert(FileAccess.get_file_as_string(path) == JSON.stringify(record))
	assert(not m.character._is_walking and m.autonomy._active_event_id.is_empty())
	print("EXPIRED_SEAT_OK")
	quit()
""", "EXPIRED_SEAT_OK")

    def test_desktop_controls_and_visual_glance(self):
        self.check_scene(DESKTOP, "DESKTOP_OK")

    def check_scene(self, probe, marker):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "scene"
            for name in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / name, root / name)
            for name in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / name, root / name)
            data = root / "data"
            example = root / "example.json"
            example.write_text(json.dumps(home_rooms.example_layout()))
            home_rooms.export_home(example, data)
            (data / "brain_config.json").write_text('{"enabled":false}')
            (data / "integrations.json").write_text("{}")
            if probe == DESKTOP:
                (data / "needs_policy.json").write_text('{"enabled":true,"allowed":["energy"]}')
                (data / ".needs").mkdir(exist_ok=True)
                (data / ".needs/state.json").write_text(json.dumps({
                    "version": 1, "isolated": False, "enabled": ["energy"], "values": {"energy":61},
                    "policy": {"revision": 1, "allowed": ["energy"]},
                }))
            (root / "probe.gd").write_text(probe)
            for args in (["--editor","--import"], ["--script","probe.gd","--quit-after","65"]):
                p = subprocess.run([os.environ.get("GODOT_BIN","godot"),"--headless","--path",str(root),*args],
                                   cwd=root, capture_output=True, text=True, timeout=45,
                                   env={"HOME": tmp, "PATH": os.environ["PATH"], "TMPDIR": tmp})
                self.assertEqual(p.returncode, 0, p.stdout+p.stderr)
                self.assertNotIn("ERROR:",p.stderr,p.stderr)
            self.assertIn(marker,p.stdout,p.stdout+p.stderr)
            if probe == DESKTOP:
                from studio import owner_goal
                self.assertEqual(owner_goal._read(data)[0]["text"],"试着设计一个笔筒")
            self.assertFalse((root / "previews").exists())


if __name__ == "__main__":
    unittest.main()
