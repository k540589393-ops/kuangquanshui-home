"""Turn completed autonomous activity into verified Mem0 episodes and new goals."""

import datetime as dt
import hashlib
import http.client
import json
import os
import plistlib
import re
import subprocess
import tempfile
from collections import Counter
from difflib import SequenceMatcher

import room_memory as memory

KIND = "home_experience"
SOURCE = "kuangquanshui-home"
ACTIONS = {
    **memory.ITEMS,
    "computer": "在电脑桌前整理思路",
    "giant_fish_tank": "看鱼",
    "storage_box": "看储物箱",
    "photo_wall": "看照片墙",
    "souvenir_shelf": "看纪念品",
    "stove": "在灶台做饭",
    "kitchen_sink": "清洗食材",
    "dining_table": "在餐桌用餐",
    "washbasin": "洗手",
    "shower": "个人时间",
    "toilet": "个人时间",
    "archive_cabinet": "查看档案柜",
    "lounge_sofa": "查看海盐长沙发",
    "reading_sofa": "查看双人沙发",
    "paint_bench": "查看调色工作台",
    "display_case": "查看鲸鱼模型展台",
    "tool_wall": "查看工具台",
    "wardrobe": "查看衣柜",
    "fridge": "查看冰箱",
    "linen_rack": "查看浴巾架",
}
ERRORS = (
    ValueError,
    OSError,
    LookupError,
    TypeError,
    http.client.HTTPException,
    plistlib.InvalidFileException,
    subprocess.SubprocessError,
)


def save(path, data):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", delete=False
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_EXCLUDED_ARCHIVE_SOURCES = frozenset({"test", "isolated_test", "manual", "visitor", "external"})
_FACTUAL_SHORT_STATUSES = frozenset({"partial", "interrupted", "failed"})
_FACTUAL_SHORT_OUTCOMES = frozenset({"out_of_range", "blocked", "interrupted", "contact_failed", "partial"})


def _is_valid_item_id(item_id) -> bool:
    return isinstance(item_id, str) and bool(_SAFE_ID_RE.fullmatch(item_id))


def _action_label(item_id: str) -> str:
    if item_id in ACTIONS:
        return ACTIONS[item_id]
    return f"查看自制物件({item_id})"


def private_activity(e) -> bool:
    """Cover renamed fixtures and older records without an item type."""
    return isinstance(e, dict) and any(
        e.get(k) in ("shower", "toilet", "use_toilet")
        for k in ("item", "item_id", "object_id", "item_type", "actual", "requested",
                  "target_item", "target_item_id", "interaction_mode", "current_item_id", "current_pose"))


def _is_excluded_source(e: dict) -> bool:
    if private_activity(e):
        return True
    if e.get("is_test") or e.get("test"):
        return True
    src = str(e.get("source", "")).strip().lower()
    return src in _EXCLUDED_ARCHIVE_SOURCES


def _is_factual_short_event(e: dict) -> bool:
    if str(e.get("status", "")).strip().lower() in _FACTUAL_SHORT_STATUSES:
        return True
    if e.get("contact") is False:
        return True
    if str(e.get("outcome", "")).strip().lower() in _FACTUAL_SHORT_OUTCOMES:
        return True
    if str(e.get("interrupt_reason", "")).strip():
        return True
    return False


def _sanitize_fact(e: dict) -> dict:
    """Build a privacy-safe grounded fact record without raw thought text."""
    item = str(e.get("item") or e.get("object_id") or "").strip()
    fact = {
        "item": item,
        "object_id": str(e.get("object_id") or item).strip(),
    }
    for k in (
        "event_id",
        "source",
        "decision_id",
        "requested",
        "actual",
        "interaction_mode",
        "outcome",
        "status",
        "effect",
        "interrupt_reason",
        "started",
        "ended",
        "evidence",
    ):
        v = e.get(k)
        if isinstance(v, str) and v.strip():
            fact[k] = v.strip()[:80]
    for k in ("target", "landed"):
        v = e.get(k)
        if isinstance(v, (list, tuple)) and len(v) == 2:
            fact[k] = [v[0], v[1]]
    if "contact" in e:
        c = e.get("contact")
        if isinstance(c, bool):
            fact["contact"] = c
        elif isinstance(c, str) and c.strip():
            fact["contact"] = c.strip()[:32]
    return fact


