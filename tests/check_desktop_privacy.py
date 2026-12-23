"""Exercise the desktop veil, not the production feed or model."""
import subprocess
import tempfile
from pathlib import Path

from facility_home import setup


PROBE = """
    var veil=main.privacy_veil
    var panel=main.audience_panel
    var feed=veil.LIVE_FEED
    var flag=veil.VEIL_FILE
    var note={"schema_version":5,"privacy_veil":false,"veil_epoch":2,"event_seq":8,
        "mind_decision_id":"private-id","tool_decision_id":"private-id","decision_id":"private-id",
        "tool_expires_at":"2099-10-01T05:01:00","mind_expires_at":"2099-10-01T05:01:00",
        "mind_card":{"intent":"PRIVATE-TEST"},"preview_card":{"title":"PRIVATE-TEST"},
        "project_card":{"name":"PRIVATE-TEST"},"action":"tool","active_run_id":"old"}
    veil._atomic_write_json(feed,note)
    panel._refresh_live_feed()
    assert(panel._feed_active)
    veil.set_active(true)
    assert(veil.visible and panel.privacy_veil and not panel._feed_active)
    veil.set_active(false)
    panel._refresh_live_feed()
    var fresh=JSON.parse_string(FileAccess.get_file_as_string(feed))
    assert(not veil.active and not panel.privacy_veil and not panel._mind_active and not panel._tool_active,"replayed a prior card")
    assert(fresh.veil_epoch==4 and fresh.schema_version==5 and fresh.event_seq==10)
    assert(not str(fresh).contains("PRIVATE") and not str(fresh).contains("private-id"))
    # The same file may be rewritten twice inside one mtime second.
    for v in [true,false,true,false]:
        veil._atomic_write_json(flag,{"privacy_veil":v,"veil_epoch":4})
        veil._process(.55)
        assert(veil.active==v and panel.privacy_veil==v,"same-second veil lost")
    var fp=FileAccess.open(feed,FileAccess.WRITE)
    fp.store_string("{")
    fp.close()
    veil._process(.55)
    assert(veil.active and not panel._mind_active)
    veil._atomic_write_json(feed,fresh)
    veil._process(.55)
    assert(not veil.active)
    veil._atomic_write_json(feed,note)
    veil._process(.55)
    assert(veil.active,"old feed epoch")
    veil.set_active(false)
    assert(not veil.active)
    fresh=JSON.parse_string(FileAccess.get_file_as_string(feed))
    fresh.tool_expires_at="2099-10-01T05:01:00"
    veil._atomic_write_json(feed,fresh)
    panel._refresh_live_feed()
    assert(panel._tool_active)
    DirAccess.remove_absolute(ProjectSettings.globalize_path(feed))
    panel._refresh_live_feed()
    assert(not panel._tool_active and not panel._mind_active and not panel._feed_active)
    print("DESKTOP_PRIVACY_OK")
    quit()
    return
"""


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        _, env, *_ = setup(root, PROBE, "veil")
        p = subprocess.run(["godot", "--headless", "--script", "bridge_test.gd", "--quit-after", "15"],
                           cwd=root, env=env, timeout=40, capture_output=True, text=True)
        assert not p.returncode and "DESKTOP_PRIVACY_OK" in p.stdout and "ERROR:" not in p.stderr, p.stdout + p.stderr
        print("DESKTOP_PRIVACY_OK clean toggle, rapid changes, malformed feed, stale epoch and removal")
