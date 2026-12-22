"""Synthetic decisions in a disposable home, including a process restart."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var a=main.character
    var bubbles=preload("res://scripts/ui/bubble_content.gd")
    process_frame.connect(func():
        if a.facility_op.is_empty() or not a.facility_contact: return
        var label=bubbles.activity(a,main.autonomy,"tool_wall")
        if label.is_empty(): return
        assert(label==["paint",main.objects.label(a.facility_op)])
        var f=FileAccess.open("res://saw_"+a.facility_op,FileAccess.WRITE)
        f.store_string(label[1])
        f.close()
    )
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "trial_pen")
    import canvas_studio as art

    colors = ["#123456","#4499CC"]
    dots = [dict(op="dot",x=i+2,y=i+3,color=c) for i,c in enumerate(colors)]
    assert art.create_canvas("river","river",operations=dots,data_dir=data,sync_room=False)["ok"]
    folder = data / "works/canvases"
    old = folder / "river.json"
    original = old.read_bytes()
    recipe = [dict(op="dot", at=[0,0], color=colors[0]),
              dict(op="line", at=[2,1], to=[6,5], color=colors[1])]

    def box():
        assert choose(action="keep_current")["ok"]
        return v["atelier"]["penbox"]

    def use(op, fail=False, role="test", **fields):
        f = next(row for row in v["fixtures"] if row["role"] == role)
        rec = choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                     thought="SECRET_NOTE",facility=dict(uid=f["uid"], op=op, **fields))
        if fail:
            assert not rec["ok"], op
            return
        completed(rec, "paint_inspect")
        assert (root/("saw_"+op)).read_text()
        print(op, flush=True)
        return box()

    def draw(name, fail=False, **fields):
        rec = choose(action="paint_canvas",room_id="studio",mode="new",artwork_id=name,**fields)
        target = folder / (name+".json")
        if fail:
            assert not rec["ok"] and not target.exists(), rec["outcome"]
            return
        completed(rec,"paint_strokes")
        assert rec["outcome"]["canvas_receipt"]["saved_version"]
        return json.loads(target.read_bytes())

    with server(root, env, room):
        assert not box()["pens"]
        version = v["atelier"]["works"][0]["version"]
        ref = dict(art="river",version=version)
        use("sample_pair",True,role="palette",colors=colors,art="river",version="stale")
        use("sample_pair",True,role="palette",colors=colors[:1]*2,**ref)
        pairs = use("sample_pair",role="palette",colors=colors,**ref)["pairs"]
        sample, = pairs
        draw("unused",True,sample_id=sample,operations=[dict(dots[0],color="#FFFFFF")])
        draw("gone",True,sample_id=sample,operations=[dots[0],dict(dots[0],op="erase")])
        pic = draw("morning",sample_id=sample,operations=dots)
        assert pic["strokes"][0]["tool_source"] == dict(pairs[sample],id=sample,kind="sample",last_stroke=2)
        assert old.read_bytes() == original
        use("trial_pen",True,role="palette",recipe=recipe)
        for bad in (recipe[:1],recipe*2,[recipe[0]]*2,[recipe[0],dict(recipe[1],op="eval")],
                    [recipe[0],dict(recipe[1],to=[0,99])]):
            use("trial_pen",True,recipe=bad)
        trial = use("trial_pen",recipe=recipe)["trial"]
        pen = trial["id"]
        assert len(trial["test"]["marks"]) == 6 and not box()["pens"]
        h = dict(pen=pen,version=trial["version"])
        use("keep_pen",True,**h)
        assert use("inspect_pen",**h)["trial"]["seen"]
        first = use("keep_pen",**h)["pens"][pen]
        assert first["test"] == trial["test"]
        use("prove_pen",True,**h)
        proof = use("prove_pen",**h,note="SECRET_NOTE")["pens"][pen]["proof"]
        token = proof["sheets"][0]["id"]
        assert not proof["repeatable"]
        use("prove_pen",True,token="stale",**h)
        proof = use("prove_pen",token=token,**h)["pens"][pen]["proof"]
        assert proof["repeatable"] and proof["sheets"][1]["id"] != token
        assert use("store_pen",**h)["pens"][pen]["stored"]
        print("PROOF_OK",flush=True)

    with server(root, env, room):
        assert box()["pens"][pen]["stored"]
        use("prove_pen",True,**h)
        use("restore_pen",True,pen=pen,version="other")
        restored = use("restore_pen",**h)["pens"][pen]
        assert restored["test"] == first["test"] and not restored["stored"]
        p = use("fit_tip",nib="round",**h)["pens"][pen]
        wide = dict(pen=pen,version=p["version"])
        assert "proof" not in p and not p["seen"]
        use("store_pen",True,**wide)
        strip = use("trace_tip",**wide)["pens"][pen]["strip"]
        assert strip["lines"][0]["cells"]==42 and not strip["fine_verified"]
        fine = use("fit_tip",nib="fine",**wide)["pens"][pen]
        assert not fine["strip"]["fine_verified"]
        new = dict(pen=pen,version=fine["version"])
        use("trace_tip",True,token=strip["id"],**wide)
        use("trace_tip",True,token="other",**new)
        trace = use("trace_tip",token=strip["id"],**new)["pens"][pen]["strip"]
        assert trace["fine_verified"] and trace["id"]==strip["id"] and trace["ink"]==strip["ink"]
        assert trace["lines"][1]["cells"]==14 and trace["lines"][0]==strip["lines"][0]
        use("inspect_pen",**new)
        completed(choose(action="daily_activity",room_id="studio",item_id="easel",
                         interaction_mode="paint_inspect"),"paint_inspect")
        draw("stale",True,origin=[0,0],**h)
        draw("bad",True,origin=[127,127],**new)
        pic = draw("kite",origin=[40,80],**new)
        assert pic["pixels"][80][40]==colors[0] and pic["pixels"][85][46]==colors[1]
        assert pic["strokes"][0]["tool_source"]["version"]==fine["version"]
        assert old.read_bytes() == original
        for secret in (sample,pen,"SECRET_NOTE"):
            assert secret not in json.dumps(http("GET","/state"))
            assert all(secret not in f.read_text() for f in data.glob("*.jsonl"))
        print("PEN_OK",flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