def _fact_sentence(fact: dict) -> str:
    """Generate a strictly factual, non-directive sentence from verified execution fields."""
    item = fact.get("item") or fact.get("object_id") or ""
    label = _action_label(item) if item else "物件"
    status = str(fact.get("status", "")).lower()
    outcome = str(fact.get("outcome", "")).lower()
    contact = fact.get("contact")
    requested = str(fact.get("requested") or fact.get("interaction_mode") or "")
    actual = str(fact.get("actual") or "")
    interrupt_reason = str(fact.get("interrupt_reason") or "")

    if status == "interrupted" or outcome == "interrupted" or interrupt_reason:
        return f"在{item}处尝试{requested or label}时中途被打断（{interrupt_reason or 'interrupted'}）。"
    if contact is False or outcome in ("out_of_range", "blocked", "contact_failed") or status == "partial":
        detail = outcome or status or "未接触"
        if actual and actual != requested:
            return f"走到{item}附近尝试{requested or label}，因{detail}未能接触，实际为{actual}。"
        return f"走到{item}附近尝试{requested or label}，结果{detail}，未发生实际接触。"
    if contact is True:
        return f"与{item}互动（{requested or label}）时确认发生了实际接触。"
    if outcome == "reached" and requested:
        return f"到达{item}并完成了{requested}。"
    return ""


def read_events(path, offset, seen_event_ids=None):
    # Godot only appends. Never advance a cursor over a line still being written.
    entries = []
    seen = set(seen_event_ids) if seen_event_ids is not None else set()
    with path.open("rb") as f:
        f.seek(offset)
        while True:
            raw = f.readline()
            if not raw.endswith(b"\n"):
                break
            try:
                e = json.loads(raw)
                if not isinstance(e, dict):
                    offset = f.tell()
                    continue
                item = str(e.get("item") or e.get("object_id") or "").strip()
                end_str = e.get("ended") or e.get("started")
                start_str = e.get("started") or end_str
                end = dt.datetime.fromisoformat(end_str)
                start = dt.datetime.fromisoformat(start_str)
                dur = (end - start).total_seconds()
                eid = str(e.get("event_id", "")).strip()
                if (
                    _is_valid_item_id(item)
                    and end.date().isoformat() == path.stem
                    and not _is_excluded_source(e)
                    and (dur >= 5 or _is_factual_short_event(e))
                ):
                    if eid and eid in seen:
                        offset = f.tell()
                        continue
                    if eid:
                        seen.add(eid)
                    if "item" not in e:
                        e = {**e, "item": item}
                    entries.append(e)
            except (ValueError, KeyError, TypeError):
                continue
            offset = f.tell()
    return entries, offset


def load_recent_local_experiences(root, today_iso, limit=8):
    """Read recent local grounded facts directly from data/.home_life before or without Mem0 sync."""
    if not root.exists():
        return []
    try:
        today_d = dt.date.fromisoformat(str(today_iso)[:10])
    except ValueError:
        today_d = dt.date.today()
    days = [
        (today_d - dt.timedelta(days=1)).isoformat(),
        today_d.isoformat(),
    ]
    seen_ids = set()
    collected = []
    for day in days:
        p = root / f"{day}.jsonl"
        if not p.exists():
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw in lines:
            raw = raw.strip()
            if not raw:
                continue
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            if (not isinstance(e, dict) or private_activity(e) or e.get("visibility") == "private"
                    or e.get("record_eligible") is False or any(e.get(k) for k in
                    ("is_test", "test", "isolated", "private_period", "deleted", "retracted"))):
                continue
            src = str(e.get("source", "")).strip().lower()
            if src in ("test", "isolated_test"):
                continue
            eid = str(e.get("event_id", "")).strip()
            if eid:
                if eid in seen_ids:
                    continue
                seen_ids.add(eid)
            fact = _sanitize_fact(e)
            if not fact.get("item"):
                continue
            sentence = _fact_sentence(fact)
            if sentence:
                fact["fact_summary"] = sentence
            collected.append(fact)
    return collected[-limit:]


