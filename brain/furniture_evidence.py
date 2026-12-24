"""Read-only joins for installed furniture. Keep private contents out of the report."""
from collections import Counter

FUNCTIONS = {
    "table": {"place_keepsake", "use_keepsake", "pack_keepsake", "tidy_keepsake"},
    "cabinet": {"put", "take", "shelve_bowl", "fetch_bowl", "open_drawer", "close_drawer",
                "open_door", "close_door"},
    "seat": {"sit", "seat_read"},
    "display": {"show", "take"},
    "lamp": {"switch_on", "switch_off"},
}


def unique_events(events):
    """Identical retransmissions are fine. Contradictory terminal events have no winner."""
    by_decision, owners, conflicts = {}, {}, set()
    for e in events:
        did, eid = e.get("decision_id"), e.get("event_id")
        if not isinstance(did, str) or not did or not isinstance(eid, str) or not eid:
            continue
        if owners.setdefault(eid, did) != did:
            conflicts.update((did, owners[eid]))
        if by_decision.setdefault(did, e) != e:
            conflicts.add(did)
    return {d: e for d, e in by_decision.items() if d not in conflicts}, conflicts


class FurnitureEvidence:
    def __init__(self):
        self.designs = {}
        self.bindings = {}
        self.by_token = {}
        self.counts = Counter()
        self.credited = set()

    def workshop(self, h, installs, natural):
        o = h.get("outcome") or {}
        did, ts = h["decision_id"], h["timestamp"]
        status = h.get("execution_status")
        if not natural or not isinstance(o, dict):
            return False
        if status == "workshop_make" and o.get("design_version") and isinstance(o.get("source_sha256"), str):
            self.designs[o.get("design_id")] = (o["design_version"], o["source_sha256"][:16], ts, did)
        if status not in ("workshop_apply", "workshop_undo") or o.get("verified") is not True:
            return False
        room = o.get("room_id")
        if (not isinstance(room, str) or not room or o.get("layout_verified") is not True
                or not isinstance(o.get("placements", []), list) or not isinstance(o.get("removed_items", []), list)):
            return False
        entered = False
        for item in o.get("removed_items", []):
            if isinstance(item, str):
                installs.pop((room, item), None)
        for p in o.get("placements", []):
            if not isinstance(p, dict) or not isinstance(p.get("item_id"), str):
                continue
            item, uid, token = p.get("item_id"), p.get("piece_id"), p.get("install_id")
            sha, role = p.get("source_sha256"), p.get("purpose")
            key = room, item
            prior = installs.pop(key, None)
            if not all(isinstance(x, str) and x for x in (item, uid, token, sha, role)) or role not in FUNCTIONS:
                continue
            signature = (room, item, uid, sha, role)
            proof = self.by_token.get(token)
            if status == "workshop_undo":
                if proof and proof[0] == signature:
                    installs[key] = (sha, proof[1])
                    self.bindings[proof[1], room, item] = (token, uid, role, ts)
                continue
            if proof:
                continue
            made = self.designs.get(p.get("design_id"))
            if p.get("design_id"):
                if not made or made[:2] != (p.get("design_version"), sha) or made[2] >= ts:
                    continue
            elif not (prior and prior[0] == sha and p.get("retrofit") is True):
                continue
            self.by_token[token] = (signature, did)
            self.bindings[did, room, item] = (token, uid, role, ts)
            installs[key] = (sha, did)
            entered = True
        return entered

    def classify(self, h, e, deploy, installed_at):
        o = h.get("outcome") or {}
        item, room = e["object_id"], e["room_id"]
        bound = self.bindings.get((deploy, room, item))
        ts = h["timestamp"]
        if not installed_at or ts <= installed_at or (bound and ts <= bound[3]):
            return "out_of_order"
        if o.get("room_id", room) != room or o.get("item_id", item) != item:
            return "wrong_target"
        if bound:
            token, uid, role, _ = bound
            for record in (o, e):
                if (record.get("install_id"), record.get("piece_id")) != (token, uid):
                    return "stale_installation"
        elif e.get("install_id") or o.get("install_id"):
            return "unknown_installation"
        op = e.get("facility_op")
        if not op and e["actual"] == "inspect_low":
            return "inspection" if not o.get("facility_op") else "missing_effect"
        if e.get("contact") is not True:
            return "unknown_contact"
        if op or o.get("facility_op") or bound:
            if not op or op != o.get("facility_op") or o.get("interaction_mode") != e["actual"]:
                return "missing_effect"
            if o.get("fixture_visible") is False or o.get("facility_checked") is False:
                return "unconfirmed_option"
            if bound and (not isinstance(op, str) or op not in FUNCTIONS[role]):
                return "other_interaction"
            if e.get("effect_verified") is not True or e.get("facility_uid") != o.get("piece_id") or not bound:
                return "missing_effect"
        elif e["actual"] not in ("sit", "read", "work", "sleep", "paint"):
            return "other_interaction"
        return "functional"
