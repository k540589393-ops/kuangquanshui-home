"""One ephemeral player-directed walk. Only the existing physical door protocol is used."""
from __future__ import annotations

import fcntl
import http.client
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import door_travel
from studio.world import _sync_world_live, _verify_live_world_readback


def visit(base, port, pid, token):
    def request(method, path, body=None):
        if path not in {"/state", "/travel_status", "/walk_segment", "/sync_world", "/local_arrived", "/local_destination"}:
            raise ValueError("unexpected travel operation")
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            payload = None if body is None else json.dumps(dict(body, local_visit=token)).encode()
            connection.request(method, path, payload, {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("room unavailable")
            return json.loads(response.read())
        finally:
            connection.close()

    with (base / ".life.lock").open("a") as lock:
        # A running creative turn always wins. Never wait in a queue.
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        offer = request("POST", "/local_destination", {"room_pid": pid})
        if not offer.get("ok") or offer.get("room") == "bathroom":
            return False
        state = request("GET", "/state")
        if (state.get("room_pid") != pid or state.get("autonomy_paused") is not False
                or state.get("walking") or state.get("activity_in_progress")
                or not state.get("room_layout", {}).get("home_suite")):
            return False
        # Godot serializes some grid coordinates with a decimal point.
        if any(type(n) not in (float, int) or int(n) != n for n in offer["cell"]):
            return False
        cell = list(map(int, offer["cell"]))
        ctx = SimpleNamespace(base_dir=base, apply_to_room=True, is_isolated=False,
                              decision_id=token, http_fn=request, autonomy_paused=False,
                              observed_room=state["active_room_id"], observed_grid=state["character_grid"],
                              layout=state["room_layout"], spot={"view": {"room": offer["room"], "cell": cell}})
        result, receipt = door_travel.enter(ctx, offer["room"], cell, _sync_world_live,
                                            _verify_live_world_readback)
        return (result.get("ok") and receipt.get("synced")
                and request("POST", "/local_arrived", {"room_pid": pid}).get("ok"))


if __name__ == "__main__":
    try:
        done = visit(Path(__file__).resolve().parents[1] / "data",
                     int(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        done = False
    sys.exit(0 if done else 1)
