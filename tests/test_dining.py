"""Exercise table transitions in a disposable Godot project without any room or model."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "integrations" / "dining.gd"


class DiningTests(unittest.TestCase):
    def probe(self, case):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="DiningProbe"\n')
            shutil.copyfile(SOURCE, root / SOURCE.name)
            (root / "probe.gd").write_text(HARNESS + "\n".join("\t" + line for line in case.strip().splitlines()))
            result = subprocess.run(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", str(root),
                 "--script", "probe.gd", "--quit-after", "2"],
                cwd=root, capture_output=True, text=True, timeout=15,
                env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"]})
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertNotIn("ERROR:", output, output)
            self.assertIn("DINING_PROBE_PASSED", output, output)

    def test_authors_invitation_deadlines_without_movement(self):
        self.probe("""
assert(D.valid(data) and v().rev == 0)
assert(not D.reset_presence(data, now) and not data.has("dining"))
run("guest", "invite", {"text":"一起吃？", "minutes":10.0})
var first := {"id":v().invite.id}
assert(v().invite.until == now + 600)
reject("guest", "accept", first)
reject("resident", "cancel", first)
reject("guest", "invite")
reject("resident", "counter", {"id":first.id, "minutes":0})
run("resident", "counter", {"id":first.id, "minutes":1, "text":"晚点？"})
var second := {"id":v().invite.id}
reject("guest", "accept", first)
assert(second != first and v().invite.status == "pending")
reject("resident", "accept", second)
run("guest", "accept", second)
assert(v().invite.status == "accepted" and not v().shared and not v().guest_seated)
var before := data.duplicate(true)
now += 60
assert(v().invite.status == "expired" and data == before)
reject("guest", "counter", second)
run("resident", "invite")
run("guest", "decline", {"id":v().invite.id})
assert(v().invite.status == "declined")
run("guest", "invite", {"text":"私人"})
run("guest", "cancel", {"id":v().invite.id})
assert(v().invite.status == "withdrawn" and not JSON.stringify(v()).contains("私人"))
""")

    def test_one_owner_through_transfer_return_and_restart(self):
        self.probe("""
var id := {"id":"a"}
var meal: Dictionary = data.plates[0].duplicate(true)
reject("guest", "offer", id)
run("resident", "offer", {"id":"a","text":"留给你的"})
assert(D.is_offered(data, "a") and data.plates[0] == meal and v().offer.halves == 2)
reject("guest", "take", {"id":"b"})
var old := {"action":"take", "id":"a", "rev":v().rev, "op":"dining"}
run("resident", "recall", id)
assert(D.act(data,"guest",old,now).error == "stale_revision")
run("resident", "offer", id)
run("guest", "return", id)
assert(data.plates[0] == meal and v().offer.is_empty())
run("resident", "offer", id)
run("guest", "take", id)
assert(data.plates.is_empty() and not v().plate.packed and not v().guest_seated)
reject("guest", "bite", id)
run("guest", "sit")
var stale := {"action":"bite","id":"a","rev":v().rev,"op":"dining"}
run("guest", "bite", id)
assert(D.act(data,"guest",stale,now).error == "stale_revision")
assert(v().plate.halves == 1 and v().tasted[0].id == "a")
run("guest", "pack", id)
reject("guest", "bite", id)
reload()
assert(not v().guest_seated and v().plate.halves == 1 and v().plate.packed)
run("guest", "return", id)
assert(v().plate.is_empty() and data.stored.size()==2)
assert(data.stored.back().id == "a" and data.stored.back().halves == 1)
assert(data.stored.back().ingredients == meal.ingredients and data.stored.back().halves is int)
run("resident", "offer", id)
run("guest", "take", id)
assert(v().plate.packed)
run("guest", "unpack", id)
run("guest", "sit")
run("guest", "bite", id)
assert(v().plate.is_empty() and v().dirty and data.tasted.is_empty())
reject("guest", "bite", id)
run("resident", "offer", {"id":"b"})
reject("guest", "take", {"id":"b"})
run("guest", "wash")
assert(not v().dirty)
run("guest", "take", {"id":"b"})
assert(v().plate.id == "b")
""")

    def test_one_box_and_safe_fallback_when_fridge_full(self):
        self.probe("""
var id := {"id":"a"}
run("resident","offer",id)
run("guest","take",id)
run("resident","offer",{"id":"b"})
reject("guest","take",{"id":"b"})
reject("resident","return",id)
for i in 11:
	data.stored.append(plate("s%d" % i))
for i in 2:
	data.plates.append(plate("p%d" % i))
reject("guest","return",id)
assert(v().plate.id == "a")
data.plates.pop_back()
run("guest","return",id)
assert(data.plates.back().id == "a" and v().plate.is_empty() and data.stored.size() == 12)
""")

    def test_box_note_survives_accept_and_discard_requires_explicit_confirmation(self):
        self.probe("""
