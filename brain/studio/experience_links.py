"""Private, bounded links between displayed observations and explicit choices."""
import json


def readbacks(base):
    try:
        ledger = json.loads((base / ".home_life" / "ledger.json").read_text(encoding="utf-8"))
        return ledger if isinstance(ledger, dict) else {}
    except (OSError, ValueError):
        return {}


def bind_choices(plan, payload):
    """Snapshot only the facts explicitly cited from this exact input."""
    facts = payload.get("recent_room_facts") or {}
    offered = {f["event_id"]: f for f in facts.get("relevant_memories", [])
               if isinstance(f, dict) and f.get("event_id")}
    requested = plan.get("cited_event_ids")
    ids = list(dict.fromkeys(e for e in requested if isinstance(e, str) and e))[:8] if isinstance(requested, list) else []
    citations = []
    for eid in ids:
        f = offered.get(eid)
        if not f:
            continue
        citations.append({k: f[k] for k in (
            "event_id", "home_id", "object_id", "actual", "status", "outcome", "effect",
            "sources", "result_recorded", "readback_at", "readback_conflict"
        ) if k in f})
    suggestions = payload.get("deferred_suggestions") or []
    suggestion_id = plan.get("suggestion_id")
    matched = any(isinstance(s, dict) and suggestion_id in (s.get("id"), s.get("suggestion_id"),
                  s.get("decision_id")) for s in suggestions) if isinstance(suggestion_id, str) and suggestion_id else False
    return {"cited_facts": citations, "unavailable_count": len(ids)-len(citations),
            "suggestion_id": suggestion_id if matched else "", "source": "explicit_reference"}


def add_readback_context(base, memories):
    # Prior verified storage is distinct from a new retrieval. Never import absent
    # facts from this index or expose NAS record IDs in the planner.
    ledger = readbacks(base)
    lookup = {}
    for batch in ledger.get("verified_batches", []) or []:
        if not isinstance(batch, dict):
            continue
        for fact in batch.get("facts", []):
            if isinstance(fact, dict) and fact.get("event_id"):
                lookup[fact["event_id"]] = (batch, fact)
    for fact in memories:
        if fact.get("event_id") not in lookup:
            continue
        batch, old = lookup[fact["event_id"]]
        keys = ("object_id", "actual", "status", "outcome", "effect")
        if (fact.get("home_id") and fact["home_id"] != batch.get("home_id")) or any(
                old.get(k) and fact.get(k) and old[k] != fact[k] for k in keys):
            fact["readback_conflict"] = True
        else:
            fact["readback_at"] = batch.get("at", "")
    return [{k: c[k] for k in ("at","home_id","decision","wish_id") if k in c}
            for c in (ledger.get("wish_choices") or [])[-5:] if isinstance(c, dict)]
