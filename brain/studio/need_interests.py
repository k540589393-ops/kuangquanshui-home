"""Private, optional interpretation. No schedule or behavior policy lives here."""
from datetime import datetime

from . import need_details as details

# Values are self-reports only. A null entry withdraws a prior description.
FACETS = {
    "company": ("solitude", "closeness", "security", "belonging"),
    "fun": ("curiosity", "inspiration", "achievement", "learning", "boredom"),
    "cleanliness": ("comfort",),
}
GUIDE = """
life_needs.experience 是近期真实活动种类、次数和同类重复情况，growth 只摘要已有练习、兴趣和可用创作尝试。不代表心情、目标或完成度。独处无惩罚。
如想描述感受，可选 needs.feel，单项 0 到 100 表示强度，null 清掉。solitude 想独处、closeness 想有人陪、security 安心、belonging 归属、curiosity 好奇、inspiration 灵感、achievement 成就感、learning 求知、boredom 厌倦、comfort 舒适。仅自己评价，短时保留。
可选 needs.pursuit 仅标记 initiative.active 中一个已有便笺 id 作为自己想长期回看的事，空串移除。暂停或删除就不再展示。不建任务，不改变优先级，不需要采取行动。
"""


def remember(st, event, keys):
    kind = event["kind"]
    for key in keys:
        d = details.channel(st, key)
        items = d.setdefault("activities", [])
        items.append([event["timestamp"], kind])
        del items[:-64]


def describe(st, now):
    result = {}
    for key in FACETS:
        if key not in st["enabled"]:
            continue
        d = st.get("details", {}).get(key, {})
        row = {}
        events = [kind for at, kind in d.get("activities", [])
                  if 0 <= (now-datetime.fromisoformat(at)).total_seconds() < 86400]
        if events:
            bucket = lambda x: "cat" if x.startswith("cat_") else x
            last = bucket(events[-1])
            run = 0
            for kind in reversed(events):
                if bucket(kind) != last:
                    break
                run += 1
            row.update(last=events[-1], repeated=run, count=len(events),
                       variety=len({bucket(k) for k in events}))
            if key == "company":
                row["forms"] = {k:events.count(k) for k in ("dialogue","together","cat_response","play","meeting")
                                if k in events}
            elif key == "fun":
                row["recent_kinds"] = list(dict.fromkeys(reversed(events)))[:4]
        own = d.get("self", {})
        for field in list(own):
            v, at = own[field]
            if not 0 <= (now-datetime.fromisoformat(at)).total_seconds() < 86400:
                del own[field]
            else:
                row.setdefault("self", {})[field] = v
        if row:
            result[key] = row
    # The local card only reads counts, never the contents of a reflection.
    st["experience"] = {k:{f:v for f,v in row.items() if f in ("count","variety","repeated")} for k,row in result.items()}
    return result


def offer(ticket, payload):
    """Called only inside the private main-model context with existing initiative permission."""
    if not ticket or ticket.get("view", {}).get("mode") != "living":
        return
    view = ticket["view"]
    if "fun" not in view["tracking"]:
        return
    initiative = payload.get("initiative", {})
    personal = initiative.get("personal", {})
    if not personal:
        return
    active = [entry["id"] for entry in initiative.get("active", []) if isinstance(entry.get("id"), str)]
    ticket["active_notes"] = active
    growth = dict(practice=personal["practice"],
                  interests=sum(e.get("kind") == "interest" and e.get("phase") != "resting"
                                for e in personal["entries"]),
                  stations=len(initiative.get("trials", {}).get("stations", [])))
    if ticket.get("pursuit") in active:
        note = next(entry for entry in initiative["active"] if entry["id"] == ticket["pursuit"])
        growth["pursuit"] = dict(id=note["id"], revisit_days=len(note.get("days", [])),
                                 remaining=len(note.get("steps", [])))
    # These are current opportunities, not proof of doing something or of liking it.
    growth["familiar_objects"] = sum(entry.get("kind") == "object" and entry.get("present") is True
                                     for entry in personal["entries"])
    view["growth"] = growth
    ticket["counts"] = dict(interests=growth["interests"], skills=len(growth["practice"]),
                            stations=growth["stations"])


def update(st, choice, ticket):
    if not details.enabled(st):
        return
    if "fun" in st["enabled"] and choice.get("pursuit") == "":
        details.channel(st, "fun").pop("pursuit", None)
    if "fun" in st["enabled"] and "active_notes" in ticket:
        d = details.channel(st, "fun")
        d["growth"] = ticket["counts"]
        if d.get("pursuit") not in ticket["active_notes"] or choice.get("pursuit") == "":
            d.pop("pursuit", None)
        if choice.get("pursuit") in ticket["active_notes"]:
            d["pursuit"] = choice["pursuit"]
    report = choice.get("feel")
    if not isinstance(report, dict):
        return
    for key, fields in FACETS.items():
        if key not in st["enabled"]:
            continue
        for field in fields:
            if field not in report:
                continue
            value = report[field]
            store = details.channel(st, key).setdefault("self", {})
            if value is None:
                store.pop(field, None)
            elif type(value) in (float, int) and 0 <= value <= 100:
                store[field] = [round(value, 1), ticket["when"]]
