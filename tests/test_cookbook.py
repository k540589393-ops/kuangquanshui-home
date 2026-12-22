"""Isolated Godot kitchen probes using only synthetic orders and tasting records."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_kitchen_core as kitchen_core


class CookbookTests(unittest.TestCase):
    probe = kitchen_core.KitchenTests.probe

    def test_tasted_revisions_are_immutable_and_only_public_relatives_are_visible(self):
        self.probe("""
assert(k.begin("stove",EGGS,"first").ok)
k._state.pot.roll = 1
assert(k.finish("first").ok)
var a = k.snapshot().plates[0].id
use("dining_table",{"op":"eat","id":a},"eat_a")
assert(k.feedback({"id":a,"rating":"喜欢","note":"私下评价","save_as":"秘密原版"}).ok)
var original: Dictionary = k.context().saved_recipes[0]
var parent = original.recipe_id
assert(original.version == 1 and original.parent_id == "" and not original.share)
assert(k.context().recipe_index[0].recipe_id == parent)
assert(not k.feedback({"id":a,"parent_id":parent,"save_as":"同一盘不能改版"}).ok)
var special := {"op":"cook","ingredients":["番茄","鸡蛋","草莓"],"method":"炒","side":"草莓","style":"花环"}
assert(k.begin("stove",special,"second").ok)
k._state.pot.roll = 1
assert(k.finish("second").ok)
var b = k.snapshot().plates[0].id
var revision := {"id":b,"save_as":"花边","parent_id":parent,"note":"私人想法","share":true}
assert(k.context().plates[0].prediction.opinion.is_empty())
assert(not k.feedback(revision).ok)
use("dining_table",{"op":"eat","id":b,"halves":1},"eat_b")
assert(not k.feedback({"id":b,"save_as":"冒写食材","ingredients":["奶酪"]}).ok)
assert(not k.feedback({"id":b,"save_as":"冒写分碟","side":"香蕉"}).ok)
assert(not k.feedback({"id":b,"save_as":"冒写摆法","style":"家常"}).ok)
assert(not k.feedback({"id":b,"save_as":"不存在","parent_id":"missing","rating":"一般"}).ok)
assert(k.context().opinions.size() == 1)
assert(k.feedback(revision).ok and k.feedback(revision).ok)
assert(not k.feedback({"id":b,"save_as":"改个名字再记一次","parent_id":parent}).ok)
var saved: Array = k.context().saved_recipes
assert(saved.size() == 2 and saved[0] == original)
var child = saved[1].recipe_id
assert(child != parent and saved[1].parent_id == parent and saved[1].version == 2)
assert(saved[1].method == "炒" and saved[1].ingredients == ["鸡蛋","番茄"])
assert(saved[1].side == "草莓" and saved[1].style == "花环" and saved[1].note == "私人想法")
assert(not k.feedback({"id":a,"save_as":"倒序","parent_id":child}).ok)
assert(k.feedback({"id":b,"note":"下次少放一点"}).ok)
assert(k.context().saved_recipes[-1].note == "私人想法")
var published := {"recipe_id":child,"version":1,"name":"花边","method":"炒","ingredients":["鸡蛋","番茄"],
		"side":"草莓","style":"花环"}
assert(k.snapshot().recipes == [published])
var exposed := JSON.stringify(k.snapshot())
for secret in [parent,"秘密原版","私下评价","私人想法","下次少放一点"]:
	assert(not exposed.contains(secret))
assert(k.feedback({"recipe_id":parent,"share":true}).ok)
reload_state()
var public_recipes: Array = k.snapshot().recipes
assert(public_recipes.size() == 2 and public_recipes[1].parent_id == parent)
assert(public_recipes[0].version == 1 and public_recipes[1].version == 2)
assert(not JSON.stringify(public_recipes).contains("私"))
public_recipes[0].ingredients.clear()
assert(k.context().saved_recipes[0].ingredients == ["鸡蛋","番茄"])
assert(not k.feedback({"id":b,"recipe_id":parent,"share":false}).ok)
assert(k.feedback({"recipe_id":parent,"share":false}).ok)
assert(k.snapshot().recipes == [published])
assert(k.feedback({"recipe_id":child,"share":false}).ok)
assert(k.feedback(revision).ok)
reload_state()
assert(k.snapshot().recipes.is_empty() and k.context().saved_recipes.size() == 2)
assert(k.context().saved_recipes[-1].parent_id == parent)
""")

    def test_failed_attempt_can_have_a_private_note_but_cannot_be_tasted(self):
        self.probe("""
