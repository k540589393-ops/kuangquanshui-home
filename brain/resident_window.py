"""Resident-controlled observation. Separate from the owner's audience veil."""
import hashlib
import http.client
import json
import re


def read(base):
    path = base / ".window/state.json"
    try:
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError
        if not path.exists():
            return {"closed": False, "rev": 0, "spans": []}
        raw = path.read_bytes()
        head = re.match(rb'^\{"_checksum":"([0-9a-f]{64})",', raw)
        if not head or hashlib.sha256(b"{" + raw[head.end():]).hexdigest() != head[1].decode():
            raise ValueError
        data = json.loads(raw)
        if (type(data["closed"]) is not bool or not isinstance(data["spans"], list)
                or not all(isinstance(span, list) and len(span) == 2 and
                           all(isinstance(v, str) for v in span) for span in data["spans"])):
            raise ValueError
        return data
    except (OSError, TypeError, ValueError, KeyError):
        return {"closed": True, "rev": -1, "spans": []}


def hidden(window, stamp):
    if window["closed"]:
        return True
    if not window["spans"]:
        return False
    return not isinstance(stamp, str) or any(start <= stamp[:19] <= end for start, end in window["spans"])


def internal_view(base, url, timeout):
    # Local control loop only. Do not follow redirects, use proxy settings or
    # attach credentials to arbitrary destinations or to a public response.
    paths = {"http://127.0.0.1:17890/state": "state", "http://127.0.0.1:17890/travel_status": "travel"}
    if url not in paths or not (base / ".window/state.json").exists():
        return None
    session = base / ".kitchen/session"
    if session.is_symlink() or session.parent.is_symlink() or not session.is_file():
        return {"ok": False}
    key = session.read_text(encoding="ascii")
    if not re.fullmatch("[0-9a-f]{64}", key):
        return {"ok": False}
    connection = http.client.HTTPConnection("127.0.0.1", 17890, timeout=timeout)
    try:
        body = json.dumps({"kitchen_key": key, "view": paths[url]})
        connection.request("POST", "/resident_view", body, {"Content-Type": "application/json"})
        return json.loads(connection.getresponse().read())
    finally:
        connection.close()