def load_open_questions(root, limit=5):
    p = root / "open_questions.jsonl"
    if not p.exists():
        return []
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                if isinstance(row, dict) and row.get("question"):
                    out.append(row)
            except ValueError:
                continue
    except OSError:
        return []
    return out[-limit:]


def save_open_question(root, record):
    root.mkdir(parents=True, exist_ok=True)
    p = root / "open_questions.jsonl"
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def make_batch(root, ledger, now):
    today = now.date().isoformat()
    seen_ids = set(ledger.get("seen_event_ids", []) or [])
    for path in sorted(root.glob("????-??-??.jsonl")):
        day = path.stem
        if day > today:
            continue
        start = ledger.get("offsets", {}).get(day, 0)
        events, end = read_events(path, start, seen_event_ids=seen_ids)
        if not events:
            continue
        if day == today:
            if start and now.timestamp() - ledger.get("sent_at", 0) < 7200:
                continue
            if (
                not start
                and len(events) < 4
                and (now - dt.datetime.fromisoformat(events[0]["ended"])).total_seconds() < 7200
            ):
                continue
        counts = Counter(e["item"] for e in events)
        topics = list(
            dict.fromkeys(e.get("topic") for e in events if e.get("topic") in memory.TOPICS)
        )
        related = sorted({e.get("wish_id") for e in events if e.get("wish_id") in memory.WISH_MAP})
        fact_records = [_sanitize_fact(e) for e in events]
        event_ids = [f["event_id"] for f in fact_records if f.get("event_id")]
        identity = hashlib.sha256(
            json.dumps([day, start, end, events], sort_keys=True).encode()
        ).hexdigest()[:24]
        period = events[0]["started"][11:16] + "至" + events[-1]["ended"][11:16]
        phrases = [_action_label(k) + (f"（{n}次）" if n > 1 else "") for k, n in counts.items()]
        content = f"{day} {period}，我在自己的体素小屋里" + "、".join(phrases) + "。"
        fact_clauses = list(dict.fromkeys(_fact_sentence(f) for f in fact_records if _fact_sentence(f)))
        if fact_clauses:
            content += "".join(fact_clauses[:4])
        if topics:
            content += "这些活动让我想起了" + "、".join(topics) + "。"
        if related:
            content += (
                "当时惦记的小打算有" + "、".join(memory.WISH_MAP[w][0] for w in related) + "。"
            )
        meta = {
            "kind": KIND,
            "source": SOURCE,
            "visibility": "local",
            "day": day,
            "home_id": "home-" + identity,
            "activities": json.dumps(counts, sort_keys=True),
            "themes": json.dumps(topics, ensure_ascii=False),
            "facts": json.dumps(fact_records, ensure_ascii=False, sort_keys=True),
            "event_ids": json.dumps(event_ids, ensure_ascii=False),
            "event_count": len(events),
            "start_time": events[0]["started"],
            "end_time": events[-1]["ended"],
        }
        return {"end": end, "meta": meta, "text": content, "event_ids": event_ids}
    return None


def lookup(request, batch):
    meta = batch["meta"]
    rows = request(
        "/search",
        {
            "user_id": "muika",
            "query": batch["text"],
            "top_k": 3,
            "filters": {"kind": KIND, "source": SOURCE, "home_id": meta["home_id"]},
        },
    )["results"]
    if not isinstance(rows, list):
        raise TypeError("Unexpected Mem0 search")
    if not rows:
        return None
    for row in rows:
        m = row.get("metadata") or {}
        if (
            row.get("id")
            and row.get("user_id") == "muika"
            and row.get("role") == "assistant"
            and row.get("memory") == batch["text"]
            and all(m.get(k) == v for k, v in meta.items())
            and not any(m.get(k) for k in ("retracted", "deleted", "test", "is_test"))
        ):
            return row
    raise ValueError("Mem0 readback mismatch")


