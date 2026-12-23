"""Exercise the cooking ledger in a fresh data directory with no scene or bridge."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


CORE = Path(__file__).resolve().parents[1] / "scripts" / "integrations" / "kitchen.gd"

PROBE = r'''extends SceneTree
const Kitchen := preload("res://kitchen.gd")
const PATH := "res://data/.kitchen/state.json"
const EGGS := {"op":"cook","ingredients":["番茄","鸡蛋"],"method":"炒"}
var k := Kitchen.new()

func _initialize():
	run()
	print("KITCHEN_PROBE_PASSED")
	quit()

func use(kind: String, spec: Dictionary, did: String) -> Dictionary:
	assert(k.check(kind, spec, did).ok)
	assert(k.begin(kind, spec, did).ok)
	var result := k.finish(did)
	assert(result.ok)
	return result

func prep_order(action: String, fields := {}) -> Dictionary:
	var order := {"op":"prep","action":action,"rev":k.snapshot().collab.rev}
	order.merge(fields)
	return order

func ask(kind: String, fields := {}) -> String:
	var order := prep_order("ask",{"kind":kind})
	order.merge(fields)
	var result := k.prep_action("resident",order)
	assert(result.ok,str(result,order))
	return k.snapshot().collab.request.id

func reload_state():
	k = Kitchen.new()
	k.setup(PATH, {"seed":"replace-me", "preferences":{"甜":-2}})
	assert(k.snapshot().available)

func write_fixture(state: Dictionary):
	# Use the same JSON number canonicalization as the original kitchen ledger.
	var doc: Dictionary = JSON.parse_string(JSON.stringify(state))
	doc["_checksum"] = JSON.stringify(doc).sha256_text()
	var file := FileAccess.open(PATH, FileAccess.WRITE)
	file.store_string(JSON.stringify(doc))
	file.close()

func run():
	k.setup(PATH)
CASE
'''


class KitchenTests(unittest.TestCase):
    def probe(self, code, init=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "data").mkdir()
            if init:
                init(root)
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="KitchenProbe"\n')
            shutil.copyfile(CORE, root / CORE.name)
            integrations = root / "scripts" / "integrations"
            integrations.mkdir(parents=True)
            for script in ("kitchen_extras.gd", "pantry.gd", "tableware.gd", "meal_receipt.gd", "dining.gd", "shared_prep.gd", "cookbook.gd"):
                shutil.copyfile(CORE.with_name(script), integrations / script)
            probe = PROBE.replace("CASE", "\n".join("\t" + line for line in code.strip().splitlines()))
            (root / "probe.gd").write_text(probe)
            run = subprocess.run(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", str(root),
                 "--script", "probe.gd", "--quit-after", "2"], cwd=root, capture_output=True,
                timeout=15, text=True, env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]})
            log = run.stdout + run.stderr
            self.assertEqual(run.returncode, 0, log)
            self.assertNotIn("ERROR:", log, log)
            self.assertIn("KITCHEN_PROBE_PASSED", log, log)

    def test_restore_same_table_without_replaying_meal_or_seating_guest(self):
        self.probe("""
use("dining_table",{},"simple")
assert(k.snapshot().dining.resident_seated)
var prior:=FileAccess.get_sha256(PATH)
k=Kitchen.new()
k.setup(PATH,{},true)
assert(k.snapshot().dining.resident_seated and FileAccess.get_sha256(PATH)==prior)
assert(not k.check("dining_table",{},"simple").ok)
assert(k.dining_action("guest",{"op":"dining","action":"sit","rev":k.snapshot().dining.rev}).ok)
k=Kitchen.new()
k.setup(PATH,{},true)
assert(k.snapshot().dining.resident_seated and not k.snapshot().dining.guest_seated)
reload_state()
assert(not k.snapshot().dining.resident_seated)
""")

    def test_partial_pour_and_cut_replay(self):
        self.probe("""
var water={"op":"pour_water","cup":"measure","basin":"mix","amount":3,"revision":0}
assert(k.begin("kitchen_sink",water,"stop").ok)
k.interrupt("stop")
assert(k.context().extras.pours.is_empty())
use("kitchen_sink",water,"part1")
reload_state()
var x=k.context().extras
assert(x.cup.amount==5 and x.basin.amount==3 and x.pours.size()==1)
assert(not k.check("kitchen_sink",water,"replay").ok)
water.revision=1
water.amount=6
assert(not k.check("kitchen_sink",water,"bad").ok)
water.amount=2
use("kitchen_sink",water,"part2")
assert(k.context().extras.pours[1].before==k.context().extras.pours[0].after)
use("fridge",{"op":"take_loaf","revision":2},"loaf")
var whole=k.snapshot().plates[0].id
var cut={"op":"halve_loaf","id":whole,"revision":3}
assert(k.begin("dining_table",cut,"cancel").ok)
k.interrupt("cancel")
assert(k.snapshot().plates[0].id==whole)
use("dining_table",cut,"cut")
reload_state()
var plates=k.snapshot().plates
assert(plates.size()==2 and plates[0].id!=plates[1].id)
for plate in plates:
	assert(plate.id!=whole and plate.halves==1 and plate.loaf==whole)
