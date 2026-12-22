"""Offline test of the independent resident shutter. No real home or model calls."""
import json
import tempfile
import time
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var curtain=main.resident_screen
    assert(not main.privacy_veil.active)
    if curtain.closed:
        assert(curtain.visible and curtain.blocked)
        assert(main.http_bridge._handle_capture_preview({}).get("error")=="observation_closed")
        assert(not main.activity_view.visible and not main.audience_panel.visible)
        assert(main.art_studio.paintings().is_empty() and main.art_studio.paintings(true).size()==1)
        main.privacy_veil.set_active(true,false)
        main.privacy_veil.set_active(false,false)
        assert(curtain.closed and curtain.visible)
    elif not curtain.state.spans.is_empty():
        assert(not curtain.closed and not main.privacy_veil.active)
        main.life_sidebar.history.refresh()
        assert(main.life_sidebar.history.rows.is_empty())
        assert(main.art_studio.paintings().is_empty() and main.art_studio.paintings(true).size()==1)
        assert(main.audience_panel._latest(Time.get_date_string_from_system())=="")
    else:
        main.audience_panel._headline="OLD_HEADLINE"
        main.audience_panel._result="OLD_PREVIEW"
        main._toggle_art()
    process_frame.connect(func():
        if curtain.closed:
            assert(curtain.visible and not main.art_panel.visible)
            assert(main.audience_panel._result=="" and main.audience_panel._headline=="")
            assert(not main.life_bubble.visible and not main.activity_view.visible)
            assert(main.life_sidebar.history.rows.is_empty())
    )
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "observation")
    import resident_window
    import audience_feed

    # Only the temporary process gets a private state adapter.
    public = room._http_get

    def trusted(path):
        if path not in ("/state", "/travel_status"):
            return public(path)
        key = (data / ".kitchen/session").read_text()
        return room._http_post("/resident_view", {"kitchen_key":key, "view":"state" if path=="/state" else "travel"})

    def change(closed, rev, sign=False, ok=True):
        result = choose(action="keep_current", observation=dict(closed=closed, rev=rev, sign=sign))
        assert result["outcome"].get("observation_saved") is ok, result.get("execution_status")

    def hidden():
        for path in ("/state","/","/dialogue","/travel_status","/health"):
            assert public(path) == {"ok":False,"error":"observation_closed"}
        assert http("POST","/capture_preview",{"name":"probe"})["error"]=="observation_closed"
        assert not http("POST","/resident_view",{"kitchen_key":"X","view":"state"})["ok"]
        assert resident_window.read(data)["closed"]
        assert audience_feed.is_privacy_veil_active(data)
        assert not audience_feed.load_audience_feed(data).get("preview_card")
        assert not (root/"previews/probe.png").exists()

    room._http_get = trusted
    try:
        with server(root, env, room):
            state = public("/state")
            assert state["ok"]
            health = public("/health")
            assert health["room_pid"] == state["room_pid"] and type(health["room_pid"]) is int
            assert health["items"] == len(state["room_layout"]["items"])
            assert set(health) == {"room_pid", "items", "home_live", "autonomy_paused", "fps",
                                   "nodes", "orphans", "draw_calls", "primitives", "video_kib"}
            change(True, 0, True)
            hidden()
            change(False, 0, ok=False)
            assert v["_screen"] == {"rev":1, "closed":True, "sign":True}
            completed(choose(action="daily_activity", room_id="studio",item_id="easel",
                             interaction_mode="paint_inspect"),"paint_inspect")
            done = choose(action="paint_canvas",mode="new",artwork_id="private_sky",title="PRIVATE_SKY",
                          operations=[dict(op="dot",x=62,y=70,color="#1166AA")])
            completed(done,"paint_strokes")
            hidden()
            assert "PRIVATE_SKY" not in json.dumps(audience_feed.load_audience_feed(data))
            art = data/"works/canvases/private_sky.json"
            first = art.read_bytes()
            print("SCREEN_CLOSED_OK",flush=True)
        with server(root, env, room):
            hidden()
            assert choose(action="keep_current")["ok"]
            assert v["_screen"]["closed"]
            change(False, 1)
            for _ in range(30):
                if public("/state").get("ok"): break
                time.sleep(.1)
            state=public("/state")
            assert state["ok"] and not {"last_execution_fact","memory_history","last_completed"} & set(state)
            assert not resident_window.read(data)["closed"]
            assert not audience_feed.is_privacy_veil_active(data)
            assert "PRIVATE_SKY" not in json.dumps(state)
            assert "PRIVATE_SKY" not in json.dumps(audience_feed.load_audience_feed(data))
            assert art.read_bytes()==first
        with server(root, env, room):
            assert choose(action="keep_current")["ok"] and not v["_screen"]["closed"]
            assert art.read_bytes()==first
            assert "private_sky" in (data/"studio_history.jsonl").read_text()
            print("SCREEN_OPEN_OK",flush=True)
    finally:
        room._http_get = public


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
