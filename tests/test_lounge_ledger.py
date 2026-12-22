"""Verify the cat lounge ledger without a room scene, player data or a model."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "integrations"

HARNESS = r'''extends SceneTree
const PATH := "res://data/.lounge/state.json"

class Lounge:
	extends "res://scripts/integrations/lounge.gd"
	var now := 1780000000
	func _now() -> int:
		return now

var ledger := Lounge.new()

func _initialize():
	ledger.setup()
	exercise()
	print("LOUNGE_LEDGER_OK")
	quit()

func v() -> Dictionary:
	return ledger.snapshot()

func run(author: String, action: String, fields := {}):
	var before: int = v().rev
	var order := {"action":action,"rev":before}
	order.merge(fields)
	var result := ledger.act(author,order)
	assert(result.ok,str(order,result))
	assert(v().rev == before + 1)

func reject(author: String, action: String, error: String, fields := {}):
	var before := ledger.context()
	var order := {"action":action,"rev":v().rev}
	order.merge(fields,true)
	var result := ledger.act(author,order)
	assert(result == {"ok":false,"error":error},str(order,result))
	assert(ledger.context() == before)

func exercise():
'''


class LoungeLedgerTests(unittest.TestCase):
    def probe(self, case, prepare=None):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            if prepare:
                prepare(root)
            dest = root / "scripts" / "integrations"
            dest.mkdir(parents=True)
            for name in ("dining.gd", "lounge_store.gd", "lounge.gd"):
                shutil.copyfile(SOURCE / name, dest / name)
            (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="LoungeLedger"\n')
            (root / "probe.gd").write_text(HARNESS + "\n".join("\t" + line for line in case.strip().splitlines()))
            result = subprocess.run(
                [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", str(root),
                 "--script", "probe.gd", "--quit-after", "2"],
                cwd=root, capture_output=True, text=True, timeout=15,
                env={"HOME": folder, "TMPDIR": folder, "PATH": os.environ["PATH"],
                     "KQS_ROOM_URL": "http://127.0.0.1:1"})
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 0, output)
            self.assertNotIn("ERROR:", output, output)
            self.assertIn("LOUNGE_LEDGER_OK", output, output)

    def test_invitations_are_optional_and_never_create_presence(self):
        self.probe("""
assert(v().available and v().rev == 0)
reject("guest","invite","invalid_minutes",{"minutes":1441})
run("guest","invite",{"minutes":10,"text":"一起发呆？"})
var first := {"id":v().invite.id}
assert(v().invite.until == ledger.now + 600)
reject("guest","accept","not_authorized",first)
reject("resident","cancel","not_authorized",first)
reject("guest","invite","invite_busy")
run("resident","counter",{"id":first.id,"text":"那就坐一会儿吧","minutes":1.0})
var second := {"id":v().invite.id}
reject("guest","accept","invite_expired",first)
run("guest","accept",second)
assert(v().invite.status == "accepted" and not v().guest_seated and not v().resident_seated)
assert(v().memories.is_empty())
var hash_before := FileAccess.get_sha256(PATH)
ledger.now += 60
assert(v().invite.status == "expired" and v().invite.note == "" and v().invite.until == ledger.now)
reject("guest","counter","invite_expired",second)
assert(FileAccess.get_sha256(PATH) == hash_before)
run("resident","invite")
run("guest","decline",{"id":v().invite.id})
assert(v().invite.status == "declined")
run("guest","invite",{"text":"来吗？"})
run("guest","cancel",{"id":v().invite.id})
assert(v().invite.status == "withdrawn" and v().invite.note == "" and v().memories.is_empty())
""")

    def test_two_cups_and_seats_require_real_overlap_and_match_decisions(self):
        self.probe("""
for action in ["sit","leave","pour","play","feed","sip"]:
	reject("resident",action,"not_authorized")