cut.revision=4
assert(not k.check("dining_table",cut,"again").ok)
assert(not Kitchen.Extras.confirm({},k._state))
k._awaiting_receipt=true
assert(k.snapshot().pending_readback and not k.check("dining_table",cut,"again").ok)
assert(k.context().plates==plates and not k._awaiting_receipt)
assert(k.context().extras.cuts.size()==1 and not k.check("dining_table",cut,"again").ok)
assert(not k.snapshot().has("extras"))
""")

    def test_dish_carries_vessel_through_guest_handoff(self):
        self.probe("""
var f := {"role":"test"}
var o := {"op":"make_bowl","ware_rev":0,"name":"不公开","pattern":"双线","form":"浅盘","color":"#ffffff","rim":"#00cc66"}
assert(not k.cupboard(f,o.merged({"color":"#fa0"},true),"invalid",true))
assert(k.cupboard(f,o,"ceramic",true))
assert(not k.cupboard(f,o,"ceramic",true))
var bowl: String=k.context().tableware.pieces.keys()[0]
assert(k.supply({"op":"meal"}).ok)
var dish: String=k.snapshot().stored[0].id
use("fridge",{"op":"serve","id":dish},"first")
var place := {"op":"arrange","style":"花环","id":dish,"bowl":bowl,"ware_rev":1,"share":true}
assert(k.begin("dining_table",place,"pause").ok)
k.interrupt("pause")
assert(k.context().tableware.pieces[bowl].at=="@hand")
use("dining_table",place,"second")
assert(not k.check("dining_table",place,"third").ok)
assert(not k.snapshot().plates[0].vessel.has("name"))
for action in ["offer","take","sit","bite","pack","return","offer","take","unpack","sit","bite","wash"]:
	var order := {"op":"dining","action":action,"rev":k.snapshot().dining.rev}
	if action not in ["wash","sit"]: order.id=dish
	var author := "resident" if action=="offer" else "guest"
	var result: Dictionary=k.dining_action(author,order)
	assert(result.ok,str(action,result))
	var snapshot: Dictionary=k.snapshot()
	if action=="return":
		assert(snapshot.stored[0].halves==1 and snapshot.stored[0].vessel.form=="浅盘")
		reload_state()
	elif action=="take":
		assert(snapshot.dining.plate.vessel.pattern=="双线" and snapshot.plates.is_empty())
	elif snapshot.dining.dirty:
		reload_state()
		assert(k.snapshot().dining.used_bowl.form=="浅盘")
		assert(k.context().tableware.pieces[bowl].at=="@guest" and k.context().tableware.rev==3)
		assert(not k.check("kitchen_sink",{"op":"wash_bowl","ware_rev":3,"bowl":bowl},"again").ok)
assert(k.context().tableware.pieces[bowl].at=="@hand" and k.context().tableware.rev==4)
assert(not k.snapshot().dining.has("used_bowl") and k.snapshot().stored.is_empty())
""")

    def test_catalogue_and_thresholds(self):
        self.probe("""
assert(k.snapshot().stock.size() == 12)
var seen := {}
for bits in range(1, 4096):
	var items := []
	for i in 12:
		if bits & (1 << i):
			items.append(Kitchen.INGREDIENTS[i])
	if items.size() > 4:
		continue
	for method in Kitchen.METHODS:
		var plan := {"op":"cook","ingredients":items,"method":method}
		assert(k.check("stove",plan,"preview").ok)
		seen[k._key(plan)] = true
assert(seen.size() == 3172 and k.snapshot().xp == 0)
for i in 10:
	assert(k._level(Kitchen.LEVELS[i]) == i+1)
	if i > 0:
		assert(k._level(Kitchen.LEVELS[i]-1) == i)
var pan := EGGS.duplicate(true)
pan.roll = 85
assert(k._resolve(pan,1) == {"quality":"失败","reason":"炒糊了","chance":62})
assert(k._resolve(pan,5).quality == "小失手" and k._resolve(pan,5).chance == 78)
assert(k._resolve(pan,10).quality == "成功" and k._resolve(pan,10).chance == 96)
pan.ingredients = ["鸡蛋","米饭","辣椒","草莓"]
assert(k._resolve(pan,1).chance == 50 and k._resolve(pan,10).chance == 86)
for roll in [15,16,62,63,81,82]:
	pan = EGGS.duplicate(true)
	pan.roll = roll
	assert(k._resolve(pan,1).quality == {15:"出色",16:"成功",62:"成功",63:"小失手",81:"小失手",82:"失败"}[roll])
""")

    def test_owner_cannot_manufacture_meals_or_experience(self):
        self.probe("""
var original := k.snapshot()
for bad in [{"op":"eat"},{"op":"cook"},{"op":"feedback"},{"op":"supply","items":{"积分":4}},
	{"op":"supply","items":{"鸡蛋":true}},{"op":"supply","items":{"米饭":1,"番茄":0.5}},
	{"op":"supply","items":{"米饭":98}},{"op":"suggest","method":"煮","ingredients":["米饭","米饭"]}]:
	assert(not k.supply(bad).ok)
