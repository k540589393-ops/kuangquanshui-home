"""Render synthetic meals with no life engine, listener, user data or real kitchen ledger."""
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


PROBE = r'''extends SceneTree
const Neighbors := preload("res://scripts/voxel/house_neighbors.gd")
const Food := preload("res://scripts/voxel/kitchen_voxels.gd")
const Fixtures := preload("res://scripts/voxel/amenities.gd")

func _initialize() -> void:
	call_deferred("run")

func shape(node: Node) -> int:
	var mesh: ArrayMesh = node.get_node("MatteMesh").mesh
	var arrays := mesh.surface_get_arrays(0)
	return hash([arrays[Mesh.ARRAY_VERTEX], arrays[Mesh.ARRAY_COLOR]])

func bounds(node: Node3D) -> AABB:
	var mesh: MeshInstance3D = node.get_node("MatteMesh")
	return node.transform * mesh.get_aabb()

func run() -> void:
	var layout: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/rooms/kitchen.json"))
	var main: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://data/room_layout.json"))
	var active := RoomBuilder.new()
	root.add_child(active)
	active.active_room_id = "kitchen"
	active.use_connected_shell = true
	active.build_from_layout(layout)
	var neighbors := Neighbors.new()
	root.add_child(neighbors)
	assert(neighbors.sync("main_room", main))
	var distant := neighbors.get_node("View_kitchen/Item_dining_table")
	var table := active.get_node("Items/Item_dining_table/MeshPivot")
	var stove := active.get_node("Items/Item_stove/MeshPivot")
	var sink := active.get_node("Items/Item_kitchen_sink/MeshPivot")
	var fridge := active.get_node("Items/Item_fridge/MeshPivot")
	var collider := active.get_node("Items/Item_dining_table/ClickCollider")
	var food := ["番茄", "鸡蛋", "辣椒", "米饭"]
	var example := {"id":"one", "ingredients":food, "quality":"成功", "method":"炒", "halves":2}
	var view := {"available":true, "stock":{"番茄":2}, "plates":[], "stored":[], "prep":{}, "pot":{}}
	var empty := shape(fridge.get_child(0))
	active.set_kitchen_view(view)
	assert(not table.get_child(0).has_node("Plate1"))
	assert(shape(fridge.get_child(0)) != empty)
	var closed := shape(fridge.get_child(0))
	active.update_item_state("fridge", {"active":true})
	assert(shape(fridge.get_child(0)) != closed)
	active.update_item_state("fridge", {"active":false})
	assert(shape(fridge.get_child(0)) == closed)
	var dry := shape(sink.get_child(0))
	var clean := shape(stove.get_child(0))
	view.prep = {"ingredients":food,"stage":"清洗中"}
	active.set_kitchen_view(view)
	assert(shape(sink.get_child(0)) != dry and shape(stove.get_child(0)) == clean)
	view.prep.stage = "已清洗"
	active.set_kitchen_view(view)
	assert(shape(sink.get_child(0)) == dry and shape(stove.get_child(0)) != clean)
	view.prep = {}
	view.collab = {"request":{"kind":"deliver","ingredients":food,"note":"PRIVATE_NOTE","id":"PRIVATE_NOTE"}}
	active.set_kitchen_view(view)
	var empty_basket := shape(stove.get_node("Stove/PrepBasket"))
	assert(Food.parts(view).stove.board.is_empty() and not "PRIVATE_NOTE" in str(Food.parts(view)))
	view.collab.request = {}
	view.prep = {"ingredients":food,"delivered":true,"stage":"已取料","washed":[]}
	active.set_kitchen_view(view)
	neighbors.set_kitchen_view(view)
	var basket: Node3D = stove.get_node("Stove/PrepBasket")
	assert(basket.position == Vector3.ZERO and shape(basket) != empty_basket)
	assert(shape(basket) == shape(neighbors.get_node("View_kitchen/Item_stove/Stove/PrepBasket")))
	Fixtures.play_collab(active, neighbors, "deliver")
	assert(basket.position.y > 0)
	await create_timer(.45).timeout
	assert(basket.position == Vector3.ZERO and not basket.has_meta("landing"))
	active.set_kitchen_view(view)
	assert(basket.position == Vector3.ZERO)
	view.collab.request = {"kind":"wash"}
	var rinsing := []
	for i in food.size():
		active.set_kitchen_view(view)
		var parts := Food.parts(view)
		assert(parts.kitchen_sink.foods == food.slice(i) and parts.stove.board == food.slice(0,i))
		assert(shape(sink.get_child(0)) not in rinsing)
		rinsing.append(shape(sink.get_child(0)))
		view.prep.washed.append(food[i])
		view.prep.stage = "部分洗净"
		if i == 0:
			view.collab.request = {}
			active.set_kitchen_view(view)
			assert(shape(sink.get_child(0)) == dry and Food.parts(view).stove.cleaned == [food[0]])
			view.collab.request = {"kind":"wash"}
	view.collab.request = {}
	view.prep.stage = "已清洗"
	active.set_kitchen_view(view)
	assert(shape(sink.get_child(0)) == dry and not sink.get_child(0).has_node("RinseDrops"))
	Fixtures.play_collab(active,neighbors,"wash")
	assert(sink.get_child(0).has_node("RinseDrops"))
	view.prep.side = "辣椒"
	active.set_kitchen_view(view)
	neighbors.set_kitchen_view(view)
	assert(Food.parts(view).stove.board == ["番茄","鸡蛋","米饭"])
	var side: Node3D = stove.get_node("Stove/SidePlate")
	var portion := shape(side)
	Fixtures.play_collab(active,neighbors,"split")
	assert(side.position.y > 0 and portion == shape(neighbors.get_node("View_kitchen/Item_stove/Stove/SidePlate")))
	await create_timer(.45).timeout
	assert(side.position == Vector3.ZERO and not sink.get_child(0).has_node("RinseDrops"))
	view.prep = {}
	view.pot = {"ingredients":["番茄","鸡蛋","米饭"],"side":"辣椒","method":"拌","stage":"烹饪中"}
	active.set_kitchen_view(view)
	assert(portion == shape(stove.get_node("Stove/SidePlate")))
	view.pot.stage = "已关火"
	view.prep = {"ingredients":["蘑菇","草莓"],"stage":"已取料"}
	active.set_kitchen_view(view)
	assert(not stove.get_child(0).has_node("EmissiveMesh"))
	assert(not bounds(stove.get_node("Stove/PrepBasket")).intersects(bounds(stove.get_node("Stove/PotSide"))))
	view.prep.side = "草莓"
	active.set_kitchen_view(view)
	assert(shape(stove.get_node("Stove/SidePlate")) != portion)
	assert(shape(stove.get_node("Stove/PotSide")) == portion)
	assert(not bounds(stove.get_node("Stove/SidePlate")).intersects(bounds(stove.get_node("Stove/PotSide"))))
	view.prep = {}
	view.pot = {"ingredients":food,"method":"拌","stage":"烹饪中"}
	active.set_kitchen_view(view)
	assert(not stove.get_child(0).has_node("SidePlate"))
	assert(not stove.get_child(0).has_node("EmissiveMesh"))
	view.pot.method = "炒"
	active.set_kitchen_view(view)
	assert(stove.get_child(0).has_node("EmissiveMesh"))
	view.pot.stage = "已关火"
	active.set_kitchen_view(view)
	assert(not stove.get_child(0).has_node("EmissiveMesh"))
	view.pot = {}
	view.plates = [example]
	active.set_kitchen_view(view)
	neighbors.set_kitchen_view(view)
	assert(not table.get_child(0).has_node("Plate2"))
	var full := shape(table.get_node("DiningTable/Plate1"))
	assert(full == shape(distant.get_node("DiningTable/Plate1")))
	var methods := []
	for method in ["拌", "煮", "煎", "炒"]:
		example.method = method
		active.set_kitchen_view(view)
		var signature := shape(table.get_node("DiningTable/Plate1"))
		assert(signature not in methods)
		methods.append(signature)
	view.eating = {"id":"simple","ingredients":[],"halves":2}
	active.set_kitchen_view(view)
	assert(shape(table.get_node("DiningTable/Plate1")) != full)
	view.eating = {}
	active.set_kitchen_view(view)
	assert(shape(table.get_node("DiningTable/Plate1")) == full)
	var stable := table.get_child(0)
	view.stored = [example]
	view.recipes = [{"name":"PRIVATE_NOTE"}]
	view.preferences = {"secret":"PRIVATE_NOTE"}
	active.set_kitchen_view(view)
	assert(not "PRIVATE_NOTE" in str(Food.parts(view)))
	assert(stable == table.get_child(0) and closed != shape(fridge.get_child(0)))
	view.plates = [example, {"id":"two", "ingredients":food, "quality":"小失手", "method":"炒", "halves":2}]
	view.plates[0].halves = 1
	active.set_kitchen_view(view)
	neighbors.set_kitchen_view(view)
	assert(full != shape(table.get_node("DiningTable/Plate1")))
	assert(full != shape(table.get_node("DiningTable/Plate2")))
	assert(shape(table.get_node("DiningTable/Plate2")) == shape(distant.get_node("DiningTable/Plate2")))
	assert(active.current_layout == layout and active.get_item_state("dining_table").is_empty())
	assert(active.get_node("Items/Item_dining_table/ClickCollider") == collider)
	var active_shape := shape(table.get_node("DiningTable/Plate1"))
	active.build_from_layout(layout)
	assert(shape(active._item_nodes.dining_table.get_node("MeshPivot/DiningTable/Plate1")) == active_shape)
	view.dining = {"guest_seated":true, "plate":example.duplicate(), "messages":[{"text":"PRIVATE_NOTE"}]}
	active.set_kitchen_view(view)
	neighbors.set_kitchen_view(view)
	var host: Node = active._item_nodes.dining_table.get_node("MeshPivot/DiningTable")
	assert(shape(host.get_node("Plate1")) == active_shape)
	assert(shape(host.get_node("GuestPlate")) == shape(distant.get_node("DiningTable/GuestPlate")))
	assert(not "PRIVATE_NOTE" in str(Food.parts(view)))
	var styles := {}
	for style in ["家常","花环","双拼"]:
		for halves in [1,2]:
			var served := {"id":"PRIVATE_NOTE","name":"PRIVATE_NOTE","ingredients":["米饭","番茄","鸡蛋"],
				"quality":"成功","method":"炒","side":"辣椒","style":style,"halves":halves,"arranged_by":"PRIVATE_NOTE"}
			view.plates[0] = served
			view.dining.plate = served.duplicate()
			active.set_kitchen_view(view)
			neighbors.set_kitchen_view(view)
			host = active._item_nodes.dining_table.get_node("MeshPivot/DiningTable")
			var signature := shape(host.get_node("Plate1"))
			assert(not styles.has(signature))
			styles[signature] = true
			assert(signature == shape(host.get_node("GuestPlate")))
			assert(signature == shape(distant.get_node("DiningTable/GuestPlate")))
			var first := bounds(host.get_node("Plate1"))
			var second := bounds(host.get_node("Plate2"))
			var third := bounds(host.get_node("GuestPlate"))
			assert(not first.intersects(second) and not second.intersects(third) and not first.intersects(third))
			assert(not "PRIVATE_NOTE" in str(Food.parts(view)))
	var guest: Node3D = host.get_node("GuestPlate")
	var rest := guest.transform
	Fixtures.play_collab(active, neighbors, "plate", 2)
	assert(guest.position.y > rest.origin.y and guest.rotation.y != 0)
	assert(not host.get_node("Plate1").has_meta("landing") and not host.get_node("Plate2").has_meta("landing"))
	var other := RoomBuilder.new()
	other.current_layout = main
	var nearby: Node3D = distant.get_node("DiningTable/Plate2")
	var before := nearby.transform
	Fixtures.play_collab(other, neighbors, "plate", 1)
	assert(nearby.position.y > before.origin.y)
	await create_timer(.45).timeout
	assert(guest.transform.is_equal_approx(rest) and nearby.transform.is_equal_approx(before))
	other.free()
	view.dining.plate.style = "PRIVATE_NOTE"
	view.dining.plate.side = "PRIVATE_NOTE"
	view.dining.plate.quality = "PRIVATE_NOTE"
	view.dining.plate.method = "PRIVATE_NOTE"
	assert(not "PRIVATE_NOTE" in str(Food.parts(view)))
	view.dining.plate.packed = true
	active.set_kitchen_view(view)
	assert(not active._item_nodes.dining_table.has_node("MeshPivot/DiningTable/GuestPlate"))
	assert(Food.parts(view).fridge.guest_box)
	active.set_kitchen_view({})
	neighbors.set_kitchen_view({})
	assert(not distant.get_child(0).has_node("Plate1"))
	assert(not active._item_nodes.dining_table.get_node("MeshPivot/DiningTable").has_node("Plate1"))
	assert(neighbors.find_children("*","CollisionObject3D",true,false).is_empty())
	active.free()
	neighbors.free()
	print("KITCHEN_VOXELS_OK")
	quit()
'''


class KitchenVoxelTests(unittest.TestCase):
    def test_kitchen_and_neighbor_meshes(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "room"
            data = folder / "data"
            (data / "rooms").mkdir(parents=True)
            (data / "world_index.json").write_text(json.dumps(world))
            for rid, layout in layouts.items():
                (data / world["rooms"][rid]["layout_file"]).write_text(json.dumps(layout))
            shutil.copytree(ROOT / "scripts/voxel", folder / "scripts/voxel")
            shutil.copytree(ROOT / "shaders", folder / "shaders")
            shutil.copyfile(ROOT / "scripts/character/room_grid_pathfinder.gd", folder / "nav.gd")
            (folder / "project.godot").write_text('config_version=5\n[application]\nconfig/name="KitchenMeshProbe"\n')
            (folder / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "500"]):
                result = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=folder, env={"HOME": tmp, "PATH": os.environ["PATH"]},
                    capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("ERROR:", result.stderr, result.stderr)
            self.assertIn("KITCHEN_VOXELS_OK", result.stdout, result.stdout)


if __name__ == "__main__":
    unittest.main()
