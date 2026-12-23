"""Settle a completed player meal without waking the studio or making requests."""
import datetime as dt
import fcntl
from pathlib import Path

from studio import needs, need_body


def settle(base):
    # A concurrent turn gets priority. Its normal sampling will recover the receipt.
    with (base / ".life.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy = needs._policy(base)
        if not policy or "satiety" not in policy["allowed"]:
            return
        name = "living.json" if policy["mode"] == "living" else "state.json"
        if not (base / ".needs" / name).is_file():
            return
        with needs._journal(base, False) as state:
            if state and not state.get("reset_window") and need_body.settle_taps(state, base, dt.datetime.now()):
                state["generation"] += 1


if __name__ == "__main__":
    try:
        settle(Path(__file__).resolve().parents[1] / "data")
    except (OSError, ValueError, KeyError, TypeError):
        pass  # Never retry eating. The next regular sample can settle the saved meal.