assert(k.snapshot() == original)
assert(k.supply({"op":"suggest","method":"煮","ingredients":["草莓","豆腐"]}).ok)
assert(k.snapshot().suggestion.ingredients == ["豆腐","草莓"])
assert(k.supply({"op":"supply","items":{"鸡蛋":3}}).ok)
assert(k.snapshot().stock["鸡蛋"] == 5)
assert(k.supply({"op":"meal"}).ok)
var meal: Dictionary = k.snapshot().stored[0]
assert(k.snapshot().plates.is_empty() and k.snapshot().xp == 0)
assert(not k.check("dining_table",{"op":"eat","id":meal.id},"early").ok)
use("fridge", {"op":"serve","id":meal.id}, "plate")
assert(use("dining_table",{"op":"eat","id":meal.id},"eat").satiety == 40)
assert(k.context().feedback_candidates.is_empty())
assert(not k.feedback({"id":meal.id,"rating":"喜欢","share":true}).ok)
assert(use("dining_table",{},"simple").satiety == 40)
assert(not k.check("dining_table",{},"simple").ok)
assert(not k.finish("simple").ok)
assert(k.snapshot().xp == 0)
""")

    def test_prep_return_interrupt_and_resumption(self):
        self.probe("""
var take := {"op":"take","ingredients":["番茄","鸡蛋"],"servings":2.0}
assert(k.begin("fridge",take,"pre").ok)
k.interrupt("pre")
assert(k.snapshot().stock["鸡蛋"] == 2 and k.snapshot().prep.is_empty())
use("fridge",take,"pick")
assert(k.snapshot().stock["番茄"] == 0 and k.snapshot().prep.stage == "已取料")
assert(not k.supply({"op":"supply","items":{"番茄":99}}).ok)
assert(k.begin("kitchen_sink",{"op":"wash"},"wash").ok)
assert(k.snapshot().prep.stage == "清洗中")
assert(k.finish("wash").ok)
assert(k.snapshot().prep.stage == "已清洗" and k.snapshot().stock["番茄"] == 0)
reload_state()
use("kitchen_sink",{"op":"return"},"putback")
assert(k.snapshot().stock["番茄"] == 2 and k.snapshot().prep.is_empty())
take.op = "wash"
use("kitchen_sink",take,"prep")
assert(not k.check("stove",{"op":"cook","ingredients":["辣椒"],"method":"炒"},"other").ok)
assert(k.begin("stove",{"op":"cook","method":"炒"},"cook").ok)
assert(k.snapshot().pot.stage == "烹饪中" and not k.snapshot().pot.has("roll"))
assert(k.snapshot().prep.is_empty())
var roll := int(k._state.pot.roll)
assert(not k.finish("other").ok)
k.interrupt("cook")
assert(k.snapshot().pot.stage == "已关火" and k.snapshot().xp == 0)
reload_state()
assert(k._state.pot.roll == roll and k._state.pot.servings == 2)
assert(not k.check("stove",EGGS,"cook").ok)
assert(k.begin("stove",{"op":"resume"},"resume1").ok)
reload_state()
assert(k.snapshot().pot.stage == "已关火" and k._state.pot.roll == roll)
k.begin("stove",{"op":"resume"},"resume2")
k._state.pot.roll = 85
assert(k.finish("resume2").ok)
assert(k.snapshot().last.quality == "失败" and k.snapshot().plates.is_empty())
assert(k.snapshot().xp == 4 and k.snapshot().stock["番茄"] == 0)
assert(not k.finish("resume2").ok and not k.check("stove",EGGS,"again").ok)
assert(k.begin("stove",{"op":"cook","ingredients":["米饭"],"method":"拌"},"start").ok)
k.interrupt("start")
use("stove",{"op":"discard"},"discard")
assert(k.snapshot().pot.is_empty() and k.snapshot().xp == 4 and k.snapshot().stock["米饭"] == 1)
""")

    def test_shared_delivery_requires_consent_and_expires_without_debit(self):
        self.probe("""