run("resident","offer",{"id":"b", "text":"放在小碟里了"})
run("guest","take",{"id":"b"})
reload()
var msg = v().messages[0]
assert(msg.author == "resident" and msg.dish_id == "b" and msg.text == "放在小碟里了")
assert(msg.at is int and v().plate.packed)
reject("guest","retract",{"id":msg.id})
reject("guest","discard",{"id":"b"})
reject("guest","discard",{"id":"b", "confirm":1})
reject("guest","discard",{"id":"a", "confirm":true})
reject("resident","discard",{"id":"b", "confirm":true})
run("guest","discard",{"id":"b", "confirm":true})
assert(v().plate.is_empty() and v().dirty and v().tasted.is_empty() and data.plates.size() == 1)
run("guest","wash")
for i in 28:
	run("guest","note",{"text":"第%d条" % i})
reload()
assert(v().messages.size() == 29 and v().messages[0].text == msg.text)
run("resident","retract",{"id":msg.id})
assert(v().messages.size() == 28 and not JSON.stringify(data).contains(msg.text))
""")

    def test_same_overlap_required_for_a_meal(self):
        self.probe("""
var id := {"id":"a"}
run("resident","offer",id)
run("guest","take",id)
run("guest","sit")
run("guest","bite",id)
run("resident","sit")
D.resident_meal(data, now)
assert(v().shared and not v().meal)
run("guest","leave")
assert(v().last.shared and not v().last.meal and not v().shared)
run("guest","sit")
run("guest","bite",id)
assert(v().shared and not v().meal)
D.resident_meal(data, now)
assert(v().shared and v().meal)
assert(D.leave(data, "resident", now))
assert(not D.leave(data, "resident", now))
assert(not v().meal and v().last.meal)
reload()
assert(not v().guest_seated and not v().resident_seated and v().last.meal)
run("guest","sit")
run("resident","sit")
assert(not v().meal)
reload()
assert(not v().shared and v().last.shared and not v().last.meal)
""")

    def test_own_cards_only_after_tasting_and_no_private_fields(self):
        self.probe("""
var card := {"id":"a", "text":"我喜欢脆边"}
reject("guest","card",card)
reject("guest","note",{"text":"   "})
reject("guest","note",{"text":"名字\\n伪造"})
reject("guest","note",{"text":"口".repeat(81)})
reject("guest","note",{"author":"resident","text":"伪造"})
reject("guest","note",{"rev":true,"text":"伪造"})
run("guest","note",{"text":"   有蘑菇了  "})
run("resident","note",{"text":"原样留着"})
assert(v().messages[0].text == "有蘑菇了")
run("resident","offer",{"id":"a"})
run("guest","take",{"id":"a"})
reject("guest","card",card)
run("guest","sit")
run("guest","bite",{"id":"a"})
run("guest","card",card)
reject("resident","card",card)
run("guest","pack",{"id":"a"})
reload()
var m = v().messages.back()
assert(m.kind == "card" and m.author == "guest" and m.dish_id == "a" and m.dish_name == v().plate.name)
var copy = v()
copy.messages.back().text = "覆盖"
copy.plate.halves = 0
assert(not JSON.stringify(v()).contains("PRIVATE") and v().plate.halves == 1 and v().messages.back().text == card.text)
reject("resident","retract",{"id":m.id})
run("guest","retract",{"id":m.id})
assert(not JSON.stringify(data).contains(card.text) and v().messages.back().author == "resident")
""")

    def test_malformed_or_duplicated_rows_fail_closed(self):
        self.probe("""
run("resident","offer",{"id":"a"})
run("guest","take",{"id":"a"})
for bad in [null, false, {"rev":-1}, {"messages":[{"text":"x"}]}, {"offer":{"id":"missing","note":""}}]:
	var copy = data.duplicate(true)
	copy.dining = bad
	assert(not D.valid(copy))
data.stored.append(data.dining.plate)
assert(not D.valid(data))
""")


HARNESS = '''extends SceneTree
const D := preload("res://dining.gd")
var data := {}
var now := 1800000000

func plate(id: String) -> Dictionary:
	return {"id":id,"name":"炒饭","halves":2,"ingredients":["米饭","鸡蛋"],"method":"炒","quality":"成功","extra":"PRIVATE"}

func v() -> Dictionary:
	return D.view(data,now)

func run(who: String, action: String, fields: Dictionary = {}) -> void:
	var order := {"op":"dining", "action":action, "rev":v().rev}
	order.merge(fields,true)
	var result := D.act(data,who,order,now)
	assert(result.ok, str(action,result))
	assert(D.valid(data) and v().rev == order.rev + 1)

func reject(who: String, action: String, fields: Dictionary = {}) -> void:
	var order := {"op":"dining", "action":action, "rev":v().rev}
	order.merge(fields,true)
	var before := data.duplicate(true)
	assert(not D.act(data,who,order,now).ok)
	assert(data == before)

func reload() -> void:
	data = JSON.parse_string(JSON.stringify(data))
	assert(D.valid(data) and v().rev is int)
	D.reset_presence(data, now)

func _initialize():
	data = {"plates":[plate("a")],"stored":[plate("b")],"tasted":[],"xp":0,"preferences":"PRIVATE"}
	simulate()
	assert(data.xp == 0 and data.preferences == "PRIVATE")
	print("DINING_PROBE_PASSED")
	quit()

func simulate():
'''
