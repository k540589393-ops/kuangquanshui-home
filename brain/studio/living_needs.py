"""Private simulation. No scheduler, action scoring, messages, or inferred consent."""
import datetime as dt
import hashlib
import json

from . import need_body as body, need_interests
from . import need_experiences as experiences

GUIDE = """
当前为生活模拟。levels 是当前满足度估算，feelings 是参考体感，不等同于你的自评或指令。身体每轮可见，均可忽略。
乐趣和陪伴从中性 50 起，按真实经历小幅变化。刚保存的画、阅读、猫的回应、双方交流与共处等只计一次。同一类短时间重复减弱。
你有最终解释权。可用 needs.ratings 自评，或对本轮 experiences 用反馈修正估算。participate 可随时暂停或恢复任一项，[] 全停。
"""
LABELS = {
    "satiety": ("很饿", "有些饿", "饱足"),
    "energy": ("疲惫", "有点累", "有精神"),
    "cleanliness": ("身体有些黏", "不太清爽", "清爽"),
    "fun": ("兴致低", "平常", "兴致好"),
    "company": ("陪伴感低", "平常", "有陪伴感"),
}


def initial(st, policy, old):
    # 'enabled' here describes simulation channels. Never write to the old opt-in file.
    allowed = policy["allowed"]
    previous = old.get("enabled", [])
    if not isinstance(previous, list) or not set(previous).issubset(LABELS):
        raise ValueError("invalid previous selection")
    if previous or old.get("values") or old.get("selection_explicit"):
        allowed = [key for key in allowed if key in previous]
    st["enabled"] = allowed.copy()
    st["origin"] = "environment"
    for k in allowed:
        v = old.get("values", {}).get(k, 85 if k in body.RATES else 50)
        if not body.number(v) or not 0 <= v <= 100:
            raise ValueError("invalid prior value")
        st["values"][k] = v
        if k in body.RATES:
            rate = old.get("rates", {}).get(k)
            if body.number(rate) and 0 <= rate <= 20:
                st["rates"][k] = rate
    st["offered"] = not allowed


def overlap(base, since, now):
    path = base / ".company/session.json"
    try:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            return None
        prefix, _, tail = raw.partition(b",")
        if prefix != b'{"_checksum":"' + hashlib.sha256(b"{" + tail).hexdigest().encode() + b'"':
            return None
        doc = json.loads(raw)
        if (doc.get("state") not in ("joined", "left", "ended", "expired", "interrupted")
                or doc.get("version") != 1 or not isinstance(doc.get("id"), str) or not doc["id"]
                or not all(body.number(doc.get(k)) for k in ("duration", "until"))):
            return None
        joined = dt.datetime.fromisoformat(doc["joined"])
        elapsed = doc["duration"]/1000
        if not (dt.datetime.fromisoformat(since) <= joined <= now
                and 300 <= elapsed <= min(7200, (now-joined).total_seconds()+2, doc["until"]-joined.timestamp()+2)):
            return None
        return {"token": hashlib.sha256(("together:"+doc["id"]).encode()).hexdigest(),
                "kind": "together", "timestamp": (joined+dt.timedelta(minutes=5)).isoformat()}
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None


def sample(base, st, now, events, awake):
    # A positive after-effect can soften with awake time. No penalty for solitude.
    for key in ("fun", "company"):
        if key in st["enabled"] and st["values"][key] > 50:
            st["values"][key] = max(50, st["values"][key] - awake/1800)
    if "company" in st["enabled"]:
        shared = overlap(base, st["since"]["company"], now)
        if shared and shared['token'] != st.get('last_shared'):
            events.append(shared)
    processed = st.setdefault("credited", {})
    last = st.setdefault("last_kind", {})
    offered = []
    for event in sorted(events, key=lambda e: e["timestamp"]):
        kind, token = event["kind"], event["token"]
        if token in processed:
            continue
        bucket = "cat" if kind.startswith("cat_") else kind
        when = dt.datetime.fromisoformat(event["timestamp"])
        age = (when - dt.datetime.fromisoformat(last.get(bucket, "1970-01-01T00:00:00"))).total_seconds()
        weight = 1 if age >= 1800 else .25 if age >= 600 else 0
        changes = {}
        for key, gain in experiences.effects(kind, {"enjoyed":True, "felt_connected":True}).items():
            if key not in st["enabled"] or event["timestamp"] < st["since"][key]:
                continue
            before = st["values"][key]
            st["values"][key] = body.bounded(before + gain * weight * .5)
            changes[key] = st["values"][key] - before
        need_interests.remember(st, event, changes)
        if age >= 0:
            last[bucket] = event["timestamp"]
        processed[token] = event["timestamp"]
        if kind == "together":
            st["last_shared"] = token
        offered.append(dict(event, estimate=changes))
    st["credited"] = dict(list(processed.items())[-512:])
    return offered


def view(st):
    levels = {k:round(st["values"][k],1) for k in st["enabled"]}
    feelings = {k:LABELS[k][0 if v < 30 else 1 if v < 60 else 2] for k,v in levels.items()}
    return dict(levels=levels, feelings=feelings, mode="living")