var basket := {"kind":"deliver","ingredients":["草莓","鸡蛋"],"servings":2,"minutes":1}
var original := k.snapshot()
var order := prep_order("ask",basket)
assert(not k.supply(order).ok and not k.prep_action("unknown",order).ok)
assert(not k.prep_action("resident",prep_order("ask",{"kind":"deliver","ingredients":["鸡蛋","鸡蛋"]})).ok)
assert(not k.prep_action("resident",prep_order("ask",{"kind":"deliver","ingredients":["鸡蛋"],"servings":3})).ok)
assert(k.snapshot() == original)
assert(k.prep_action("resident",order).ok)
var request: Dictionary = k.snapshot().collab.request
assert(request.ingredients == ["鸡蛋","草莓"] and request.servings == 2)
assert(k.snapshot().stock == original.stock and k.snapshot().prep.is_empty())
var help := prep_order("help",{"id":request.id})
assert(not k.prep_action("resident",help).ok)
assert(not k.supply(prep_order("cancel",{"id":request.id})).ok)
assert(not k.supply(prep_order("help",{"id":request.id,"value":"鸡蛋"})).ok)
assert(not k.supply(prep_order("help",{"id":request.id,"servings":1})).ok)
assert(k.prep_action("resident",prep_order("cancel",{"id":request.id})).ok)
assert(not k.supply(help).ok and k.snapshot().collab.last.action == "cancel")
var second := ask("deliver",basket)
assert(second != request.id and not k.supply(prep_order("help",{"id":request.id})).ok)
var stale := prep_order("help",{"id":second})
# An elapsed deadline in an isolated fixture avoids changing the system clock.
var expired := k._state.duplicate(true)
expired.collab.request.until = 1
write_fixture(expired)
var digest := FileAccess.get_sha256(PATH)
reload_state()
assert(k.snapshot().collab.request.is_empty() and k.snapshot().collab.last.action == "expired")
assert(not k.supply(stale).ok and FileAccess.get_sha256(PATH) == digest)
assert(k.snapshot().stock == original.stock and k.snapshot().prep.is_empty())
var third := ask("deliver",basket)
var old_revision := prep_order("help",{"id":third})
assert(k.supply({"op":"supply","items":{"鸡蛋":1}}).ok)
assert(k.supply(old_revision).error == "stale_revision")
var retry := prep_order("help",{"id":third})
assert(k.supply(retry).ok and not k.supply(retry).ok)
reload_state()
assert(k.snapshot().stock["鸡蛋"] == 1 and k.snapshot().stock["草莓"] == 0)
assert(k.snapshot().prep.servings == 2 and k.snapshot().prep.delivered and k.snapshot().xp == 0)
""")

    def test_partial_wash_can_stop_and_resident_can_finish_without_a_second_debit(self):
        self.probe("""
var basket := {"ingredients":["米饭","鸡蛋","番茄"],"servings":2}
var delivery := ask("deliver",basket)
assert(k.supply(prep_order("help",{"id":delivery})).ok)
var held: Dictionary = k.snapshot().stock
var wash := ask("wash")
var first := prep_order("help",{"id":wash,"value":"番茄"})
assert(k.supply(first).ok and not k.supply(first).ok)
assert(not k.supply(prep_order("help",{"id":wash,"value":"番茄"})).ok)
assert(not k.supply(prep_order("help",{"id":wash,"value":"草莓"})).ok)
reload_state()
assert(k.snapshot().prep.washed == ["番茄"] and k.snapshot().collab.request.options == ["米饭","鸡蛋"])
assert(k.supply(prep_order("decline",{"id":wash})).ok)
assert(k.snapshot().collab.last.action == "decline" and k.snapshot().prep.washed == ["番茄"])
var next := ask("wash")
assert(k.snapshot().collab.request.options == ["米饭","鸡蛋"])
var second := prep_order("help",{"id":next,"value":"米饭"})
assert(k.begin("kitchen_sink",{"op":"wash"},"wash-before-interrupt").ok)
assert(k.supply(second).error == "kitchen_busy")
k.interrupt("wash-before-interrupt")
assert(k.snapshot().prep.washed == ["番茄"] and k.snapshot().stock == held)
assert(k.supply(second).ok)
var late := prep_order("help",{"id":next,"value":"鸡蛋"})
use("kitchen_sink",{"op":"wash"},"finish-without-waiting")
reload_state()
assert(k.snapshot().collab.request.is_empty() and k.snapshot().collab.last.action == "closed")
assert(not k.supply(late).ok)
assert(k.snapshot().prep.stage == "已清洗" and k.snapshot().prep.washed == basket.ingredients)
assert(k.snapshot().stock == held and k.snapshot().xp == 0)
""")

    def test_split_retains_reserved_lots_on_return_and_interrupted_cook(self):
        self.probe("""
# Start with one original and one contributed unit per ingredient.
assert(k.begin("stove",EGGS,"first").ok)
k._state.pot.roll = 1
assert(k.finish("first").ok)
use("fridge",{"op":"discard_dish","id":k.snapshot().plates[0].id},"clear")
assert(k.supply({"op":"supply","items":{"鸡蛋":1,"番茄":1}}).ok)
var amounts: Dictionary = k.snapshot().stock
var lots: Dictionary = k._state.lots.duplicate(true)
var xp: int = k.snapshot().xp
for step in ["return","cook"]:
	var delivery := ask("deliver",{"ingredients":["鸡蛋","番茄"],"servings":2})
	assert(k.supply(prep_order("help",{"id":delivery})).ok)
	var split := ask("split",{"options":["番茄"]})
	assert(not k.supply(prep_order("help",{"id":split,"value":"鸡蛋"})).ok)
	assert(k.supply(prep_order("help",{"id":split,"value":"番茄"})).ok)
	reload_state()
	assert(k.snapshot().prep.side == "番茄" and k.snapshot().prep.split_by == "guest")
	assert(k.snapshot().stock["番茄"] == 0 and k.snapshot().stock["鸡蛋"] == 0)
	assert(not k.supply({"op":"supply","items":{"番茄":98}}).ok)
	assert(k.snapshot().xp == xp)
	if step == "return":
		use("kitchen_sink",{"op":"return"},"return-side")
		reload_state()
		assert(k.snapshot().prep.is_empty() and k.snapshot().stock == amounts and k._state.lots == lots)
		assert(not k.finish("return-side").ok)
