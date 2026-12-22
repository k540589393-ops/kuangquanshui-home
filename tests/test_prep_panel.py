"""Click through joint preparation in an empty project using only synthetic food."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = r'''extends SceneTree
const Screen := preload("res://scripts/ui/kitchen_panel.gd")
const Prep := preload("res://scripts/integrations/shared_prep.gd")
const Dining := preload("res://scripts/integrations/dining.gd")
const Pantry := preload("res://scripts/integrations/pantry.gd")
var panel := Screen.new()
var tray := panel._prep
var now := int(Time.get_unix_time_from_system())
var food := ["米饭","鸡蛋","番茄","草莓"]
var orders := []
var data := {"plates":[],"stored":[],"tasted":[],"stock":{"米饭":2,"鸡蛋":3,"番茄":2,"草莓":2},
	"prep":{},"pot":{},"avoid":[]}
var recipes := [
	{"name":"番茄煎蛋","ingredients":["鸡蛋","番茄"],"method":"煎","note":"私密"},
	{"name":"草莓蛋炒饭","ingredients":["米饭","鸡蛋","草莓"],"method":"炒","recipe_id":"old"},
	{"name":"小碟蛋饭","ingredients":["米饭","鸡蛋"],"side":"草莓","method":"煮","style":"花环",
		"version":2,"recipe_id":"new","parent_id":"old","note":"私密"}]

func _initialize() -> void:
	call_deferred("run")

func refresh() -> void:
	var v := {"available":true, "collab":Prep.view(data,now), "dining":Dining.view(data,now),
		"prep":data.prep, "stock":data.stock, "recipes":recipes,
		"saved_recipes":[{"name":"私密配方"}],"preferences":{"甜":"私密"}}
	var original := v.duplicate(true)
	panel.present(v)
	assert(v == original)
	assert(not JSON.stringify(tray._book).contains("私密"))

func guest(order: Dictionary) -> void:
	orders.append(order)
	var result := Prep.act(data,"guest",order,now)
	assert(result.ok,str(order,result))
	refresh()
	panel.show_result(result)

func resident(kind: String, body := {}) -> void:
	var order := {"action":"ask","op":"prep","rev":Prep.view(data,now).rev,"kind":kind}
	order.merge(body)
	var result := Prep.act(data,"resident",order,now)
	assert(result.ok,str(order,result))
	refresh()

func bounds() -> void:
	var frame := tray.get_global_rect()
	assert(panel.get_global_rect().encloses(frame),str(root.size,frame))
	var previous := []
	for child in tray.get_children():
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
	var b: Button = tray._buttons[key] if tray._buttons.has(key) else panel._buttons[key]
	assert(b.is_visible_in_tree() and not b.disabled,key)
	var pos := b.get_global_rect().get_center()
	mouse(pos,true,twice)
	mouse(pos,false)
	if tray.is_visible_in_tree():
		bounds()

func run() -> void:
	root.size = Vector2i(1280,800)
	root.add_child(panel)
	panel.order_requested.connect(guest)
	Pantry.initialize(data,true)
	refresh()
	press("一起备餐")
	assert(tray._orders.is_empty())
	resident("deliver",{"ingredients":food,"servings":2,"note":"[b]帮我拿两份？[/b]"})
	assert(not tray._paper.bbcode_enabled and tray._paper.text.contains("[b]"))
	for dims in [Vector2i(390,700),Vector2i(320,568),Vector2i(800,500),Vector2i(2940,1912),Vector2i(1280,800)]:
		root.size = dims
		await process_frame
		for tab in tray.NAV:
			press(tab)
		assert(tray._labels.b.text.contains("上版"))
		assert(tray._labels.status.text.contains("主料、做法、小碟、摆盘"))
		press("next1")
		assert(tray._labels.b.text.contains("对照") and tray._labels.name1.text.contains("番茄煎蛋"))
		press("prev0")
		press("next0")
		press("备餐邀请")
	assert(orders.is_empty())
	press("deliver")
	assert(not orders[-1].has("value") and data.prep.delivered and data.stock["鸡蛋"] == 1)
	resident("wash")
	press("food2")
	assert(data.prep.washed == ["番茄"] and tray._buttons.food2.disabled and tray._buttons.food2.text.contains("已洗"))
	press("food1",true)
	assert(data.prep.washed == ["番茄"])
	press("decline")
	assert(data.collab.last.action == "decline" and data.prep.washed == ["番茄"] and tray._orders.is_empty())
	resident("wash")
	assert(tray._buttons.food2.disabled)
	for i in [0,1,3]:
		press("food%d" % i)
	assert(data.prep.stage == "已清洗" and data.collab.request.is_empty())
	resident("split",{"options":["草莓","番茄"]})
	assert(tray._buttons.food1.disabled and not tray._buttons.food3.disabled)
	press("food3")
	assert(data.prep.side == "草莓" and tray._buttons.food3.text.contains("小碟"))
	data.plates = [{"id":"dish","name":"蛋饭","halves":2,"ingredients":["米饭","鸡蛋"],"side":"草莓"}]
	resident("plate",{"dish":"dish","options":["花环"]})
	assert(tray._buttons["家常"].disabled and tray._buttons["双拼"].disabled)
	press("花环")
	assert(data.plates[0].style == "花环")
	data.dining = {"packed":true,"rev":5,"plate":{"id":"mine","name":"煎蛋","ingredients":["鸡蛋"],"halves":1}}
	refresh()
	press("我的摆盘")
	assert(tray._orders.is_empty() and tray._paper.text.contains("餐盒"))
	data.dining.packed = false
	refresh()
	press("双拼")
	assert(orders[-1].id == "mine" and data.dining.plate.style == "双拼" and data.plates[0].style == "花环")
	assert(tray._labels.detail.text.contains("双拼"))
	press("备餐邀请")
	resident("plate",{"dish":"dish"})
	var pos: Vector2 = tray._buttons["花环"].get_global_rect().get_center()
	var count := orders.size()
	mouse(pos,true)
	data.collab.rev += 1
	refresh()
	mouse(pos,false)
	assert(orders.size()==count)
	now += 3600
	refresh()
	assert(not tray.invited() and tray._orders.is_empty() and tray._labels.detail.text.contains("过期"))
	press("食谱对照")
	recipes.clear()
	refresh()
	assert(tray._book.is_empty() and tray._labels.name0.text.is_empty() and tray._labels.status.text.is_empty())
	assert(orders.size()==count)
	press("close")
	assert(tray._collab.is_empty() and tray._prep.is_empty() and tray._plate.is_empty() and tray._paper.text.is_empty())
	assert(not DirAccess.dir_exists_absolute("res://data"))
	print("PREP_PANEL_OK")
	quit()
'''


class PrepPanelTests(unittest.TestCase):
    def test_joint_prep_guest_plate_and_public_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder, names in {"ui": ("kitchen_panel", "dining_panel", "prep_panel"),
                                  "integrations": ("shared_prep", "dining", "pantry")}.items():
                dest = root / "scripts" / folder
                dest.mkdir(parents=True)
                for name in names:
                    shutil.copyfile(ROOT / "scripts" / folder / f"{name}.gd", dest / f"{name}.gd")
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="PrepUI"\n')
            (root / "probe.gd").write_text(PROBE)
            result = subprocess.run(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", tmp,
                 "--script", "probe.gd", "--quit-after", "90"],
                capture_output=True, text=True, timeout=30, cwd=tmp,
                env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]})
            out = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, out)
            self.assertNotIn("ERROR:", out, out)
            self.assertIn("PREP_PANEL_OK", out)


if __name__ == "__main__":
    unittest.main()
