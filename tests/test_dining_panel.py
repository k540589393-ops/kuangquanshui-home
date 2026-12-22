"""Click through guest dining against the real transition code, no home or network."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = r'''extends SceneTree
const Dining := preload("res://dining.gd")
const Screen := preload("res://kitchen_panel.gd")
var panel := Screen.new()
var table := panel._dining
var orders := []
var data := {"plates":[{"id":"p1","name":"草莓炒饭","halves":2}],"stored":[]}
var now := int(Time.get_unix_time_from_system())

func _initialize() -> void:
	call_deferred("run")

func refresh() -> void:
	var v := Dining.view(data,now)
	var before := v.duplicate(true)
	panel.present({"available":true,"dining":v,"level":1,"xp":0,
		"stock_sources":{"番茄":{"initial":2,"guest":1,"legacy":0}}})
	assert(v == before)

func guest(order: Dictionary) -> void:
	orders.append(order)
	var result := Dining.act(data,"guest",order,now)
	assert(result.ok, str(order,result))
	refresh()
	panel.show_result(result)

func resident(action: String, body := {}) -> void:
	var order := {"action":action,"op":"dining","rev":Dining.view(data,now).rev}
	order.merge(body)
	var result := Dining.act(data,"resident",order,now)
	assert(result.ok,str(result))
	refresh()

func bounds() -> void:
	var frame := table.get_global_rect()
	assert(panel.get_global_rect().encloses(frame),str(root.size,frame))
	var previous := []
	for child in table.get_children():
		if not child.visible:
			continue
		var rect: Rect2 = child.get_global_rect()
		assert(frame.grow(0.1).encloses(rect),str(root.size,child,rect,frame))
		for other in previous:
			assert(not rect.grow(-0.2).intersects(other),str(root.size,child,rect,other))
		previous.append(rect)

func mouse(position: Vector2, down: bool, twice := false) -> void:
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = down
	event.double_click = twice
	event.position = position
	root.push_input(event)

func press(key: String, twice := false) -> void:
	var button: Button = table._buttons[key] if table._buttons.has(key) else panel._buttons[key]
	assert(button.is_visible_in_tree() and not button.disabled,key)
	var pos := button.get_global_rect().get_center()
	mouse(pos,true,twice)
	mouse(pos,false)
	if table.is_visible_in_tree():
		bounds()

func write(s: String) -> void:
	assert(table._editor.visible)
	table._editor.grab_focus()
	table._editor.text = ""
	table._editor.insert_text_at_caret(s)
	assert(table._editor.text == s)
	table._editor.text_changed.emit(s)

func run() -> void:
	root.size = Vector2i(1280,800)
	root.add_child(panel)
	panel.order_requested.connect(guest)
	refresh()
	press("番茄")
	assert(panel._labels.help.text.contains("你补给 1"))
	press("餐桌互动")
	assert(panel.capture_blocked and orders.is_empty())
	resident("invite",{"text":"吃饭吗？"})
	resident("offer",{"id":"p1","text":"酱汁在旁边。"})
	resident("note",{"text":"[b]秘密配方[/b]"})
	for dims in [Vector2i(390,700),Vector2i(320,568),Vector2i(800,500),Vector2i(2940,1912),Vector2i(1280,800)]:
		root.size = dims
		await process_frame
		for tab in table.NAV:
			press(tab)
	assert(table._paper.text == "[b]秘密配方[/b]" and not table._paper.bbcode_enabled)
	assert(not table._buttons.retract.visible and orders.is_empty())
	press("邀约")
	assert(table._paper.text.contains("吃饭吗？"))
	press("2 小时")
	write("要晚些才有空。")
	press("counter")
	assert(orders[-1].action == "counter" and orders[-1].minutes == 120 and orders[-1].id == "i1")
	assert(data.dining.invite.author == "guest" and data.dining.invite.note == "要晚些才有空。")
	press("cancel")
	press("invite")
	assert(data.dining.invite.note == "")
	press("cancel")
	resident("invite")
	press("decline")
	resident("invite")
	press("accept")
	assert(data.dining.invite.status == "accepted" and not data.dining.get("guest_seated",false))
	assert(table._buttons.counter.visible)
	press("我的餐垫")
	press("reject")
	assert(data.plates.size() == 1 and data.dining.offer.is_empty())
	resident("offer",{"id":"p1"})
	press("take")
	assert(data.plates.is_empty() and table._buttons.bite.disabled)
	press("return")
	resident("offer",{"id":"p1"})
	press("take")
	press("unpack")
	press("sit")
	resident("sit")
	assert(table._labels.heading.text == "一起坐坐")
	press("bite")
	press("bite",true)
	assert(data.dining.plate.halves == 1 and table._labels.owner.text.contains("半份"))
	Dining.resident_meal(data,now)
	refresh()
	assert(table._labels.heading.text == "一起吃饭")
	press("pack")
	press("leave")
	assert(table._labels.detail.text.contains("一起吃饭"))
	press("write")
	assert(table._buttons.send.disabled)
	write("这口酸酸的")
	press("send")
	assert(orders[-1].action == "card" and orders[-1].id == "p1")
	assert(table._paper.text.contains("草莓炒饭") and table._paper.text.contains("这口酸酸的"))
	press("previous")
	assert(not table._buttons.retract.visible)
	press("next")
	press("retract")
	assert(data.dining.messages.size() == 1)
	press("target")
	write("今天有空")
	press("send")
	assert(orders[-1].action == "note" and not orders[-1].has("id"))
	press("我的餐垫")
	press("unpack")
	press("sit")
	press("bite")
	press("wash")
	assert(not data.dining.dirty and data.dining.plate.is_empty())
	data.plates.append({"id":"p2","name":"炒面","halves":2})
	resident("offer",{"id":"p2","text":"留给你的一份炒面"})
	press("take")
	assert(table._paper.text.contains("留给你的一份炒面"))
	var before := orders.size()
	press("discard")
	assert(table._buttons.confirm.visible and orders.size()==before)
	resident("note",{"text":"有空再吃也可以"})
	assert(not table._buttons.confirm.visible and data.dining.plate.id == "p2")
	press("discard")
	press("keep")
	assert(orders.size()==before and data.dining.plate.id == "p2")
	press("discard")
	press("confirm")
	assert(orders[-1].confirm and orders[-1].id == "p2" and data.dining.dirty)
	press("便签与试吃")
	write("PRIVATE_TEXT")
	var count := orders.size()
	press("close")
	assert(panel.capture_blocked and not panel.visible)
	assert(table._view.is_empty() and table._editor.text.is_empty() and table._paper.text.is_empty())
	assert(not table._editor.has_undo() and not table._editor.has_focus())
	refresh()
	press("餐桌互动")
	press("便签与试吃")
	assert(orders.size() == count and table._editor.text == "")
	panel.update_view({"available":false})
	assert(table._view.is_empty() and not table.visible and table._paper.text.is_empty())
	assert(not DirAccess.dir_exists_absolute("res://data"))
	print("DINING_PANEL_OK")
	quit()
'''


class DiningPanelTests(unittest.TestCase):
    def test_table_invitation_and_signed_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in ("ui/kitchen_panel.gd", "ui/dining_panel.gd", "ui/prep_panel.gd", "integrations/dining.gd"):
                src = ROOT / "scripts" / rel
                shutil.copyfile(src, root / src.name)
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="DiningUI"\n')
            (root / "probe.gd").write_text(PROBE)
            result = subprocess.run(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", tmp,
                 "--script", "probe.gd", "--quit-after", "90"],
                capture_output=True, text=True, timeout=30, cwd=tmp,
                env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]})
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertNotIn("ERROR:", out, out)
            self.assertIn("DINING_PANEL_OK", out)


if __name__ == "__main__":
    unittest.main()