use("kitchen_sink",{"op":"wash"},"wash-after-split")
assert(k.snapshot().prep.side == "番茄")
assert(k.begin("stove",{"op":"cook","method":"煮","style":"双拼"},"with-side").ok)
var batch: String = k._state.pot.batch
k._state.pot.roll = 1
k.interrupt("with-side")
# Persist a known successful roll in this isolated fixture.
write_fixture(k._state)
reload_state()
assert(k.snapshot().pot.ingredients == ["鸡蛋"] and k.snapshot().pot.side == "番茄")
assert(k.snapshot().pot.style == "双拼" and k._state.pot.batch == batch)
for food in ["鸡蛋","番茄"]:
	assert(k._state.pot.lots[food] == lots[food] and k.snapshot().stock[food] == 0)
assert(k.snapshot().xp == xp and k.snapshot().prep.is_empty())
use("stove",{"op":"resume"},"finish-side")
reload_state()
assert(k.snapshot().pot.is_empty() and k.snapshot().plates.size() == 2)
assert(not k.finish("finish-side").ok)
for dish in k.snapshot().plates:
	assert(dish.batch == batch and dish.ingredients == ["鸡蛋"] and dish.side == "番茄")
	assert(dish.style == "双拼" and dish.halves == 2)
assert(k.snapshot().stock["番茄"] == 0 and k.snapshot().stock["鸡蛋"] == 0)
""")

    def test_styling_needs_permission_or_own_unpacked_plate_and_adds_no_xp(self):
        self.probe("""
var two := EGGS.duplicate(true)
two.servings = 2
assert(k.begin("stove",two,"two").ok)
k._state.pot.roll = 1
assert(k.finish("two").ok)
var initial := k.snapshot()
var target: String = initial.plates[0].id
var other: String = initial.plates[1].id
assert(not k.supply(prep_order("arrange",{"id":target,"value":"花环"})).ok)
assert(not k.supply({"op":"arrange","id":target,"style":"花环"}).ok)
assert(k.snapshot() == initial)
var request := ask("plate",{"dish":target,"options":["花环"]})
assert(not k.supply(prep_order("help",{"id":target,"value":"花环"})).ok)
assert(not k.supply(prep_order("help",{"id":request,"value":"双拼"})).ok)
assert(not k.supply(prep_order("help",{"id":request,"value":"花环","dish":other})).ok)
var invited := prep_order("help",{"id":request,"value":"花环"})
assert(k.supply(invited).ok and not k.supply(invited).ok)
assert(k.snapshot().plates[0].style == "花环" and k.snapshot().plates[1] == initial.plates[1])
assert(not k.supply(prep_order("arrange",{"id":target,"value":"双拼"})).ok)
use("dining_table",{"op":"arrange","id":target,"style":"家常"},"her-choice")
assert(k.snapshot().plates[0].style == "家常")
var replaced := ask("plate",{"dish":target})
assert(k.dining_action("resident",{"op":"dining","action":"offer","id":target,"rev":k.snapshot().dining.rev}).ok)
assert(k.snapshot().collab.request.is_empty())
assert(not k.supply(prep_order("help",{"id":replaced,"value":"花环"})).ok)
assert(k.supply({"op":"dining","action":"take","id":target,"rev":k.snapshot().dining.rev}).ok)
assert(not k.supply(prep_order("arrange",{"id":other,"value":"花环"})).ok)
var packed := prep_order("arrange",{"id":target,"value":"双拼"})
assert(k.supply({"op":"dining","action":"pack","id":target,"rev":k.snapshot().dining.rev}).ok)
assert(not k.supply(packed).ok and not k.supply(prep_order("arrange",{"id":target,"value":"双拼"})).ok)
assert(k.supply({"op":"dining","action":"unpack","id":target,"rev":k.snapshot().dining.rev}).ok)
var own := prep_order("arrange",{"id":target,"value":"双拼"})
assert(k.supply(own).ok and not k.supply(own).ok)
reload_state()
var final := k.snapshot()
assert(final.plates == [initial.plates[1]] and final.dining.plate.id == target)
assert(final.dining.plate.style == "双拼" and final.dining.plate.halves == 2)
assert(final.xp == initial.xp and final.stock == initial.stock and final.last == initial.last)
""")

    def test_servings_leftovers_feedback_and_recipe_privacy(self):
        self.probe("""
var two := EGGS.duplicate(true)
two.servings = 2
assert(k.begin("stove",two,"cook").ok)
k._state.pot.roll = 1
assert(k.finish("cook").ok)
var view := k.snapshot()
assert(view.level == 1 and view.xp == 14 and view.plates.size() == 2)
assert(view.plates[0].id != view.plates[1].id)
var plate = view.plates[0].id
for bad in [null, false, 1, 1.2, [], {}]:
	assert(not k.check("dining_table",{"op":"eat","id":bad},"bad").ok)
	assert(not k.feedback({"id":bad,"share":false}).ok)
	assert(not k.check("stove",{"op":"cook","ingredients":[bad],"method":"煮"},"bad").ok)
