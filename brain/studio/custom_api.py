"""Manual OpenAI-compatible connection test. No credentials in project data or process arguments."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = Path.home() / ".kqs-home-private"
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "brain"))
from home_storage import atomic_write_json
from visitor_agency import LLMCallError


def endpoint(url):
    if not isinstance(url,str) or len(url)>512 or not re.fullmatch(r"https?://[A-Za-z0-9.:_\[\]-]+(?:/[A-Za-z0-9._~/-]*)?",url):
        raise ValueError
    u = urlsplit(url)
    if not u.hostname or u.port == 0 or u.netloc.endswith(":") or ".." in u.path.split("/"):
        raise ValueError
    if u.scheme == "http" and u.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError
    path = u.path.rstrip("/") or "/v1"
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return u.scheme, u.hostname, u.port, path


def _config(name):
    file = PRIVATE / name
    if PRIVATE.is_symlink() or file.is_symlink():
        raise ValueError
    if not file.exists():
        return None
    for path in (PRIVATE, file):
        st = path.stat()
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError
    if not file.is_file() or file.stat().st_size > 8192:
        raise ValueError
    raw = file.read_bytes()
    head = re.match(rb'^\{"_checksum":"([0-9a-f]{64})",', raw)
    if not head or hashlib.sha256(b"{" + raw[head.end():]).hexdigest() != head[1].decode():
        raise ValueError
    doc = json.loads(raw)
    if doc["configured"] is False or Path(doc["project"]).resolve() != ROOT:
        return None
    if doc["configured"] is not True or not re.fullmatch("[0-9a-f]{32}",doc["id"]):
        raise ValueError
    endpoint(doc["url"])
    if (not re.fullmatch("[A-Za-z0-9_./:@+-]{1,128}",doc["model"])
            or not re.fullmatch("[!-~]{0,2048}",doc["key"])
            or (doc["key"] and doc["key"] in (doc["url"],doc["model"]))):
        raise ValueError
    return doc


def _request(cfg, system, payload, timeout):
    scheme, host, port, path = endpoint(cfg["url"])
    headers = {"Content-Type":"application/json", "Accept":"application/json"}
    if cfg["key"]:
        headers["Authorization"] = "Bearer " + cfg["key"]
    content = json.dumps(payload,ensure_ascii=False)
    body = json.dumps({"model":cfg["model"], "stream":False, "messages":[
        {"role":"system","content":system},
        {"role":"user","content":content}]},ensure_ascii=False).encode()
    transport = http.client.HTTPSConnection if scheme=="https" else http.client.HTTPConnection
    conn = transport(host, port, timeout=timeout)
    try:
        conn.request("POST",path,body,headers)
        res = conn.getresponse()
        if res.status != 200:
            kind = {401:"auth",403:"auth",429:"rate_limit"}.get(res.status,"http_error")
            raise LLMCallError("Chat Completions HTTP "+str(res.status),error_category=kind,http_status=res.status)
        body = res.read(2_000_001)
        if len(body)>2_000_000:
            raise ValueError
        text = json.loads(body)["choices"][0]["message"]["content"].strip()
        if not text or (len(cfg["key"])>=8 and cfg["key"] in text):
            raise ValueError
        # Do not store or display arbitrary provider content.
        return True
    finally:
        conn.close()


def probe(uid,nonce):
    # Read the exact saved revision. Send no resident data or conversation history.
    if not re.fullmatch("[0-9a-f]{32}",nonce):
        return
    try:
        try:
            cfg = _config("openai.json")
        except (KeyError, OSError, TypeError, ValueError):
            cfg = None
        if not cfg or cfg["id"] != uid:
            status = "config"
        else:
            _request(cfg, 'Reply with OK.', {"ping": True}, 12)
            status = "ok"
    except LLMCallError as e:
        status = e.error_category
    except TimeoutError:
        status = "timeout"
    except (OSError, http.client.HTTPException):
        status = "network"
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError, OverflowError):
        status = "format_error"
    if not PRIVATE.is_symlink() and PRIVATE.is_dir():
        atomic_write_json(PRIVATE/("test-"+nonce+".json"),{"id":nonce,"status":status})


if __name__=="__main__" and len(sys.argv)==3:
    probe(sys.argv[1],sys.argv[2])