def deliver(request, batch, live, persist):
    # Reconcile first, including after timeout/interrupted local acknowledgement.
    row = lookup(request, batch)
    if not row:
        if batch.get("accepted"):
            raise ValueError("Awaiting visibility of accepted write")
        if not live():
            raise ValueError("Not in live room")
        request(
            "/memories",
            {
                "user_id": "muika",
                "messages": [{"role": "assistant", "content": batch["text"]}],
                "infer": False,
                "metadata": batch["meta"],
            },
        )
        batch["accepted"] = True
        persist()
        row = lookup(request, batch)
    if not row:
        raise ValueError("No readback yet")
    return row


def eligibility_status(state, day):
    """Distinguish auto-batch model budget / archival throttle from character choice.
    Budget limits NEVER mean Kuangquanshui declined or abandoned a wish."""
    home = [w for w in state.get("wishes", []) if str(w.get("id", "")).startswith("home_")]
    if any(w.get("created_at") == day or w.get("id") == "home_" + day for w in home):
        return {
            "eligible": False,
            "category": "policy_daily_limit",
            "limit_kind": "auto_batch_cost_and_cadence_throttle",
            "represents_character_will": False,
        }
    if sum(w.get("status") == "active" for w in home) >= 3:
        return {
            "eligible": False,
            "category": "policy_active_cap",
            "limit_kind": "auto_batch_cost_and_cadence_throttle",
            "represents_character_will": False,
        }
    return {
        "eligible": True,
        "category": "allowed",
        "limit_kind": "none",
        "represents_character_will": False,
    }


def eligible(state, day):
    return eligibility_status(state, day)["eligible"]


def _parse_meta_facts(meta: dict) -> list[dict]:
    raw = meta.get("facts")
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)]
        except ValueError:
            pass
    return []