var review := {"id":plate,"rating":"喜欢","note":"私密试吃心得","save_as":"我的第一盘"}
assert(not k.feedback(review).ok)
assert(not k.check("stove",{"op":"cook","ingredients":["辣椒"],"method":"拌"},"too_many").ok)
var half := {"op":"eat","id":plate,"halves":1}
assert(k.begin("dining_table",half,"bite").ok)
k.interrupt("bite")
assert(k.snapshot().plates[0].halves == 2 and k.context().feedback_candidates.is_empty())
assert(use("dining_table",half,"eat").satiety == 20)
assert(k.context().feedback_candidates[0].id == plate)
assert(k.feedback(review).ok and k.feedback(review).ok)
assert(k.context().saved_recipes.size() == 1 and k.snapshot().recipes.is_empty())
assert(k.feedback({"id":plate,"note":"另一条私人记录"}).ok)
assert(k.context().saved_recipes[0].note == "私密试吃心得")
assert(not k.snapshot().has("preferences") and not JSON.stringify(k.snapshot()).contains("私密"))
assert(k.feedback({"id":plate,"share":true}).ok)
assert(k.snapshot().recipes[0].name == "我的第一盘" and not JSON.stringify(k.snapshot()).contains("私密"))
assert(k.feedback({"id":plate,"share":false}).ok)
assert(k.snapshot().recipes.is_empty())
use("fridge",{"op":"store","id":plate},"store")
reload_state()
assert(k.snapshot().stored[0].halves == 1 and k.snapshot().plates.size() == 1)
assert(k.snapshot().stored[0].halves is int and k.snapshot().stock["鸡蛋"] is int)
assert(k.snapshot().xp is int and k.context().preferences["甜"] is int)
assert(not k.begin("dining_table",half,"eat").ok)
use("fridge",{"op":"serve","id":plate},"serve")
assert(use("dining_table",{"op":"eat","id":plate},"finish").satiety == 20)
assert(not k.begin("dining_table",half,"dup").ok)
assert(k.snapshot().plates.size() == 1 and k.snapshot().xp == 14)
assert(k.supply({"op":"supply","items":{"番茄":1,"鸡蛋":1}}).ok)
assert(k.begin("stove",{"op":"cook","method":"炒","ingredients":["鸡蛋","番茄"]},"cook2").ok)
k._state.pot.roll = 20
assert(k.finish("cook2").ok and k.snapshot().xp == 24)
assert(k.context().plates[-1].prediction.opinion.rating == "喜欢")
""")

    def test_shopping_requires_shared_dish_and_consumes_one_paper_once(self):
        self.probe("""
var two := EGGS.duplicate(true)
two.servings=2
assert(k.begin("stove",two,"prepare").ok)
k._state.pot.roll=1
assert(k.finish("prepare").ok)
var id=k.snapshot().plates[0].id
use("dining_table",{"op":"eat","id":id,"halves":1},"bite")
assert(k.feedback({"id":id,"save_as":"my recipe","note":"PRIVATE"}).ok)
var recipe=k.context().recipe_index[0].recipe_id
var order={"op":"list_missing","recipe_id":recipe,"missing":["鸡蛋","番茄"],"share":true}
assert(not k.shopping(order,"request",true))
assert(k.feedback({"recipe_id":recipe,"share":true}).ok)
var xp=k.snapshot().xp
assert(k.shopping(order,"request",false))
assert(not k.context().has("shopping"))
assert(k.shopping(order,"request",true))
var token=k.context().shopping.token
var cancel={"op":"cancel_list","recipe_id":recipe,"token":token}
assert(not k.shopping(cancel,"request",true))
assert(k.shopping(cancel,"cancel",true))
assert(not k.shopping(order,"request",true))
assert(k.shopping(order,"again",true))
assert(not k.shopping(cancel,"cancel2",true))
assert(not k.supply({"op":"supply","items":{"鸡蛋":1,"番茄":1},"shopping_token":token}).ok)
assert(k.supply({"op":"supply","items":{"番茄":1}}).ok)
reload_state()
var paper=k.context().shopping
assert(paper.missing==["鸡蛋"])
assert(not JSON.stringify(k.snapshot()).contains("PRIVATE"))
var supply={"op":"supply","items":{"鸡蛋":1},"shopping_token":paper.token}
assert(k.feedback({"recipe_id":recipe,"share":false}).ok)
assert(not k.context().has("shopping") and not k.supply(supply).ok)
assert(k.feedback({"recipe_id":recipe,"share":true}).ok)
order.missing=["鸡蛋"]
assert(k.shopping(order,"last",true))
supply.shopping_token=k.context().shopping.token
assert(k.supply(supply).ok)
reload_state()
assert(not k.supply(supply).ok)
assert(k.snapshot().stock["鸡蛋"]==1 and k.snapshot().stock["番茄"]==1 and k.snapshot().xp==xp)
""")

    def test_taste_seed_restrictions_and_one_food(self):
        self.probe("""