assert(k.begin("stove",EGGS,"try").ok)
k._state.pot.roll = 100
k.interrupt("try")
assert(k.context().trials.is_empty())
use("stove",{"op":"resume"},"resume")
var history: Array = k.context().trials
assert(history.size() == 1 and history[0].quality == "失败" and history[0].reason == "炒糊了")
assert(history[0].xp_gain == 4 and history[0].ingredients == ["鸡蛋","番茄"])
var t = history[0].trial_id
assert(k.context().feedback_candidates.is_empty())
assert(not k.feedback({"id":t,"save_as":"失败版"}).ok)
assert(not k.feedback({"trial_id":t,"note":"尝过","rating":"喜欢"}).ok)
assert(not k.feedback({"trial_id":t,"note":"发布","share":true}).ok)
assert(not k.feedback({"trial_id":"not_here","note":"填错了"}).ok)
assert(not k.feedback({"trial_id":t,"note":"x".repeat(97)}).ok)
assert(k.feedback({"trial_id":t,"note":"私记火太大"}).ok)
reload_state()
assert(k.context().trials[0].note == "私记火太大")
assert(k.context().opinions.is_empty() and k.context().saved_recipes.is_empty())
assert(not JSON.stringify(k.snapshot()).contains("私记") and not k.snapshot().has("trials"))
assert(not JSON.stringify(k.snapshot()).contains(t))
assert(k.begin("stove",EGGS,"retry").ok)
k._state.pot.roll = 10
assert(k.finish("retry").ok)
assert(k.context().trials.size() == 2 and k.context().trials[1].trial_id != t)
assert(not k.feedback({"id":k.snapshot().plates[0].id,"rating":"喜欢"}).ok)
assert(k.feedback({"trial_id":t,"note":""}).ok)
reload_state()
assert(not k.context().trials[0].has("note"))
""")

    def test_legacy_parent_and_sibling_versions_survive_history_rotation(self):
        self.probe("""
var old := k._new_state({})
old.recipes = [{"id":"before","name":"旧方","ingredients":["鸡蛋"],"method":"煎","share":false,"note":"旧私记"}]
write_fixture(old)
var original := FileAccess.get_sha256(PATH)
reload_state()
var parent = k.context().recipe_index[0].recipe_id
assert(not parent.is_empty() and k.context().saved_recipes == old.recipes)
assert(FileAccess.get_sha256(PATH) == original)
for i in 2:
	var spec := {"op":"cook","ingredients":["鸡蛋","草莓"],"method":"煎","style":["花环","双拼"][i]}
	assert(k.begin("stove",spec,"cook%d" % i).ok)
	k._state.pot.roll = 1
	assert(k.finish("cook%d" % i).ok)
	var id = k.snapshot().plates[0].id
	use("dining_table",{"op":"eat","id":id},"bite%d" % i)
	assert(k.feedback({"id":id,"save_as":"甜煎蛋","parent_id":parent,"share":true}).ok)
assert(k.snapshot().recipes[0].version == 1 and k.snapshot().recipes[1].version == 1)
assert(k.context().saved_recipes[1].version == 2 and k.context().saved_recipes[2].version == 3)
assert(k.feedback({"recipe_id":parent,"share":true}).ok)
var ids: Array = k.context().recipe_index
assert(k.snapshot().recipes[1].version == 2 and k.snapshot().recipes[2].version == 3)
assert(not JSON.stringify(k.snapshot()).contains("旧私记"))
var ledger := k._state.duplicate(true)
ledger.tasted.clear()
write_fixture(ledger)
reload_state()
assert(k.context().recipe_index == ids)
assert(k.feedback({"recipe_id":ids[1].recipe_id,"share":false}).ok)
assert(k.snapshot().recipes[1].version == 2 and k.snapshot().recipes[1].recipe_id == ids[2].recipe_id)
assert(k.feedback({"id":"before","share":false}).ok)
assert(k.snapshot().recipes[0].version == 1 and not k.snapshot().recipes[0].has("parent_id"))
assert(k.feedback({"recipe_id":ids[1].recipe_id,"share":true}).ok)
assert(k.snapshot().recipes.size() == 2)
assert(not k.feedback({"id":ids[1].id,"rating":"喜欢"}).ok)
""")

    def test_same_flavor_keeps_preference_but_never_copies_another_plates_notes(self):
        self.probe("""
