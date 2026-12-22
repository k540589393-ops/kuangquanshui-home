"""Exercise the local grocery UI in an empty Godot project. No room, network or save."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = r'''extends SceneTree
const Screen := preload("res://kitchen_panel.gd")
var panel := Screen.new()
var orders := []

func _initialize() -> void:
	call_deferred("run")

func press(key: String) -> void:
	var button: Button = panel._buttons[key]
	assert(button.is_visible_in_tree() and not button.disabled, key)
	for down in [true, false]:
		var click := InputEventMouseButton.new()
		click.button_index = MOUSE_BUTTON_LEFT
		click.pressed = down
		click.position = button.get_global_rect().get_center()
		root.push_input(click)

func bounds() -> void:
	var frame := panel.get_global_rect()
	assert(root.get_visible_rect().encloses(frame), str(root.size,frame))
	if root.size.x > 2*frame.size.x+64:
		assert(is_equal_approx(root.size.x-frame.end.x,28.0), str(frame))
	else:
		assert(absf(frame.get_center().x-root.size.x*0.5)<=1, str(frame))
	var checked := []
	for b in panel._buttons.values() + panel._labels.values() + [panel._progress]:
		if not b.visible:
			continue
		var rect: Rect2 = b.get_global_rect()
		assert(frame.encloses(rect), str(root.size, rect, frame))
		for previous in checked:
			assert(not rect.grow(-0.1).intersects(previous), str(root.size, rect, previous))
		checked.append(rect)

func check_refill() -> void:
	var recipes := [
		{"name":"煎蛋","ingredients":["鸡蛋"],"method":"煎"},
		{"name":"番茄蛋面","ingredients":["鸡蛋","番茄","面条"],"method":"煮","note":"私密"},
	]
	var sample := {"available":true,"stock":{"鸡蛋":2,"番茄":0,"面条":0},"recipes":recipes,
		"saved_recipes":[{"name":"私藏菜","ingredients":["草莓"],"method":"炒"}]}
	panel.present(sample)
	press("餐桌与食谱")
	assert(panel._buttons.refill2.disabled and panel._buttons.refill2.text=="食材已齐")
	assert(not JSON.stringify(panel._published).contains("私"))
	bounds()
	var count := orders.size()
	press("refill3")
	bounds()
	assert(panel._tab==0 and panel._selected==["番茄","面条"] and panel._amount==1)
	assert(panel._labels.status.text.contains("各补 1 份") and panel._buttons.send.text.contains("确认"))
	assert(not panel._buttons.more.visible and not panel._buttons.meal.visible)
	assert(panel.matches_refill(sample))
	press("cancel_refill")
	assert(panel._selected.is_empty() and panel._buttons.send.disabled)
	press("餐桌与食谱")
	press("refill3")
	sample.stock["面条"] = 1
	assert(not panel.matches_refill(sample))
	panel.update_view(sample)
	assert(panel._refill.is_empty() and panel._buttons.send.disabled and panel._labels.status.text.contains("已清除"))
	press("餐桌与食谱")
	press("refill3")
	sample.recipes = []
	assert(not panel.matches_refill(sample))
	panel.update_view(sample)
	assert(panel._selected.is_empty() and panel._refill.is_empty() and panel._published.is_empty())
	panel._send()
	assert(orders.size()==count)
	sample.recipes = recipes
	panel.update_view(sample)
	press("餐桌与食谱")
	press("refill3")
	assert(panel._selected==["番茄"])
	press("send")
	assert(orders.size()==count+1 and orders[-1]=={"op":"supply","items":{"番茄":1}})
	panel.show_result({"ok":false,"error":"stale_recipe"})
	assert(panel._refill.is_empty() and panel._selected.is_empty() and panel._buttons.send.disabled)
	press("餐桌与食谱")
	press("refill3")
	press("send")
	sample.stock["番茄"] = 1
	panel.update_view(sample)
	panel.show_result({"ok":true})
	assert(panel._selected.is_empty() and panel._buttons.send.disabled)
	press("餐桌与食谱")
	assert(panel._buttons.refill3.disabled)
	# A separate side is also needed for one serving. A replacement sharing
	# the same name and main ingredients cannot reuse the old confirmation.
	recipes[1].merge({"recipe_id":"v2","version":2,"side":"草莓","style":"双拼"})
	panel.update_view(sample)
	press("refill3")
	assert(panel._selected == ["草莓"] and panel.matches_refill(sample))
	recipes[1].recipe_id = "v3"
	assert(not panel.matches_refill(sample))
	panel.update_view(sample)
	assert(panel._selected.is_empty() and panel._refill.is_empty())
	press("餐桌与食谱")
	press("refill3")
	press("send")
	assert(orders[-1] == {"op":"supply","items":{"草莓":1}})
	panel.show_result({"ok":true})
	press("close")
	assert(panel._published.is_empty() and panel._refill.is_empty())


func run() -> void:
	root.size = Vector2i(1280,800)
	root.add_child(panel)
	panel.order_requested.connect(func(v): orders.append(v))
	assert(not panel.visible and not panel.capture_blocked)
	var view := {"available":true,"stock":{"米饭":2, "草莓":99},"level":2,"xp":65,"next_xp":90,
		"prep":{"ingredients":["豆腐"],"stage":"已清洗"},
		"pot":{"ingredients":["鸡蛋","草莓"],"method":"煎","stage":"已关火"},
		"plates":[{"name":"草莓面","halves":1,"quality":"小失手"}],
		"stored":[{"name":"家常简餐","halves":2}],
		"last":{"name":"草莓面","quality":"小失手","xp_gain":6,"reason":"煮得过软"},
		"recipes":[{"name":"红色海浪","ingredients":["面条","草莓"],"method":"煮","note":"私密"}],
		"suggestion":{"ingredients":["米饭"],"method":"炒"},
		"preferences":{"甜":"私密"},"opinions":["私密"],"saved_recipes":[{"name":"私密"}]}
	var original := view.duplicate(true)
	panel.present(view)
	await process_frame
	assert(panel.visible and panel.capture_blocked and panel._progress.value == 50)
	assert(panel._buttons["草莓"].text.contains("99"))
	assert(panel._buttons["面条"].text.contains("0"))
	assert(panel._buttons.send.disabled and panel._buttons.less.disabled)
	assert(Screen.FOODS.size() == 12 and Screen.METHODS.size() == 4)
	for food in Screen.FOODS:
		assert(panel._buttons[food].icon.get_size() == Vector2(30,30))
	for dims in [Vector2i(390,700),Vector2i(320,568),Vector2i(800,500),Vector2i(2940,1912),Vector2i(1280,800)]:
		root.size = dims
		await process_frame
		for tab in Screen.TABS:
			press(tab)
			assert(panel._tab == Screen.TABS.find(tab))
			bounds()
	press("冰箱补给")
	assert(orders.is_empty())
	press("米饭")
	press("辣椒")
	press("鸡蛋")
	press("辣椒")
	press("more")
	press("send")
	assert(orders == [{"op":"supply","items":{"米饭":2,"鸡蛋":2}}])
	panel._send()
	assert(orders.size() == 1 and panel._buttons.meal.disabled)
	panel.show_result({"ok":true})
	panel.update_view(view)
	assert(panel._selected.is_empty() and panel._buttons.send.disabled)
	press("meal")
	assert(orders[1] == {"op":"meal"})
	panel.show_result({"ok":false,"error":"fridge_full"})
	assert(panel._labels.status.text.contains("已满"))
	press("配方建议")
	for entry in ["米饭","鸡蛋","草莓","辣椒","豆腐"]:
		press(entry)
	assert(panel._selected.size() == 4 and not panel._buttons["豆腐"].button_pressed)
	press("煎")
	press("send")
	assert(orders[2] == {"op":"suggest","ingredients":["米饭","鸡蛋","草莓","辣椒"],"method":"煎"})
	panel.show_result({"ok":false,"error":"私密"})
	assert(not panel._labels.status.text.contains("私密"))
	press("send")
	panel.show_result({"ok":true})
	press("餐桌与食谱")
	assert(panel._lines[0].contains("已清洗") and panel._lines[1].contains("已关火"))
	assert(panel._lines[2].contains("煮得过软") and panel._lines[3].contains("半份"))
	assert(not JSON.stringify(panel._lines).contains("私密"))
	press("after")
	assert(panel._buttons.after.disabled and panel._lines[-1].contains("红色海浪"))
	press("before")
	assert(panel._buttons.before.disabled)
	assert(view == original)
	panel.update_view({"available":false})
	assert(panel._buttons.send.disabled and panel._buttons.meal.disabled)
	panel._submit("meal")
	assert(orders.size() == 4 and panel._stock.is_empty() and panel._lines.is_empty())
	panel.update_view({"available":true,"level":10,"xp":720,"next_xp":720})
	assert(panel._progress.value == 100 and panel._labels.xp.text == "已满级")
	press("close")
	assert(not panel.visible and panel.capture_blocked)
	panel.present(view)
	var esc := InputEventKey.new()
	esc.keycode = KEY_ESCAPE
	esc.pressed = true
	panel._input(esc)
	assert(not panel.visible and panel._lines.is_empty() and panel._stock.is_empty())
	assert(orders.size() == 4 and panel._selected.is_empty() and panel._pending.is_empty())
	for dims in [Vector2i(320,568),Vector2i(1280,800)]:
		root.size = dims
		await process_frame
		check_refill()
	assert(not DirAccess.dir_exists_absolute("res://data"))
	print("KITCHEN_PANEL_OK")
	quit()
'''


class KitchenPanelTests(unittest.TestCase):
    def test_groceries_recipe_suggestions_privacy_and_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("kitchen_panel.gd", "dining_panel.gd", "prep_panel.gd"):
                shutil.copyfile(ROOT / "scripts/ui" / name, root / name)
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="GroceryUI"\n')
            (root / "probe.gd").write_text(PROBE)
            p = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", tmp,
                                "--script", "probe.gd", "--quit-after", "90"],
                               capture_output=True, text=True, timeout=30, cwd=tmp,
                               env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]})
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertNotIn("ERROR:", p.stderr, p.stderr)
            self.assertIn("KITCHEN_PANEL_OK", p.stdout, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