k.setup("res://data/.kitchen/seeded.json", {"seed":"a","preferences":{"甜":2,"辣":-2},"avoid":["鸡蛋"]})
var weights = k.context().preferences
assert(weights["甜"] == 2 and weights["辣"] == -2)
assert(not k.check("stove",EGGS,"avoid").ok)
assert(k.supply({"op":"suggest","method":"拌","ingredients":["草莓"]}).ok)
assert(k.context().suggestion.prediction.hint == "可能合口")
assert(not k.snapshot().suggestion.has("prediction"))
k.setup("res://data/.kitchen/seeded.json", {"seed":"b","preferences":{"甜":-2}})
assert(k.context().preferences["甜"] == 2 and k.context().avoid == ["鸡蛋"])
assert(k.begin("stove",{"op":"cook","ingredients":["草莓"],"method":"拌"},"one").ok)
k._state.pot.roll = 79
assert(k.finish("one").ok and k.snapshot().xp == 6)
assert(k.snapshot().plates[0].quality == "小失手")
assert(use("dining_table",{"op":"eat","id":k.snapshot().plates[0].id,"halves":1},"half").satiety == 10)
""")

    def test_repeated_practice_levels_and_caps(self):
        self.probe("""
assert(k.supply({"op":"supply","items":{"米饭":80}}).ok)
for n in range(74):
	var did := str(n)
	assert(k.begin("stove",{"op":"cook","method":"炒","ingredients":["米饭"]},did).ok)
	k._state.pot.roll = 1
	assert(k.finish(did).ok)
	var view := k.snapshot()
	assert(view.xp == mini(720,14+10*n))
	assert(use("dining_table",{"op":"eat","id":view.plates[0].id},"eat"+did).satiety == 40)
	if n == 3:
		assert(k.snapshot().level == 2 and k.snapshot().next_xp == 90)
		reload_state()
reload_state()
assert(k.snapshot().level == 10 and k.snapshot().xp == 720)
assert(k.snapshot().last.xp_gain == 0 and k.context().feedback_candidates.size() == 8)
assert(not k.check("dining_table",{},"eat0").ok)
""")

    def test_legacy_ledger_retains_unattributed_stock_and_real_half_portions(self):
        self.probe("""
var old := k._new_state({"seed":"legacy-person","preferences":{"甜":2}})
old.xp = 42
old.used["before".sha256_text()] = true
old.stock["米饭"] = 0
old.stock["鸡蛋"] = 1
old.prep = {"stage":"已清洗","ingredients":["鸡蛋"],"servings":1}
old.suggestion = {"method":"拌","ingredients":["草莓"]}
var dish := k._serving("beforeA","炒饭",["米饭","鸡蛋"],"炒","成功")
old.tasted.append(dish.duplicate(true))
dish.halves = 1
old.plates.append(dish)
var box := k._simple("beforeB")
box.halves = 1
old.stored.append(box)
old.recipes = [{"id":"beforeA","name":"旧食谱","method":"炒","ingredients":dish.ingredients,"share":false}]
write_fixture(old)
var original := FileAccess.get_sha256(PATH)
reload_state()
assert(FileAccess.get_sha256(PATH) == original)
assert(k.snapshot().stock_sources["米饭"] == {"legacy":0,"initial":0,"guest":0})
assert(k.snapshot().stock_sources["鸡蛋"] == {"legacy":1,"initial":0,"guest":0})
assert(k.snapshot().suggestion == old.suggestion)
assert(k.snapshot().stored[0].origin == "legacy" and k.snapshot().stored[0].halves == 1)
assert(k.snapshot().plates[0].origin == "legacy" and k.snapshot().plates[0].halves == 1)
assert(k.context().saved_recipes == old.recipes and k.snapshot().recipes.is_empty())
assert(k.context().preferences["甜"] == 2 and k.snapshot().xp == 42)
assert(k.supply({"op":"supply","items":{"鸡蛋":3}}).ok)
use("kitchen_sink",{"op":"return"},"putback")
reload_state()
assert(k.snapshot().stock_sources["鸡蛋"] == {"legacy":2,"initial":0,"guest":3})
assert(not k.check("dining_table",{"op":"eat","id":dish.id},"before").ok)
assert(use("dining_table",{"op":"eat","id":dish.id},"remainder").satiety == 20)
use("fridge",{"op":"serve","id":box.id},"out")
assert(use("dining_table",{"op":"eat","id":box.id},"last").satiety == 20)
reload_state()
assert(k.snapshot().plates.is_empty() and k.snapshot().stored.is_empty() and k.snapshot().xp == 42)
""")

    def test_legacy_interrupted_batch_does_not_allocate_fresh_stock(self):
        self.probe("""