assert(k.begin("stove",EGGS,"a").ok)
k._state.pot.roll = 1
assert(k.finish("a").ok)
var first = k.snapshot().plates[0].id
use("dining_table",{"op":"eat","id":first},"eat_a")
assert(k.feedback({"id":first,"note":"仅第一盘","rating":"喜欢"}).ok)
assert(k.feedback({"id":first,"save_as":"初稿"}).ok)
var parent = k.context().saved_recipes[0].recipe_id
assert(k.context().saved_recipes[0].note == "仅第一盘")
reload_state()
assert(k.begin("stove",EGGS,"b").ok)
k._state.pot.roll = 1
assert(k.finish("b").ok)
assert(k.context().plates[0].prediction.opinion.rating == "喜欢")
var next_id = k.snapshot().plates[0].id
use("dining_table",{"op":"eat","id":next_id},"eat_b")
assert(k.feedback({"id":next_id,"save_as":"再试","parent_id":parent,"rating":"一般"}).ok)
assert(k.context().saved_recipes[0].note == "仅第一盘")
assert(not k.context().saved_recipes[1].has("note"))
assert(k.context().opinions[0].rating == "一般" and k.context().opinions[0].note == "仅第一盘")
""")

    def test_invalid_ledger_and_ambiguous_feedback_are_rejected(self):
        self.probe("""
assert(k.begin("stove",EGGS,"first").ok)
k._state.pot.roll = 1
assert(k.finish("first").ok)
var id = k.snapshot().plates[0].id
use("dining_table",{"op":"eat","id":id},"eat")
assert(k.feedback({"id":id,"save_as":"初版"}).ok)
var rid = k.context().saved_recipes[0].recipe_id
var tid = k.context().trials[0].trial_id
var digest := FileAccess.get_sha256(PATH)
for bad in [null, false, 1, 1.2, [], {}]:
	assert(not k.feedback({"trial_id":tid,"note":bad}).ok)
	assert(not k.feedback({"recipe_id":bad,"share":false}).ok)
	assert(not k.feedback({"recipe_id":rid,"id":bad,"share":false}).ok)
	assert(not k.feedback({"id":id,"save_as":"无效","parent_id":bad}).ok)
assert(not k.feedback({"recipe_id":rid,"share":true,"note":"夹带"}).ok)
assert(not k.feedback({"recipe_id":rid,"share":1}).ok)
assert(not k.feedback({"trial_id":tid,"recipe_id":rid,"share":true}).ok)
assert(not k.feedback({"id":id,"parent_id":rid,"share":true}).ok)
assert(not k.feedback({"id":id,"note":"a".repeat(97)}).ok)
assert(FileAccess.get_sha256(PATH) == digest)
for bad in [{"version":2},{"version":true},{"parent_id":"missing"},{"parent_id":rid},{"share":1},
		{"ingredients":["鸡蛋","鸡蛋"]},{"side":"鸡蛋"},{"style":"未知"},{"method":"捏造"}]:
	var state := k._state.duplicate(true)
	state.recipes[0].merge(bad, true)
	assert(not k._valid(state))
var repeated := k._state.duplicate(true)
repeated.recipes.append(repeated.recipes[0])
assert(not k._valid(repeated))
repeated = k._state.duplicate(true)
repeated.trials.append(repeated.trials[0])
assert(not k._valid(repeated))
assert(k._valid(k._state))
""")


if __name__ == "__main__":
    unittest.main()