reject("guest","sip","not_seated")
reject("guest","sit","invalid_action",{"author":"resident"})
reject("guest","sit","stale_revision",{"rev":false})
run("guest","sit")
reject("guest","sit","already_seated")
reject("guest","sip","no_tea")
run("guest","pour")
reject("guest","pour","tea_ready")
run("guest","sip")
assert(not v().guest_tea and v().resident_tea and v().memories.is_empty())
run("guest","pour")
run("guest","leave")
assert(ledger.finish("sofa","sip").error == "not_seated")
assert(ledger.arrive("sofa").ok and v().memories.is_empty())
assert(ledger.finish("sofa","sip").ok)
assert(not v().resident_tea and v().guest_tea and v().memories.is_empty())
run("guest","sit")
assert(v().memories.size() == 1 and v().memories[0].kind == "shared")
assert(ledger.arrive("self-serve").ok)
assert(ledger.arrive("self-serve").replayed)
assert(ledger.finish("self-serve","sip").ok and v().guest_tea)
assert(v().memories.size() == 2 and v().memories[1].kind == "tea")
assert(v().memories[1].author == "resident")
assert(ledger.finish("self-serve","sip").replayed)
assert(ledger.finish("self-serve","sit").error == "already_done")
run("guest","sip")
assert(v().memories.size() == 3 and v().memories[2].author == "guest")
var before := v()
assert(ledger.depart("resident").ok and ledger.depart("resident").ok)
assert(v().rev == before.rev + 1 and not v().resident_seated)
assert(ledger.arrive("self-serve").error == "already_done")
""")

    def test_preflight_is_read_only_and_rechecks_limits_at_completion(self):
        self.probe("""
var original := FileAccess.get_sha256(PATH)
for action in ["sit","sip","feed","play"]:
	assert(ledger.can_start("visit",action))
assert(not ledger.can_start("","sit") and not ledger.can_start("x".repeat(257),"sip"))
assert(not ledger.can_start("visit","invite"))
assert(v().rev == 0 and FileAccess.get_sha256(PATH) == original)
assert(ledger.arrive("visit").ok and not ledger.can_start("visit","sit"))
assert(ledger.finish("visit","sit").ok and ledger.depart("resident").ok)
assert(not ledger.can_start("visit","play"))
run("guest","feed")
run("guest","feed")
assert(ledger.can_start("treat","feed"))
run("guest","feed")
assert(not ledger.can_start("treat","feed") and ledger.can_start("toy","play"))
assert(ledger.finish("treat","feed").error == "snack_full")
assert(ledger.consume_snack() and ledger.can_start("treat","feed"))
""")

    def test_mat_actions_do_not_seat_the_resident_or_make_the_cat_eat(self):
        self.probe("""
assert(not ledger.consume_snack())
assert(ledger.finish("mat","play").ok)
run("guest","play")
run("guest","feed")
assert(v().snacks == 1 and v().memories.is_empty())
run("guest","sit")
assert(ledger.finish("toy","play").ok and ledger.finish("treat","feed").ok)
assert(v().snacks == 2 and not v().resident_seated)
assert(v().memories.size() == 2 and v().memories[0].kind == "play" and v().memories[1].kind == "feed")
assert(v().memories[1].author == "resident" and ledger.finish("treat","feed").replayed)
var version: int = v().rev
run("guest","feed")
reject("guest","feed","stale_revision",{"rev":version})
reject("guest","feed","snack_full")
assert(ledger.finish("overflow","feed").error == "snack_full")
assert(v().snacks == 3 and v().memories.size() == 2)
assert(ledger.consume_snack() and ledger.consume_snack() and ledger.consume_snack())
assert(not ledger.consume_snack() and v().snacks == 0 and v().memories.size() == 2)
assert(ledger.arrive("rest").ok and ledger.finish("rest","sit").ok)
run("guest","play")
run("guest","feed")
assert(v().memories.size() == 5 and v().memories[4].author == "guest")
""")

    def test_note_privacy_ownership_editing_and_withdrawal(self):
        self.probe(r"""