var old := k._new_state({})
old.stock["米饭"] = 0
old.pot = {"ingredients":["米饭"],"method":"炒","servings":2,"roll":1}
write_fixture(old)
reload_state()
assert(k._state.pot.lots["米饭"] == [{"batch":"legacy","origin":"legacy","units":2,"at":0}])
var damaged: Dictionary = k._state.duplicate(true)
damaged.pot.lots["米饭"][0].units = 1
assert(not k._valid(damaged))
damaged = k._state.duplicate(true)
damaged.pot.erase("batch")
assert(not k._valid(damaged))
assert(k.supply({"op":"supply","items":{"米饭":2}}).ok)
reload_state()
assert(k._state.pot.roll == 1 and k._state.pot.servings == 2)
use("stove",{"op":"resume"},"finish")
reload_state()
assert(k.snapshot().stock_sources["米饭"] == {"initial":0,"legacy":0,"guest":2})
assert(k.snapshot().plates.size()==2 and k.snapshot().plates[0].batch == "legacy")
assert(not k.check("stove",{"op":"resume"},"again").ok)
""")

    def test_mixed_lots_keep_order_and_quantity_while_player_refills(self):
        self.probe("""
assert(k.snapshot().stock_sources["鸡蛋"] == {"legacy":0,"initial":2,"guest":0})
assert(k.begin("stove", EGGS, "first").ok)
k._state.pot.roll = 1
assert(k.finish("first").ok)
assert(k.supply({"op":"supply","items":{"鸡蛋":2,"番茄":2}}).ok)
var before: Dictionary = k._state.lots.duplicate(true)
assert(before["番茄"][1].batch == before["鸡蛋"][1].batch)
use("fridge",{"op":"take","ingredients":["鸡蛋","番茄"],"servings":2},"prepare")
for name in ["鸡蛋","番茄"]:
	var lots: Array = k._state.prep.lots[name]
	assert(lots.size()==2 and lots[0].origin == "initial" and lots[1].origin=="guest")
	assert(lots[0].units == 1 and lots[1].units == 1)
	assert(k.snapshot().stock_sources[name] == {"legacy":0,"initial":0,"guest":1})
assert(k.begin("kitchen_sink",{"op":"wash"},"wash").ok)
assert(k.supply({"op":"supply","items":{"鸡蛋":96,"番茄":2}}).ok)
var extra: Dictionary = k._state.lots["鸡蛋"].back().duplicate()
assert(extra.batch != before["鸡蛋"][1].batch and extra.at > 0)
var snapshot := k.snapshot()
assert(not k.supply({"op":"supply","items":{"番茄":1,"鸡蛋":1}}).ok)
assert(k.snapshot() == snapshot)
assert(k.finish("wash").ok)
reload_state()
use("kitchen_sink",{"op":"return"},"putback")
assert(not k.finish("putback").ok)
reload_state()
before["鸡蛋"].append(extra)
assert(k._state.lots["鸡蛋"] == before["鸡蛋"])
assert(k.snapshot().stock_sources["鸡蛋"] == {"legacy":0,"initial":1,"guest":98})
assert(k.snapshot().stock["鸡蛋"] == 99 and k.snapshot().stock["番茄"] == 5)
assert(k.supply({"op":"meal"}).ok and k.snapshot().stored[0].origin == "guest")
assert(k.begin("dining_table",{"op":"simple"},"simple").ok)
assert(k.snapshot().eating.origin == "simple")
k.interrupt("simple")
""")

    def test_inconsistent_batches_and_old_portions_fail_closed(self):
        self.probe("""
var old := k._new_state({})
var dish := k._simple("old")
old.stored.append(dish)
for bad in [0,1.5,3,"1",false]:
	dish.halves = bad
	assert(not k._valid(old))
dish.halves = 1
old.plates.append(dish)
assert(not k._valid(old))
use("fridge",{"op":"take","ingredients":["豆腐"]},"take")
var state: Dictionary = k._state.duplicate(true)
state.lots["豆腐"][0].units = 99
state.stock["豆腐"] = 99
assert(not k._valid(state))
state = k._state.duplicate(true)
state.prep.ingredients.append("豆腐")
assert(not k._valid(state))
state = k._state.duplicate(true)
state.erase("lots")
assert(not k._valid(state))
state = k._state.duplicate(true)
state.lots["豆腐"][0].at = "yesterday"
assert(not k._valid(state))
state = k._state.duplicate(true)
state.prep.lots["豆腐"][0].units = 2
write_fixture(state)
var original := FileAccess.get_sha256(PATH)
k.setup(PATH)
assert(not k.available() and FileAccess.get_sha256(PATH) == original)
""")

    def test_save_conflicts_and_corruption_do_not_reset_progress(self):
        self.probe("""
var f := FileAccess.open(PATH,FileAccess.WRITE)
f.store_string("broken")
f.close()
assert(not k.supply({"op":"meal"}).ok)
assert(not k.snapshot().available)
k.setup(PATH)
assert(not k.snapshot().available and not k.begin("stove",EGGS,"id").ok)
assert(FileAccess.get_file_as_string(PATH) == "broken")
""")

    def test_linked_file_is_not_followed(self):
        def create(root):
            dest = root / "data/.kitchen"
            dest.mkdir()
            (root / "original").write_text("unchanged")
            (dest / "state.json").symlink_to(root / "original")
        self.probe("""
assert(not k.snapshot().available and not k.supply({"op":"meal"}).ok)
assert(FileAccess.get_file_as_string("res://original") == "unchanged")
""", create)


if __name__ == "__main__":
    unittest.main()