def propose(row, state, day):
    meta = row["metadata"]
    counts = json.loads(meta["activities"])
    themes = json.loads(meta["themes"])
    facts = _parse_meta_facts(meta)
    available = {}
    for i in state["room_layout"]["items"]:
        iid = str(i.get("id", "")).strip()
        itype = str(i.get("type", "")).strip()
        if not _is_valid_item_id(iid) or str(i.get("binding", "")).startswith("nas"):
            continue
        if iid in memory.ITEMS and iid == itype:
            available[iid] = ACTIONS.get(iid, memory.ITEMS[iid])
        elif itype == "custom":
            available[iid] = str(i.get("name") or _action_label(iid))[:24]
    if not available or not counts or not all(_is_valid_item_id(k) for k in counts):
        raise ValueError("No matching activities")
    active_wishes = [
        {"id": str(w.get("id", "")), "title": str(w.get("title", ""))[:40]}
        for w in state.get("wishes", [])
        if isinstance(w, dict) and w.get("status", "active") == "active" and w.get("id")
    ]
    context = {
        "view": memory.view_context(state),
        "done": {k: [_action_label(k), int(n)] for k, n in counts.items()},
        "facts": facts,
        "topics": [t for t in themes if t in memory.TOPICS],
        "available": available,
        "active_wishes": active_wishes,
        "optional_decisions": ["add", "none", "question", "revise", "merge", "withdraw"],
        "avoid": [v[0] for v in memory.WISH_MAP.values()],
    }
    # Only the new goal/question/reason is free text. Evidence, ownership, targets and provenance are checked locally.
    proposal = memory.ask_persona(context, "wish")
    if not isinstance(proposal, dict):
        raise TypeError("Missing proposal object")

    decision = str(proposal.get("decision", "")).strip().lower()
    if not decision:
        if proposal.get("no_wish") is True:
            decision = "none"
        else:
            decision = "add"

    if decision == "none":
        reason = str(proposal.get("reason", "")).strip()[:80]
        return {
            "action": "none",
            "decision": "none",
            "choice_kind": "character_declined_new_wish",
            "reason": reason,
            "experience_id": meta["home_id"],
            "mem0_id": row["id"],
        }

    if decision == "question":
        q = str(proposal.get("question") or proposal.get("title") or "").strip()
        basis = str(proposal.get("basis", "")).strip()
        if (
            not re.fullmatch(r"[\u3400-\u9fff，、。！？《》「」“”一0-9 ]{4,48}", q)
            or re.search("发送|联系|上传|删除|购买|转账|发给|发布|下载|命令|密码|私信|通知|直播", q)
            or (basis and basis not in counts)
        ):
            raise ValueError("Unsupported open question")
        return {
            "action": "question",
            "decision": "question",
            "question": q,
            "basis": basis or next(iter(counts)),
            "day": day,
            "experience_id": meta["home_id"],
            "mem0_id": row["id"],
        }

    if decision in ("revise", "merge", "withdraw"):
        wid = str(proposal.get("wish_id") or proposal.get("id") or "").strip()
        active_ids = {w["id"] for w in active_wishes}
        if not wid or wid not in active_ids:
            raise ValueError("Unknown wish_id for revise/merge/withdraw")
        reason = str(proposal.get("reason", "")).strip()[:100]
        if decision == "withdraw":
            return {
                "action": "update",
                "decision": "withdraw",
                "id": wid,
                "status": "abandoned",
                "reason": reason or "经过最近的经历，暂时不想继续这个打算了。",
                "experience_id": meta["home_id"],
                "mem0_id": row["id"],
            }
        title = str(proposal.get("title", "")).strip()
        if decision == "merge" and not title:
            title = next((w["title"] for w in active_wishes if w["id"] == wid), "")
        if (
            not re.fullmatch(r"[\u3400-\u9fff，、。！？《》「」“”一0-9 ]{5,32}", title)
            or re.search("发送|联系|上传|删除|购买|转账|发给|发布|下载|命令|密码|私信|通知|直播", title)
        ):
            raise ValueError("Unsupported revised/merged title")
        return {
            "action": "update",
            "decision": decision,
            "id": wid,
            "title": title,
            "reason": reason or ("把新经历并入了这个正在进行的小打算。" if decision == "merge" else "结合最近的经历调整了这个小打算。"),
            "experience_id": meta["home_id"],
            "mem0_id": row["id"],
        }

    if not isinstance(proposal.get("title"), str):
        raise TypeError("Missing title")
    title = proposal["title"].strip()
    basis = proposal.get("basis")
    targets = proposal.get("targets")
    if (
        not re.fullmatch(r"[\u3400-\u9fff，、。！？《》「」“”一0-9 ]{5,32}", title)
        or re.search("发送|联系|上传|删除|购买|转账|发给|发布|下载|命令|密码|私信|通知|直播", title)
        or basis not in counts
        or not isinstance(targets, list)
        or not 1 <= len(targets) <= 3
        or len(set(targets)) != len(targets)
        or any(t not in available for t in targets)
    ):
        raise ValueError("Unsupported goal")
    for old in state["wishes"]:
        if SequenceMatcher(None, old["title"], title).ratio() >= 0.65:
            raise ValueError("Duplicate goal")
    reason = f"{meta['day']}在家时，我有{counts[basis]}次{_action_label(basis)}的经历，这个念头由此而来。"
    return {
        "action": "add",
        "id": "home_" + day,
        "title": title,
        "reason": reason,
        "source": "NAS Mem0 · 家中经历",
        "target_items": targets,
        "experience_id": meta["home_id"],
        "mem0_id": row["id"],
        "progress": 0.0,
    }


