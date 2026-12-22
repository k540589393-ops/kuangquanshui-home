"""Drive the guest controls against a new local ledger with no home or network."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = r'''extends SceneTree
const Lounge := preload("res://scripts/integrations/lounge.gd")
const PanelUI := preload("res://scripts/ui/lounge_panel.gd")
var panel := PanelUI.new()
var lounge := Lounge.new()
var orders := []
var cat := "在打盹"

func _initialize() -> void:
	call_deferred("run")

func refresh() -> void:
	var data := lounge.snapshot()
	data.cat = {"label":cat}
	var before := data.duplicate(true)
	panel.present(data)
	assert(before == data)

func guest(order: Dictionary) -> void:
	orders.append(order)
	var result := lounge.act("guest",order)
	assert(result.ok,str(order,result))
	refresh()
	panel.show_result(result)

func resident(action: String, extra := {}) -> void:
	var order := {"rev":lounge.snapshot().rev,"action":action}
	order.merge(extra)
	assert(lounge.act("resident",order).ok,str(order))
	refresh()

func bounds() -> void:
	var rect: Rect2 = panel.get_global_rect()
	assert(root.get_visible_rect().encloses(rect),str(root.size,rect))
	var controls := []
	for c in panel._page.get_children() + panel._card.get_children():
		if c is Panel or not c.is_visible_in_tree() or c == panel._page:
			continue
		var box: Rect2 = c.get_global_rect()
		assert(rect.grow(0.1).encloses(box),str(c,box,rect))
		for other in controls:
			assert(not box.grow(-0.2).intersects(other),str(c,box,other))
		controls.append(box)

func mouse(position: Vector2, down: bool, twice := false) -> void:
	var e := InputEventMouseButton.new()
	e.pressed = down
	e.button_index = MOUSE_BUTTON_LEFT
	e.position = position
	e.double_click = twice
	root.push_input(e)

func press(key: String, twice := false) -> void:
	var b: Button = panel._buttons[key]
	assert(b.is_visible_in_tree() and not b.disabled,key)
	var pos := b.get_global_rect().get_center()
	mouse(pos,true,twice)
	mouse(pos,false)
	if panel.visible:
		bounds()

func write(line: String) -> void:
	var e: LineEdit = panel._editor
	assert(e.visible and e.editable)
	e.grab_focus()
	e.text = ""
	e.insert_text_at_caret(line)
	e.text_changed.emit(e.text)

func run() -> void:
	root.size = Vector2i(1280,800)
	root.add_child(panel)
	lounge.setup("res://scratch/ui.json")
	assert(lounge.available())
	panel.order_requested.connect(guest)
	refresh()
	assert(panel.position.x > 640 and panel.capture_blocked)
	assert(panel._icons.cat.texture == panel._faces.nap)
	assert(panel._buttons.sip.disabled and not panel._buttons.leave.visible)
	assert(panel._labels.seat_detail.text.contains("未入座"))
	press("回忆册")
	assert(not panel._editor.visible and orders.is_empty())
	panel.show_notice()
	assert(panel._buttons.invite.visible and orders.is_empty())
	write("来坐坐吗？")
	press("30 分钟")
	press("invite")
	assert(orders[-1].minutes == 30 and lounge.snapshot().invite.note == "来坐坐吗？")
	assert(not panel._buttons.accept.visible and not panel._buttons.counter.visible)
	press("cancel")
	assert(lounge.snapshot().invite.status == "withdrawn")
	resident("invite",{"text":"[b]一起喝茶吗？[/b]"})
	assert(not panel._paper.bbcode_enabled and panel._paper.text.contains("[b]"))
	assert(not panel._buttons.cancel.visible)
	write("晚一点好吗？")
	press("2 小时")
	press("counter")
	assert(orders[-1].minutes == 120 and lounge.snapshot().invite.author == "guest")
	resident("counter",{"id":lounge.snapshot().invite.id})
	press("decline")
	resident("invite")
	press("accept")
	assert(not lounge.snapshot().guest_seated and not lounge.snapshot().resident_seated)
	assert(panel._buttons.cancel.visible and panel._buttons.counter.visible)
	press("坐一会儿")
	press("pour")
	assert(panel._buttons.sip.disabled and panel._buttons.pour.disabled)
	press("sit")
	press("leave",true)
	assert(lounge.snapshot().guest_seated)
	press("sip")
	assert(not lounge.snapshot().guest_tea and lounge.snapshot().resident_tea)
	assert(lounge.snapshot().memories.is_empty())
	press("feed")
	press("feed")
	press("feed")
	assert(panel._buttons.feed.disabled and lounge.snapshot().snacks == 3)

	# A changed seat between pointer down and up must not retry an old click.
	var count := orders.size()
	var play: Vector2 = panel._buttons.play.get_global_rect().get_center()
	mouse(play,true)
	assert(lounge.arrive("visit-1").ok)
	cat = "在客厅散步"
	refresh()
	mouse(play,false)
	assert(orders.size() == count)
	assert(panel._labels.cat.text.contains(cat) and panel._icons.cat.texture == panel._faces.cat)
	assert(panel._labels.seat_detail.text.contains("也在座"))
	assert(lounge.snapshot().memories.size() == 1)
	press("play")
	press("回忆册")
	assert(panel._labels.heading.text.contains("你挥"))
	press("previous")
	var id: String = panel._memory_id
	resident("note",{"id":id,"text":"不公开的文字"})
	assert(not str(panel._view).contains("不公开"))
	assert(not panel._paper.text.contains("不公开"))
	# Even a resident-only record routed here by mistake must stay private.
	panel.update_view(lounge.context())
	assert(not str(panel._view).contains("不公开") and not panel._paper.text.contains("不公开"))
	refresh()
	write("茶".repeat(90))
	assert(panel._editor.text.length() == 80)
	write("薄荷茶")
	assert(lounge.finish("visit-1","sip").ok)
	refresh()
	assert(panel._memory_id == id and panel._editor.text == "薄荷茶")
	press("note")
	assert(orders[-1].id == id and panel._paper.text.contains("薄荷茶"))
	write("热茶")
	press("note")
	assert(not panel._paper.text.contains("薄荷茶"))
	resident("note",{"id":id,"text":"愿意分享","share":true})
	assert(panel._paper.text.contains("愿意分享"))
	press("retract")
	assert(orders[-1].text == "" and panel._paper.text.contains("愿意分享"))
	resident("note",{"id":id,"share":false})
	assert(not panel._paper.text.contains("愿意分享"))
	press("next")
	press("next")
	assert(panel._labels.heading.text.contains("矿泉水喝了茶"))
	assert(lounge.finish("mat-2","play").ok)
	refresh()
	press("next")
	assert(panel._labels.heading.text.contains("矿泉水挥"))
	assert(not lounge.snapshot().resident_seated)
	assert(lounge.arrive("visit-3").ok)
	refresh()
	for screen in [Vector2i(320,568),Vector2i(390,720),Vector2i(640,360),Vector2i(1920,1080)]:
		root.size = screen
		panel._arrange()
		for tab in panel.TABS:
			press(tab)
	press("坐一会儿")
	press("leave")
	assert(lounge.snapshot().resident_seated and not lounge.snapshot().guest_seated)
	press("回忆册")
	write("未发送")
	panel.update_view({"available":false})
	assert(panel._paper.text.is_empty() and panel._editor.text.is_empty())
	assert(not panel._buttons.note.visible and panel._buttons["小邀请"].disabled)
	refresh()
	press("回忆册")
	panel._editor.menu_option(LineEdit.MENU_UNDO)
	assert(panel._editor.text.is_empty())
	write("未发送")
	count = orders.size()
	var escape := InputEventKey.new()
	escape.keycode = KEY_ESCAPE
	escape.pressed = true
	root.push_input(escape)
	assert(not panel.visible and panel.capture_blocked and panel._view.is_empty())
	assert(panel._paper.text.is_empty() and panel._editor.text.is_empty())
	refresh()
	assert(panel._tab == panel.SEATS and panel.capture_blocked)
	press("close")
	assert(not panel.visible and orders.size() == count)
	assert(not DirAccess.dir_exists_absolute("res://data"))
	print("LOUNGE_UI_OK")
	quit()
'''


class LoungePanelTests(unittest.TestCase):
    def test_guest_actions_invites_and_shared_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("ui/lounge_panel.gd", "ui/lounge_art.gd", "integrations/lounge.gd",
                         "integrations/lounge_store.gd", "integrations/dining.gd"):
                target = root / "scripts" / name
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(ROOT / "scripts" / name, target)
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="LoungeUI"\n')
            (root / "probe.gd").write_text(PROBE)
            result = subprocess.run(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", tmp,
                 "--script", "probe.gd", "--quit-after", "90"],
                cwd=tmp, capture_output=True, text=True, timeout=30,
                env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]})
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertNotIn("ERROR:", out, out)
            self.assertIn("LOUNGE_UI_OK", out)


if __name__ == "__main__":
    unittest.main()