reject("guest","note","memory_missing",{"id":"missing","text":"留一张卡"})
run("guest","sit")
assert(ledger.arrive("private-id").ok)
var id: String = v().memories[0].id
reject("guest","note","invalid_text",{"id":id,"text":"茶".repeat(81)})
reject("guest","note","invalid_text",{"id":id,"text":"a\nb"})
reject("guest","note","invalid_text",{"id":id})
reject("guest","note","not_authorized",{"id":id,"share":true})
reject("resident","note","invalid_action",{"id":id,"share":"true"})
run("guest","note",{"id":id,"text":"谢谢你的陪伴"})
run("resident","note",{"id":id,"text":"我有点想念雪天"})
assert(ledger.context().memories[0].resident_note == "我有点想念雪天")
assert(not ledger.context().memories[0].share)
assert(not v().memories[0].has("share") and v().memories[0].resident_note == "")
assert(not JSON.stringify(v()).contains("雪天") and not JSON.stringify(v()).contains("private-id"))
var detached := ledger.context()
detached.memories[0].resident_note = "篡改"
ledger.setup()
assert(ledger.context().memories[0].resident_note == "我有点想念雪天")
assert(v().memories[0].resident_note == "")
run("resident","note",{"id":id,"share":true})
assert(v().memories[0].resident_note == "我有点想念雪天")
run("resident","note",{"id":id,"text":"改主意了"})
assert(v().memories[0].resident_note == "" and not ledger.context().memories[0].share)
run("resident","note",{"id":id,"text":"下次再一起坐","share":true})
run("guest","note",{"id":id,"text":""})
assert(v().memories[0].guest_note == "" and v().memories[0].resident_note == "下次再一起坐")
run("resident","note",{"id":id,"text":""})
assert(ledger.context().memories[0].resident_note == "" and not ledger.context().memories[0].share)
assert(v().memories.size() == 1)
""")

    def test_resume_only_completed_seat_without_another_arrival(self):
        self.probe("""
assert(ledger.arrive("chair").ok)
assert(ledger.finish("chair","sit").ok)
var before := v()
ledger.setup("res://data/.lounge/state.json",true)
assert(v() == before and v().resident_seated)
assert(ledger.depart("resident").ok)
assert(ledger.arrive("unfinished").ok)
ledger.setup("res://data/.lounge/state.json",true)
assert(not v().resident_seated)
""")

    def test_restart_clears_only_presence_and_never_reapplies_actions(self):
        self.probe("""
run("guest","invite")
run("resident","accept",{"id":v().invite.id})
run("guest","sit")
run("guest","pour")
assert(ledger.finish("treat","feed").ok)
assert(ledger.arrive("interrupted").ok)
for i in 15:
	run("guest","play")
var before := v()
ledger.setup()
assert(v().rev == before.rev + 1 and v().invite.status == "ended")
assert(not v().guest_seated and not v().resident_seated and v().guest_tea and v().resident_tea)
assert(ledger.finish("treat","feed").replayed and v().snacks == 1)
assert(ledger.arrive("interrupted").error == "already_done")
assert(ledger.finish("interrupted","sit").error == "already_done")
assert(v().memories == before.memories and v().memories.size() == 17)
assert(ledger.context().memories.size() == 12 and ledger.context().memories[0].id == before.memories[-12].id)
assert(v().memories[0].at is int)
""")

    def test_stale_writer_and_corrupt_file_never_reset_history(self):
        self.probe("""
if OS.get_name() in ["macOS","Linux"]:
	assert(FileAccess.get_unix_permissions(PATH) == 384)
	assert(FileAccess.get_unix_permissions(PATH.get_base_dir()) == 448)
var stale := Lounge.new()
stale.setup()
run("guest","pour")
var original := FileAccess.get_sha256(PATH)
assert(stale.act("guest",{"action":"feed","rev":0}).error == "write_failed")
assert(not stale.available() and FileAccess.get_sha256(PATH) == original)
for broken in ["{","{}","[]",FileAccess.get_file_as_string(PATH).replace('"guest_tea":true','"guest_tea":false')]:
	var file := FileAccess.open(PATH,FileAccess.WRITE)
	file.store_string(broken)
	file.close()
	ledger.setup()
	assert(not v().available and not ledger.consume_snack())
	assert(ledger.arrive("bad").error == "unavailable")
	assert(FileAccess.get_file_as_string(PATH) == broken)
""")

    @unittest.skipIf(os.name != "posix", "POSIX symlinks")
    def test_reject_redirected_storage(self):
        def prepare(root):
            outside = root / "untouched"
            outside.mkdir()
            (root / "data").symlink_to(outside, target_is_directory=True)

        self.probe("""
assert(not ledger.available())
assert(not DirAccess.dir_exists_absolute(ProjectSettings.globalize_path("res://untouched/.lounge")))
""", prepare)


if __name__ == "__main__":
    unittest.main()