def sync(root, config, state, live, add, now):
    """Called under life_engine's interprocess lock. Store receipts before generating a wish."""
    if not (config.get("enabled") and config.get("write_home") and state.get("home_live")):
        return {
            "status": "off",
            "policy_reason": "write_home_or_mem0_disabled" if state.get("home_live") else "not_live",
        }, None
    root.mkdir(exist_ok=True, mode=0o700)
    path = root / "ledger.json"
    ledger = json.loads(path.read_text()) if path.exists() else {}

    def persist():
        save(path, ledger)

    today = now.date().isoformat()
    created = None
    status = "collecting"
    elig = eligibility_status(state, today)
    try:
        pending = ledger.get("pending") or make_batch(root, ledger, now)
        row = None
        if pending:
            ledger["pending"] = pending
            persist()
            row = deliver(memory.connect(config), pending, live, persist)
            meta = row["metadata"]
            ledger.setdefault("offsets", {})[meta["day"]] = pending["end"]
            seen_ids = list(dict.fromkeys(
                list(ledger.get("seen_event_ids", []) or []) + list(pending.get("event_ids", []) or [])
            ))[-500:]
            ledger.update(
                last_saved=now.isoformat(timespec="seconds"),
                sent_at=now.timestamp(),
                last_batch=pending,
                mem0_id=row["id"],
                seen_event_ids=seen_ids,
            )
            facts = [{k: f[k] for k in ("event_id", "object_id", "actual", "status", "outcome", "effect") if k in f}
                     for f in _parse_meta_facts(meta) if isinstance(f, dict) and f.get("event_id")]
            receipt = dict(home_id=meta["home_id"], mem0_id=row["id"], at=ledger["last_saved"], facts=facts)
            ledger["verified_batches"] = [b for b in ledger.get("verified_batches", [])
                                            if b.get("home_id") != meta["home_id"]][-99:] + [receipt]
            del ledger["pending"]
            persist()
            status = "verified"
        batch = ledger.get("last_batch")
        if (
            batch
            and config.get("generate_wishes")
            and elig["eligible"]
            and batch["meta"]["home_id"] != ledger.get("used_batch")
            and now.timestamp() >= ledger.get("next_attempt", 0)
            and 0 <= (now.date() - dt.date.fromisoformat(batch["meta"]["day"])).days <= 1
        ):
            ledger["next_attempt"] = now.timestamp() + 3600
            persist()
            row = row or lookup(memory.connect(config), batch)
            if not row or row["id"] != ledger["mem0_id"]:
                raise ValueError("No confirmed source for wish")
            wish = propose(row, state, today)

            def remember_choice(ack=None):
                ack = ack or {}
                decision = dict(at=now.isoformat(timespec="seconds"), home_id=wish["experience_id"],
                                mem0_id=row["id"], decision=ledger["wish_choice"], wish_id=ack.get("wish_id") or (ack.get("wish") or {}).get("id")
                                or wish.get("wish_id") or wish.get("id", ""))
                ledger["wish_choices"] = ledger.get("wish_choices", [])[-99:] + [decision]
                persist()

            if wish["action"] == "none":
                ledger.update(used_batch=wish["experience_id"], wish_choice="none")
                remember_choice()
                status = "wish_none_chosen"
            elif wish["action"] == "question":
                save_open_question(
                    root,
                    {
                        "day": today,
                        "saved_at": now.isoformat(timespec="seconds"),
                        "question": wish["question"],
                        "basis": wish["basis"],
                        "experience_id": wish["experience_id"],
                        "mem0_id": wish["mem0_id"],
                    },
                )
                ledger.update(used_batch=wish["experience_id"], wish_choice="open_question")
                remember_choice()
                status = "open_question_saved"
            elif wish["action"] == "update":
                current = live()
                if current and dt.date.today().isoformat() == today:
                    reply = add(wish)
                    if not reply.get("ok"):
                        raise ValueError("Wish update not acknowledged")
                    ledger.update(used_batch=wish["experience_id"], wish_choice=wish.get("decision", "update"))
                    remember_choice(reply)
                    status = "wish_withdrawn" if wish.get("decision") == "withdraw" else "wish_revised"
            else:
                current = live()
                if current and eligible(current, today) and dt.date.today().isoformat() == today:
                    reply = add(wish)
                    if (
                        not reply.get("ok")
                        or reply["wish"].get("experience_id") != wish["experience_id"]
                    ):
                        raise ValueError("Wish not acknowledged")
                    created = reply["wish"]
                    ledger.update(used_batch=wish["experience_id"], wish=created["title"], wish_choice="add")
                    remember_choice(reply)
                    status = "wish_saved"
        elif batch and config.get("generate_wishes") and not elig["eligible"] and status == "collecting":
            status = "wish_throttled:" + elig["category"]
    except ERRORS as exc:
        status = ("pending:" if "pending" in ledger else "wish_deferred:") + type(exc).__name__
    return {
        "status": status,
        "wish_eligibility": elig,
        "wish_choice": ledger.get("wish_choice", "") if elig["eligible"] else "not_asked_due_to_budget",
        "auto_wish_throttled": not elig["eligible"],
        "represents_character_will": False,
        "last_saved": ledger.get("last_saved", ""),
        "mem0_id": ledger.get("mem0_id", ""),
        "wish": ledger.get("wish", ""),
        "pending": "pending" in ledger,
    }, created


