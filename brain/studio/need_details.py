"""Detail within the existing opt-in channels. No goals, timers, or action dispatch."""
from datetime import datetime, timedelta

GROUPS = ("主食", "蛋白", "果蔬", "甜点", "简餐")
COUNTERS = ("bed_s", "moving_s", "focus_s")


def bounded(n):
    return max(0, min(n, 100))


def enabled(st):
    return st.get("policy", {}).get("mode") == "living"


def channel(st, key):
    return st.setdefault("details", {}).setdefault(key, {})


def elapsed(st, prev, now, awake, rest):
    if not enabled(st):
        return 0, 0, 0
    def diff(key, maximum):
        if key not in prev or key not in now:
            return 0
        seconds = now[key] - prev[key]
        return seconds if 0 <= seconds <= maximum + .001 else 0
    bed = diff("bed_s", rest)
    moving = diff("moving_s", awake)
    focus = diff("focus_s", awake - moving)
    if "satiety" in st["enabled"]:
        d = channel(st, "satiety")
        if "water" in now["usable"]:
            d.setdefault("water", 85)
        if all("water" in sample["usable"] for sample in (prev, now)):
            d["water"] = bounded(d.get("water", 85) - (awake + moving * .5) * st["rates"]["satiety"]/3600)
    if "energy" in st["enabled"]:
        d = channel(st, "energy")
        d["strain"] = bounded(d.get("strain", 0) + (awake + moving + focus * 1.5 - rest*4)/600)
        if rest > 0:
            if now["at"] - rest - d.get("ended", 0) > 660 or d.get("gap", 0) >= 120 or d.get("session") != now["session"]:
                d.update(rest=0, bed=0, interruptions=0)
            elif d.get("gap",0) > 0:
                d["interruptions"] = d.get("interruptions", 0)+1
            d.update(session=now["session"], gap=0, rest=d.get("rest", 0)+rest,
                     bed=d.get("bed", 0)+bed, ended=now["at"])
        else:
            d["gap"] = d.get("gap", 0) + awake
    if "cleanliness" in st["enabled"]:
        d = channel(st, "cleanliness")
        wear = (awake + moving * 2) * st["rates"]["cleanliness"]/3600
        d["hands"] = bounded(d.get("hands", 85) - 2*wear)
        d["clothes"] = bounded(d.get("clothes", 85) - wear)
    return bed, moving, focus


def record(st, key, kind, ev):
    if not enabled(st):
        return
    d = channel(st, key)
    if kind == "eat":
        groups = ev.get("meal_groups")
        d["meals"] = (d.get("meals", []) + [dict(
            at=ev["ended"], groups=[g for g in GROUPS if isinstance(groups, list) and g in groups])])[-6:]
    elif kind in ("water_sip", "tea_sip", "cup_sip"):
        d["water"] = bounded(d.get("water", 85) + (12 if kind == "cup_sip" else 30))
        d["drink"] = ev["ended"]
    elif kind in ("wash_hands", "shower", "bath_soak"):
        d["hands"] = 100
    elif kind == "wear_look":
        d["clothes"] = 100
    elif kind == "tidy_keepsake":
        d.setdefault("tidied", {})[ev["room_id"]] = ev["ended"]
        d["tidied"] = dict(list(d["tidied"].items())[-32:])


def present(st, now, live):
    details = {}
    for key, d in st.get("details", {}).items():
        if key not in st["enabled"]:
            continue
        visible = {}
        for k in ("strain", "water", "hands", "clothes"):
            if k in d:
                visible[k] = round(d[k], 1)
        if key == "energy":
            hour = now.hour
            night = hour >= 23 or hour < 6
            visible["sleepiness"] = round(bounded((100-st["values"][key])*.7 + d.get("strain", 0)*.3
                                                  + (15 if night else 5 if 13 <= hour < 15 else 0)), 1)
            if d.get("rest") and 0 <= now.timestamp()-d["ended"] < 86400:
                visible["interruptions"] = d.get("interruptions", 0)
                visible["support"] = "床上" if d["bed"] >= .95*d["rest"] else "原地" if not d["bed"] else "混合"
                visible["recovery_per_hour"] = round(12 + 2*d["bed"]/d["rest"], 1)
                visible.update(rest_minutes=round(d["rest"]/60), bed_minutes=round(d["bed"]/60))
        if key == "satiety":
            visible["fullness"] = "很饱" if st["values"][key] >= 95 else "一般" if st["values"][key] >= 60 else "有空腹感"
            meals = [m for m in d.get("meals", []) if timedelta(0) <= now-datetime.fromisoformat(m["at"]) < timedelta(days=1)]
            if meals:
                visible["meal_minutes_ago"] = int((now-datetime.fromisoformat(meals[-1]["at"])).total_seconds()/60)
            visible["food_groups"] = [g for g in GROUPS if any(g in m["groups"] for m in meals)]
        if key == "cleanliness":
            tidied = d.get("tidied", {}).get(live.get("active_room_id"))
            if tidied:
                visible["table_tidied"] = tidied
        if visible:
            details[key] = visible
    st["readings"] = details
    return details


def environment(payload, live, when):
    """Room-local simulation, not microphone, hardware or real weather data."""
    rid = live.get("active_room_id")
    home = payload.get("facilities") or {}
    if not rid or not home.get("outside"):
        return {}
    outside, textiles, side = home["outside"], home.get("textiles", {}), home.get("bedside", {})
    here = [f for f in home.get("fixtures", []) if f.get("room_id") == rid]
    lamps = [side.get("lamps", {}).get(f["uid"]) for f in here if f.get("role") == "bedside"]
    window = any(f.get("role") == "sill" for f in here)
    daylight = 7 <= datetime.fromisoformat(when).hour < 18
    lit = any(f.get("lit") is True for f in here) or "阅读" in lamps
    light = "灯光" if lit else "日光" if daylight and window else "柔光" if "微光" in lamps or daylight else "昏暗"
    wet = outside.get("weather") in ("雨", "雪")
    sound = "雨声" if window and outside.get("weather") == "雨" else "安静"
    if live.get("activity_in_progress") and live.get("current_pose") in ("cook","wash_food","computer_type"):
        sound = "操作声"
    blanket = textiles.get("blanket", {}).get("at") == "身上"
    temp = {"冬":19, "春":22, "夏":27, "秋":21}.get(outside.get("season"), 22)
    temp += int(daylight and window and not wet) - int(wet and window) + 2*int(blanket)
    free = home.get("keepsakes", {}).get("free", {})
    tables = [free[f["uid"]] for f in here if f.get("uid") in free]
    occupied = sum(2-len(row) for row in tables)
    seat = live.get("current_pose") in ("sleep", "lounge_sit", "tea_sip", "water_sip", "table_sit", "read")
    reading = live.get("current_pose") in ("read","paint","diary_write")
    cost = 5*max(0, 20-temp, temp-26) + 10*int(reading and light == "昏暗")
    cost += 8*int(sound == "操作声") + 5*int(bool(tables) and not any(tables))
    return dict(room=rid, simulation=True, warmth=temp, light=light, sound=sound, seated=seat,
                blanket=blanket, surfaces=len(tables), occupied=occupied,
                free_percent=round(100-50*occupied/len(tables)) if tables else None, comfort=bounded(90 + 5*int(seat) - cost))


def attach(ticket, payload, live):
    if not ticket or ticket.get("view", {}).get("mode") != "living":
        return
    view = ticket["view"]
    if "cleanliness" in view.get("tracking", ()):
        context = environment(payload, live, ticket["when"])
        if context:
            ticket["environment"] = context
            view["environment"] = context.copy()