def apply_character_wish_decision(base_dir, op_payload, now_iso=""):
    """Voluntary character-initiated wish operation decoupled from auto-batch daily/cap cost limits.
    Supports: add | revise | merge | withdraw | keep_question | none.
    Returns structured receipts with error_code, retryable, and idempotency (already_applied).
    Never called automatically; only invoked when Kuangquanshui explicitly chooses wish_ops."""
    if not isinstance(op_payload, dict):
        return {"ok": False, "op": "unknown", "error": "Invalid wish_ops payload", "error_code": "invalid_payload", "retryable": False}
    op = str(op_payload.get("op") or op_payload.get("decision") or "none").strip().lower()
    ts = str(now_iso or dt.datetime.now().isoformat(timespec="seconds"))
    day = ts[:10]
    hl_dir = base_dir / ".home_life"

    if op == "none":
        return {"ok": True, "op": "none", "choice_kind": "character_declined_new_wish", "already_applied": False}

    if op in ("question", "keep_question"):
        q = str(op_payload.get("question") or op_payload.get("title") or "").strip()[:80]
        if not q or re.search("发送|联系|上传|删除|购买|转账|发给|发布|下载|命令|密码|私信|通知|直播", q):
            return {"ok": False, "op": "keep_question", "error": "Invalid open question", "error_code": "invalid_question", "retryable": False}
        # Idempotent against duplicate identical question on same day
        existing_qs = load_open_questions(hl_dir, limit=20)
        dup_q = next((x for x in existing_qs if x.get("day") == day and x.get("question") == q), None)
        if dup_q is not None:
            return {"ok": True, "op": "keep_question", "question": dup_q, "already_applied": True}
        rec = {
            "day": day,
            "saved_at": ts,
            "question": q,
            "basis": str(op_payload.get("basis", "")).strip()[:64],
            "experience_id": str(op_payload.get("experience_id", "")).strip()[:64],
            "source": "kuangquanshui_voluntary",
        }
        try:
            save_open_question(hl_dir, rec)
        except OSError as exc:
            return {"ok": False, "op": "keep_question", "error": f"IO error saving question: {type(exc).__name__}", "error_code": "io_error", "retryable": True}
        return {"ok": True, "op": "keep_question", "question": rec, "already_applied": False}

    wishes_path = base_dir / "wishes.json"
    doc = {"schema_version": 1, "owner": "矿泉水", "wishes": []}
    if wishes_path.exists():
        try:
            loaded = json.loads(wishes_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("wishes"), list):
                doc = loaded
        except (ValueError, OSError):
            pass
    wishes = doc["wishes"]

    if op == "add":
        title = str(op_payload.get("title", "")).strip()
        raw_id = str(op_payload.get("wish_id") or op_payload.get("id") or "").strip()
        if not title or len(title) < 3 or len(title) > 48 or re.search("发送|联系|上传|删除|购买|转账|发给|发布|下载|命令|密码|私信|通知|直播", title):
            return {"ok": False, "op": "add", "wish_id": raw_id, "error": "Unsupported wish title", "error_code": "invalid_title", "retryable": False}
        wid = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_id).strip("_") or ("self_wish_" + hashlib.sha256(f"{ts}:{title}".encode()).hexdigest()[:8])
        existing = next((w for w in wishes if isinstance(w, dict) and str(w.get("id", "")) == wid), None)
        if existing is not None:
            # Idempotent retry if exact same ID & title already saved; conflict error if different title
            if str(existing.get("title", "")).strip() == title:
                return {"ok": True, "op": "add", "wish_id": wid, "wish": existing, "already_applied": True}
            return {"ok": False, "op": "add", "wish_id": wid, "error": f"Wish already exists: {wid}", "error_code": "duplicate_wish", "retryable": False}
        new_w = {
            "id": wid,
            "title": title,
            "reason": str(op_payload.get("reason", "")).strip()[:160],
            "source": "矿泉水自主决定",
            "target_items": [str(x) for x in (op_payload.get("target_items") or []) if _is_valid_item_id(str(x))][:4],
            "experience_id": str(op_payload.get("experience_id", "")).strip()[:64],
            "created_at": day,
            "updated_at": ts,
            "progress": 0.0,
            "status": "active",
        }
        wishes.append(new_w)
        try:
            save(wishes_path, doc)
        except OSError as exc:
            return {"ok": False, "op": "add", "wish_id": wid, "error": f"IO error saving wish: {type(exc).__name__}", "error_code": "io_error", "retryable": True}
        return {"ok": True, "op": "add", "wish_id": wid, "wish": new_w, "already_applied": False}

    if op in ("revise", "merge", "withdraw"):
        wid = str(op_payload.get("wish_id") or op_payload.get("id") or "").strip()
        target = next((w for w in wishes if isinstance(w, dict) and str(w.get("id", "")) == wid), None)
        if target is None:
            return {"ok": False, "op": op, "wish_id": wid, "error": f"Wish not found: {wid}", "error_code": "wish_not_found", "retryable": False}
        reason = str(op_payload.get("reason", "")).strip()[:160]
        if op == "withdraw":
            if target.get("status") == "abandoned" and (not reason or target.get("reason") == reason):
                return {"ok": True, "op": op, "wish_id": wid, "wish": target, "already_applied": True}
            target["status"] = "abandoned"
            if reason:
                target["reason"] = reason
            target["updated_at"] = ts
        else:
            new_title = str(op_payload.get("title", "")).strip()
            if new_title:
                if len(new_title) < 3 or len(new_title) > 48 or re.search("发送|联系|上传|删除|购买|转账|发给|发布|下载|命令|密码|私信|通知|直播", new_title):
                    return {"ok": False, "op": op, "wish_id": wid, "error": "Unsupported revised/merged wish title", "error_code": "invalid_title", "retryable": False}
            exp_id = str(op_payload.get("experience_id", "")).strip()[:64] if op == "merge" else ""
            no_title_change = (not new_title or target.get("title") == new_title)
            no_reason_change = (not reason or target.get("reason") == reason)
            no_exp_change = (not exp_id or exp_id in (target.get("merged_experience_ids") or []))
            if no_title_change and no_reason_change and no_exp_change:
                return {"ok": True, "op": op, "wish_id": wid, "wish": target, "already_applied": True}
            if new_title:
                target["title"] = new_title
            if reason:
                target["reason"] = reason
            if exp_id:
                merged_exps = list(dict.fromkeys(list(target.get("merged_experience_ids", [])) + [exp_id]))
                target["merged_experience_ids"] = merged_exps[-10:]
            target["updated_at"] = ts
        try:
            save(wishes_path, doc)
        except OSError as exc:
            return {"ok": False, "op": op, "wish_id": wid, "error": f"IO error saving wish: {type(exc).__name__}", "error_code": "io_error", "retryable": True}
        return {"ok": True, "op": op, "wish_id": wid, "wish": target, "already_applied": False}

    return {"ok": False, "op": op, "error": f"Unknown wish op: {op}", "error_code": "unsupported_op", "retryable": False}
