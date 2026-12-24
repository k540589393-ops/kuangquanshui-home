#!/usr/bin/env python3
"""
《矿泉水的家》真实 Mac 独立工作区、上网求知、编程执行与工具库模块 (Mac Workspace)

核心安全与独立边界：
  1. 全部文件操作严格限制在独立根目录（由 workspace_location 选择，测试时为 TemporaryDirectory），
     解析软链接并禁止路径逃逸、禁止读写凭据/密钥类文件名。
  2. 命令执行仅开放受限开发工具（python3 / node），shell=False，剥离全部宿主环境变量与 API Key，
     HOME 指向她自己的工作区，严格超时与输出截断，不抢占用户键鼠。
  3. 网页搜索与阅读在后台以纯资料模式运行，不带用户 Cookie/登录态，禁止访问 localhost/内网/file://，
     所有网页内容显式标记为 untrusted_reference_only（不可当授权或直接执行）。
  4. 自动维护文件历史版本（workspace/.versions/）、可复用工具库（tools/registry.json）、
     脱敏实时电脑展示快照（state/computer_live.json）与学习经历日志（learning_journal.jsonl）。
"""

from __future__ import annotations

import datetime
import difflib
import hashlib
import html
import ipaddress
import json
import os
import re
import resource
import shutil
import socket
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

from home_storage import atomic_write_json as _atomic_write_json

from workspace_location import active_root

DEFAULT_WORKSPACE_ROOT = active_root(Path.home())
PROJECT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

ALLOWED_EXECUTABLES = {
    "python3": "/usr/bin/python3",
    "node": str(Path.home() / ".nvm/versions/node/v22.22.1/bin/node"),
}
FORBIDDEN_NAME_RE = re.compile(r"(^|/)\.env|secret|password|credential|id_rsa|\.pem$", re.IGNORECASE)
SECRET_REDACT_RE = re.compile(r"(sk-[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._-]{16,})")


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _sanitize_text(text: str, max_len: int = 2000) -> str:
    cleaned = SECRET_REDACT_RE.sub("[REDACTED]", str(text or ""))
    return cleaned[:max_len]


def ensure_workspace(root: Path | None = None) -> Path:
    base = (root or DEFAULT_WORKSPACE_ROOT).resolve()
    for sub in ("workspace", "workspace/.versions", "tools", "research", "browser_profile", "state", "preview_world"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    # Unify path convention: scripts running with cwd=workspace/ can open("research/...") directly
    # while preserving all existing files in base/research/!
    ws_research_link = base / "workspace" / "research"
    if not ws_research_link.exists() and not ws_research_link.is_symlink():
        try:
            ws_research_link.symlink_to("../research")
        except OSError:
            pass
    reg = base / "tools" / "registry.json"
    if not reg.exists():
        _atomic_write_json(reg, {"schema_version": 1, "owner": "矿泉水", "tools": []})
    ident = base / "state" / "identity_config.json"
    if not ident.exists():
        _atomic_write_json(ident, {
            "owner": "矿泉水",
            "status": "local_independent_only",
            "browser_profile_dir": str(base / "browser_profile"),
            "note": "预留独立数字身份与独立浏览器配置位；不借用室友登录态或凭据。",
        })
    return base


def _safe_resolve(base: Path, rel_path: str, allow_tools: bool = True) -> Path:
    rel = str(rel_path or "").strip().lstrip("/")
    if not rel or ".." in Path(rel).parts:
        raise ValueError(f"Invalid relative path: {rel_path!r}")
    if FORBIDDEN_NAME_RE.search(rel):
        raise ValueError(f"Access to sensitive filename is blocked: {rel_path!r}")
    # Default relative paths live inside base/workspace unless prefixed with tools/ or research/
    if rel.startswith("tools/") and allow_tools:
        target = (base / rel).resolve()
        target.relative_to((base / "tools").resolve())
    elif rel.startswith("research/"):
        target = (base / rel).resolve()
        target.relative_to((base / "research").resolve())
    else:
        sub = rel[len("workspace/"):] if rel.startswith("workspace/") else rel
        target = (base / "workspace" / sub).resolve()
        target.relative_to((base / "workspace").resolve())
    return target


def update_computer_live(
    mode: str,
    title: str,
    lines: list[str],
    status: str = "",
    source: str = "",
    root: Path | None = None,
) -> None:
    base = ensure_workspace(root)
    payload = {
        "timestamp": _now_iso(),
        "mode": mode,  # "web" | "code" | "run" | "tool"
        "title": _sanitize_text(title, 60),
        "source": _sanitize_text(source, 100),
        "status": _sanitize_text(status, 80),
        "lines": [_sanitize_text(l, 120) for l in lines[:8]],
    }
    _atomic_write_json(base / "state" / "computer_live.json", payload)


def dataless(path: Path) -> bool:
    """A metadata-only check. Opening an evicted macOS file can block on a download."""
    try:
        return bool(getattr(path.stat(), "st_flags", 0) & 0x40000000)  # Darwin SF_DATALESS
    except FileNotFoundError:
        return False


def workspace_list(root: Path | None = None, *, local_only: bool = False) -> dict:
    base = ensure_workspace(root)
    ws = base / "workspace"
    files = []
    for p in sorted(ws.rglob("*")):
        if p.is_file() and ".versions" not in p.parts and "__pycache__" not in p.parts:
            files.append(str(p.relative_to(ws)))
    registry = base / "tools" / "registry.json"
    registry_status = "available"
    try:
        if local_only and dataless(registry):
            registry_status = "cloud_only"
            tools_doc = {}
        else:
            tools_doc = json.loads(registry.read_text(encoding="utf-8"))
            if local_only and (not isinstance(tools_doc, dict)
                               or not isinstance(tools_doc.get("tools"), list)
                               or any(not isinstance(t, dict) for t in tools_doc["tools"])):
                raise ValueError("unavailable tool registry")
    except (OSError, ValueError):
        if not local_only:
            raise
        registry_status = "unavailable"
        tools_doc = {}
    enriched_tools = []
    for t in tools_doc.get("tools", []):
        item = dict(t)
        item.pop("cases", None)
        tool_file = base / str(item.get("file", ""))
        item["import_name"] = tool_file.stem if tool_file.suffix == ".py" else ""
        src_rel = str(item.get("source_path", ""))
        stale = False
        if src_rel:
            src_file = ws / src_rel.removeprefix("workspace/")
            if local_only and dataless(src_file):
                item["source_status"] = "cloud_only"
            elif src_file.exists() and src_file.is_file():
                cur_sha = hashlib.sha256(src_file.read_bytes()).hexdigest()[:16]
                if item.get("source_sha256") and cur_sha != item.get("source_sha256"):
                    stale = True
        item["stale_since_verify"] = stale
        item["source_missing"] = bool(src_rel and not src_file.is_file())
        item["runtime"] = "python" if tool_file.suffix == ".py" else "node"
        item["registered_version_present"] = bool(
            tool_file.parent == base / "tools" and not tool_file.is_symlink() and tool_file.is_file()
            and not (local_only and dataless(tool_file))
            and item.get("source_sha256") == hashlib.sha256(tool_file.read_bytes()).hexdigest()[:16])
        item["version_state"] = ("unversioned" if not item.get("source_sha256") else
                                 "present" if item["registered_version_present"] else "unavailable")
        enriched_tools.append(item)
    research_notes = []
    res_dir = base / "research"
    if res_dir.exists():
        res_files = sorted(
            [p for p in res_dir.iterdir() if p.is_file() and p.suffix.lower() in (".json", ".md", ".txt")],
            key=lambda x: x.stat().st_mtime,
            reverse=True,
        )
        for p in res_files[:10]:
            try:
                if local_only and dataless(p):
                    continue
                if p.suffix.lower() == ".json":
                    nd = json.loads(p.read_text(encoding="utf-8"))
                    research_notes.append({"file": f"research/{p.name}", "title": nd.get("title", ""), "url": nd.get("url", "")})
                else:
                    first_line = ""
                    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
                        s = ln.strip().lstrip("#").strip()
                        if s:
                            first_line = s[:80]
                            break
                    research_notes.append({"file": f"research/{p.name}", "title": first_line or p.stem, "url": ""})
            except Exception:
                continue
    return {
        "ok": True,
        "workspace_root": str(base),
        "files": files[:50],
        "tools": enriched_tools,
        **({"registry_status": registry_status} if local_only else {}),
        "pending_tools": [p.parent.name for p in (base / "state" / "tool_versions").glob("*/pending.json")][:12],
        "research_notes": research_notes,
    }


def workspace_diff(rel_path: str, root: Path | None = None) -> dict:
    """Returns unified diff between current file and its latest .versions/ backup."""
    base = ensure_workspace(root)
    target = _safe_resolve(base, rel_path, allow_tools=False)
    if not target.exists():
        return {"ok": False, "error": f"File not found: {rel_path}"}
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", rel_path)
    ver_dir = base / "workspace" / ".versions"
    baks = sorted(ver_dir.glob(f"{safe_name}.*.bak"))
    if not baks:
        return {"ok": True, "path": rel_path, "has_previous": False, "diff": "", "note": "No previous backup version yet"}
    prev_text = baks[-1].read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    cur_text = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    diff_str = "".join(difflib.unified_diff(prev_text, cur_text, fromfile=baks[-1].name, tofile=rel_path, n=2))
    return {
        "ok": True,
        "path": rel_path,
        "has_previous": True,
        "previous_backup": baks[-1].name,
        "diff": _sanitize_text(diff_str, 3000),
    }


_SENSITIVE_PATH_RE = re.compile(r"/(?:Users|home)/[^\s'\"`]+")
_SECRET_LINE_RE = re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization|cookie)\s*[:=]\s*\S+")
READ_PAGE_CHARS = 2400


def redact_workspace_text(text: str) -> str:
    # Redact before pagination, including credentials spanning a page boundary.
    cleaned = SECRET_REDACT_RE.sub("[REDACTED]", str(text or ""))
    cleaned = _SENSITIVE_PATH_RE.sub("<path>", cleaned)
    return _SECRET_LINE_RE.sub(r"\1=<redacted>", cleaned)


def workspace_read(rel_path: str, max_chars: int = 4000, root: Path | None = None,
                   *, offset: int = 0, expected_sha256: str = "") -> dict:
    base = ensure_workspace(root)
    target = _safe_resolve(base, rel_path)
    if not target.exists() or not target.is_file():
        return {"ok": False, "error": f"File not found: {rel_path}"}
    raw_bytes = target.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()[:16]
    meta = {"path": rel_path, "source_sha256": sha}
    if type(offset) is not int or offset < 0 or type(max_chars) is not int or max_chars <= 0:
        return {**meta, "ok": False, "error": "Invalid page range"}
    if (offset or expected_sha256) and expected_sha256 != sha:
        return {**meta, "ok": False, "error": "Missing or outdated file version. Read from offset 0."}
    text = redact_workspace_text(raw_bytes.decode("utf-8", errors="replace"))
    if offset > len(text):
        return {**meta, "ok": False, "error": "Offset beyond end of file"}
    end = offset + max_chars
    return {
        **meta,
        "ok": True,
        "size": len(text),
        "offset": offset,
        "next_offset": end if end < len(text) else None,
        "content": text[offset:end],
    }


def workspace_write(rel_path: str, content: str, root: Path | None = None) -> dict:
    base = ensure_workspace(root)
    target = _safe_resolve(base, rel_path, allow_tools=False)
    if len(content) > 60000:
        return {"ok": False, "error": "File exceeds 60KB workspace limit"}
    target.parent.mkdir(parents=True, exist_ok=True)

    # Save previous version backup before overwriting
    backup_path = ""
    if target.exists():
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", rel_path)
        bak = base / "workspace" / ".versions" / f"{safe_name}.{ts}.bak"
        shutil.copy2(target, bak)
        backup_path = str(bak)

    target.write_text(content, encoding="utf-8")
    src_sha = hashlib.sha256(target.read_bytes()).hexdigest()[:16]
    update_computer_live(
        mode="code",
        title=f"编辑 · {Path(rel_path).name}",
        lines=content.splitlines()[:6],
        status=f"已保存 ({len(content)} 字符 · {src_sha[:8]})",
        source=rel_path,
        root=base,
    )
    ws_dir = (base / "workspace").resolve()
    try:
        written_rel = str(target.resolve().relative_to(ws_dir)).replace("\\", "/")
    except ValueError:
        written_rel = str(target.resolve().relative_to(base.resolve())).replace("\\", "/")
    return {
        "ok": True,
        "path": rel_path,
        "written_rel_path": written_rel,
        "abs_path": str(target),
        "bytes": len(content.encode("utf-8")),
        "source_sha256": src_sha,
        "backup": backup_path,
    }


def _build_seatbelt_profile(base: Path, pending=()) -> str:
    """
    Generates a macOS Seatbelt (.sb) OS-level sandbox profile for generated code:
      - DENY all network access (internet, localhost, LAN, NAS)
      - DENY all file writes outside workspace_root (except /dev/null)
      - DENY all file reads under user HOME and /Volumes, except workspace_root
        and metadata traversal on workspace_root's ancestor chain.
    """
    home_dir = str(Path.home().resolve())
    ws_str = str(base.resolve())
    ancestors = []
    cur = base.resolve().parent
    while str(cur) != "/" and str(cur) != str(cur.parent):
        ancestors.append(f'(literal "{cur}")')
        cur = cur.parent
    anc_expr = " ".join(ancestors)
    # Also allow reading the node binary directory if node is under ~/.nvm
    extra_read = ""
    node_path = Path(ALLOWED_EXECUTABLES.get("node", ""))
    if node_path.exists() and str(node_path.resolve()).startswith(home_dir):
        node_root = node_path.resolve().parent.parent
        extra_read = f'(allow file-read* (subpath "{node_root}"))'
        c2 = node_root.parent
        while str(c2) != "/" and str(c2) != str(c2.parent):
            anc_expr += f' (literal "{c2}")'
            c2 = c2.parent

    denied = ""
    if pending:
        denied = "".join(f'(deny file-read* (literal "{ws_str}/tools/{tid}{ext}"))\n'
                         for tid in pending for ext in (".py", ".pyc", ".js", ".mjs"))
        denied += f'(deny file-read* (subpath "{ws_str}/tools/__pycache__"))\n'
    return (
        "(version 1)\n"
        "(allow default)\n"
        "(deny network*)\n"
        '(deny file-write* (subpath "/"))\n'
        f'(allow file-write* (subpath "{ws_str}") (literal "/dev/null"))\n'
        f'(deny file-write* (subpath "{ws_str}/tools") (subpath "{ws_str}/state"))\n'
        f'(deny file-read* (subpath "{home_dir}") (subpath "/Volumes"))\n'
        f"(allow file-read-metadata {anc_expr})\n"
        f'(allow file-read* (subpath "{ws_str}"))\n'
        f"{extra_read}\n{denied}"
    )


def _apply_rlimits() -> None:
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        resource.setrlimit(resource.RLIMIT_FSIZE, (4 * 1024 * 1024, 4 * 1024 * 1024))
    except Exception:
        pass


def _early_suite(raw, stderr):
    """Identify checks present before an early failure. Never report them as executed."""
    import ast
    import io
    import tokenize
    try:
        nodes = list(ast.walk(ast.parse(raw)))
    except (SyntaxError, ValueError, RecursionError):
        if not any(err in stderr for err in ("SyntaxError:", "IndentationError:", "TabError:")):
            return ""
        # Recover independent top-level assertions only, never text in a comment or string.
        nodes = []
        try:
            for token in tokenize.tokenize(io.BytesIO(raw).readline):
                if token.type == tokenize.NAME and token.string == "assert" and token.start[1] == 0:
                    body = ast.parse(token.line).body
                    if len(body) != 1:
                        return ""
                    nodes.extend(body)
        except (SyntaxError, ValueError, tokenize.TokenError, RecursionError):
            return ""
    if "Traceback (most recent call last)" not in stderr and not any(
            err in stderr for err in ("SyntaxError:", "IndentationError:", "TabError:")):
        return ""
    checks = sorted((n for n in nodes if isinstance(n, ast.Assert)
                     and not isinstance(n.test, ast.Constant)), key=lambda n: n.lineno)
    return hashlib.sha256(repr([ast.dump(n.test) for n in checks]).encode()).hexdigest() if checks else ""


def workspace_run(
    argv: list[str],
    timeout: float = 12.0,
    root: Path | None = None,
    *,
    provenance: str = "unknown",
    decision_id: str = "",
    project_id: str = "",
    observe_module: str = "",
    generator_output: bool = False,
    kitchen_stock: dict | None = None,
    shared_items: list | None = None,
    surfaces: dict | None = None,
    observations: list | None = None,
    tool_request: str = "",
) -> dict:
    import fcntl
    base = ensure_workspace(root)
    folder = base / "state" / "tool_versions"
    folder.mkdir(exist_ok=True)
    with (folder / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        return _workspace_run_locked(base, argv, timeout, provenance, decision_id, project_id,
                                     observe_module, generator_output, kitchen_stock, shared_items, tool_request, surfaces, observations)


def _workspace_run_locked(base, argv, timeout, provenance, decision_id, project_id, observe_module, generator_output,
                          kitchen_stock=None, shared_items=None, tool_request="", surfaces=None, observations=None):
    if not isinstance(argv, list) or not argv:
        return {"ok": False, "error": "argv must be a non-empty list"}
    prog = str(argv[0]).strip()
    if prog not in ALLOWED_EXECUTABLES:
        return {"ok": False, "error": f"Executable not allowed: {prog!r} (allowed: {sorted(ALLOWED_EXECUTABLES)})"}
    exe = ALLOWED_EXECUTABLES[prog]
    if not Path(exe).exists():
        exe = shutil.which(prog) or prog

    sandbox_bin = "/usr/bin/sandbox-exec"
    if not Path(sandbox_bin).exists():
        # NEVER silently fall back to unsandboxed host execution!
        return {
            "ok": False,
            "returncode": -1,
            "sandbox": "unavailable",
            "stdout": "",
            "stderr": "OS sandbox (/usr/bin/sandbox-exec) is unavailable; refusing unsandboxed execution.",
        }

    safe_args = [exe] + [str(a) for a in argv[1:]]
    for a in safe_args[1:]:
        if ".." in Path(a).parts or (a.startswith("/Users/") and not a.startswith(str(base))):
            return {"ok": False, "error": f"Argument escapes workspace: {a!r}"}

    pending = {p.parent.name for p in (base / "state" / "tool_versions").glob("*/pending.json")}
    if any(not re.fullmatch(r"[a-zA-Z0-9_-]+", tid) for tid in pending):
        return {"ok": False, "error": "invalid_tool_journal"}
    sb_profile = _build_seatbelt_profile(base, pending)
    # Guarantee tools/ ALWAYS wins over workspace/ on Python 3.9+ (avoiding same-name workspace shadow misuse)
    exec_args = safe_args
    if prog == "python3" and len(safe_args) >= 2 and str(safe_args[1]).endswith(".py") and not str(safe_args[1]).startswith("-"):
        tools_str = str((base / "tools").resolve())
        script_arg = str(safe_args[1])
        rest_argv = [script_arg] + [str(x) for x in safe_args[2:]]
        bootstrap = (
            "import sys, runpy; "
            f"sys.path.insert(0, {tools_str!r}); "
            f"sys.argv = {rest_argv!r}; "
            f"runpy.run_path({script_arg!r}, run_name='__main__')"
        )
        exec_args = [exe, "-c", bootstrap]
    full_cmd = [sandbox_bin, "-p", sb_profile] + exec_args

    clean_env = {
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": str(base),
        "LANG": "en_US.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": f"{base / 'tools'}:{base / 'workspace'}",
    }
    if tool_request:
        clean_env["KQS_TOOL_REQUEST"] = tool_request
    if shared_items is not None:
        clean_env["KQS_SHARED_ITEMS"] = json.dumps(shared_items, ensure_ascii=False)
    if surfaces is not None:
        clean_env["KQS_SURFACES"] = json.dumps(surfaces, ensure_ascii=False)
    if observations is not None:
        clean_env["KQS_OBSERVATIONS"] = json.dumps(observations, ensure_ascii=False)
    if kitchen_stock is not None:
        clean_env["KQS_KITCHEN_STOCK"] = json.dumps(kitchen_stock, ensure_ascii=False)

    # Provenance: hash the target script, record canonical relative entrypoint, and collect STATIC candidate imports
    script_sha256 = ""
    script_rel_path = ""
    candidate_tools: list[dict] = []
    reg_tools: list[dict] = []
    reg_path = base / "tools" / "registry.json"
    if reg_path.exists():
        try:
            reg_tools = json.loads(reg_path.read_text(encoding="utf-8")).get("tools", [])
        except Exception:
            reg_tools = []

    reg_tools = [t for t in reg_tools if t.get("id") not in pending]
    if tool_request:
        req = json.loads(tool_request)
        if not req["candidate"] and not any(t.get("verified") is True and t["id"] == req["id"]
                and t.get("source_sha256") == req["sha"] and str(base/t["file"]) == req["path"]
                and not (base/t["file"]).is_symlink() for t in reg_tools):
            return {"ok":False,"error":"tool_version_conflict"}
    is_python_script = False
    script_arg_str = ""
    if len(argv) >= 2 and not str(argv[1]).startswith("-"):
        ws_dir = (base / "workspace").resolve()
        cand = (ws_dir / str(argv[1])).resolve()
        if cand.exists() and cand.is_file() and cand.is_relative_to(ws_dir):
            raw_b = cand.read_bytes()
            script_sha256 = hashlib.sha256(raw_b).hexdigest()[:16]
            script_rel_path = str(cand.relative_to(ws_dir)).replace("\\", "/")
            if cand.suffix == ".py" and prog in ("python3", "python"):
                is_python_script = True
                script_arg_str = str(argv[1])
                try:
                    import ast as _ast
                    tree = _ast.parse(raw_b.decode("utf-8", errors="replace"))
                    imported: set[str] = set()
                    for n in _ast.walk(tree):
                        if isinstance(n, _ast.Import):
                            for a in n.names:
                                imported.add(a.name.split(".")[0])
                        elif isinstance(n, _ast.ImportFrom) and n.module:
                            imported.add(n.module.split(".")[0])
                    for t in reg_tools:
                        t_stem = Path(str(t.get("file", ""))).stem
                        if t_stem and t_stem in imported:
                            candidate_tools.append({
                                "id": t.get("id", ""),
                                "import_name": t_stem,
                                "verified": bool(t.get("verified", False)),
                                "source_sha256": t.get("source_sha256", ""),
                                "stage": "static_import_candidate",
                            })
                except Exception:
                    pass

    # Runtime tool-load & call-invocation tracer inside Seatbelt sandbox (never trusts dead-branch imports!)
    trace_file: Path | None = None
    exec_cmd = full_cmd
    if prog == "node" and script_rel_path.endswith((".js", ".mjs")) and reg_tools:
        import base64
        tracer = Path(__file__).with_name("studio") / "node_tool_trace.mjs"
        spec = "data:text/javascript;base64," + base64.b64encode(tracer.read_bytes()).decode()
        trace_file = base / "workspace" / (".tool_trace_" + os.urandom(12).hex() + ".json")
        tools = []
        for tool in reg_tools:
            target = base / str(tool.get("file") or "")
            if (tool.get("verified") and target.parent == base / "tools" and not target.is_symlink()
                    and target.suffix in (".js", ".mjs") and target.stem == tool.get("id")):
                tools.append(dict(id=target.stem, path=str(target), sha=tool.get("source_sha256")))
        clean_env["KQS_TOOL_TRACE"] = json.dumps({"tools": tools, "trace": str(trace_file)})
        exec_cmd = [sandbox_bin, "-p", sb_profile, exe, "--import", spec, *safe_args[1:]]
    watched = None
    if is_python_script and observe_module:
        watched = _safe_resolve(base, observe_module, allow_tools=False)
        watched.relative_to(ws_dir)
        watched_sha = hashlib.sha256(watched.read_bytes()).hexdigest()[:16]
        clean_env["KQS_OBSERVE_MODULE"] = str(watched)
    if is_python_script:
        trace_file = base / "workspace" / f".tool_trace_{os.getpid()}_{datetime.datetime.now().strftime('%H%M%S_%f')}.json"
        tools_real = str((base / "tools").resolve())
        ws_real = str((base / "workspace").resolve())
        runner_code = (
            "import hashlib, json, os, runpy, sys\n"
            "trace_out, tools_dir, ws_dir, script = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]\n"
            "sys.path.insert(0, tools_dir)\n"
            "sys.argv = [script] + sys.argv[5:]\n"
            "import ast\n"
            "entry = os.path.realpath(script)\n"
            "watch = os.environ.pop('KQS_OBSERVE_MODULE', '')\n"
            "executed = set()\n"
            "checks, reached = {}, set()\n"
            "try:\n"
            "    with open(entry, 'rb') as f: tree = ast.parse(f.read())\n"
            "    from collections import Counter\n"
            "    lines = Counter(n.lineno for n in ast.walk(tree) if isinstance(n, ast.stmt))\n"
            "    for n in ast.walk(tree):\n"
            "        if isinstance(n, ast.Assert) and not isinstance(n.test, ast.Constant):\n"
            "            if lines[n.lineno] != 1: checks.clear(); break\n"
            "            checks.setdefault(n.lineno, []).append(ast.dump(n.test))\n"
            "except (SyntaxError, ValueError, RecursionError): pass\n"
            "def _line(frame, event, arg):\n"
            "    if event == 'line' and frame.f_lineno in checks: reached.add(frame.f_lineno)\n"
            "    return _line\n"
            "def _entry(frame, event, arg):\n"
            "    if watch and event == 'call' and frame.f_code.co_flags & 1 and not frame.f_code.co_name.startswith(('<', '__')) and frame.f_back and os.path.realpath(frame.f_back.f_code.co_filename) == entry and os.path.realpath(frame.f_code.co_filename) == watch:\n"
            "        executed.add(watch)\n"
            "    if event == 'call' and frame.f_code.co_filename in (script, entry): return _line\n"
            "if checks or watch: sys.settrace(_entry)\n"
            "called = {}\n"
            "call_sigs = {}\n"
            "def _canon(v, depth=0):\n"
            "    if depth > 6:\n"
            "        return None\n"
            "    if v is None:\n"
            "        return 'null'\n"
            "    if isinstance(v, bool):\n"
            "        return 'bool:' + ('1' if v else '0')\n"
            "    if isinstance(v, int):\n"
            "        return 'int:' + str(v)\n"
            "    if isinstance(v, float):\n"
            "        return 'float:' + repr(v)\n"
            "    if isinstance(v, str):\n"
            "        h = hashlib.sha256(v.encode('utf-8', 'surrogatepass')).hexdigest()\n"
            "        return f'str:{len(v)}:{h}'\n"
            "    if isinstance(v, (bytes, bytearray)):\n"
            "        h = hashlib.sha256(bytes(v)).hexdigest()\n"
            "        return f'bytes:{len(v)}:{h}'\n"
            "    if isinstance(v, (list, tuple)):\n"
            "        items = [_canon(x, depth + 1) for x in v]\n"
            "        if any(x is None for x in items):\n"
            "            return None\n"
            "        return type(v).__name__ + ':[' + ','.join(items) + ']'\n"
            "    if isinstance(v, (set, frozenset)):\n"
            "        items = [_canon(x, depth + 1) for x in v]\n"
            "        if any(x is None for x in items):\n"
            "            return None\n"
            "        return type(v).__name__ + ':{' + ','.join(sorted(items)) + '}'\n"
            "    if isinstance(v, dict):\n"
            "        pairs = []\n"
            "        for dk, dv in v.items():\n"
            "            ck = _canon(dk, depth + 1)\n"
            "            cv = _canon(dv, depth + 1)\n"
            "            if ck is None or cv is None:\n"
            "                return None\n"
            "            pairs.append(ck + ':' + cv)\n"
            "        return 'dict:{' + ','.join(sorted(pairs)) + '}'\n"
            "    return None\n"
            "def _prof(frame, event, arg):\n"
            "    if event == 'call':\n"
            "        co = frame.f_code\n"
            "        if co.co_flags & 1 and not co.co_name.startswith(('<', '__')) and frame.f_back:\n"
            "            fn = os.path.realpath(co.co_filename)\n"
            "            if fn.startswith(tools_dir + os.sep) and os.path.realpath(frame.f_back.f_code.co_filename).startswith(ws_dir + os.sep):\n"
            "                called[fn] = called.get(fn, 0) + 1\n"
            "                n_args = co.co_argcount + co.co_kwonlyargcount\n"
            "                n_args += bool(co.co_flags & 4) + bool(co.co_flags & 8)\n"
            "                names = co.co_varnames[:n_args]\n"
            "                parts = []\n"
            "                valid = True\n"
            "                for nm in names:\n"
            "                    cv = _canon(frame.f_locals.get(nm))\n"
            "                    if cv is None:\n"
            "                        valid = False\n"
            "                        break\n"
            "                    parts.append(f'{nm}={cv}')\n"
            "                if valid:\n"
            "                    raw_sig = f'{co.co_name}(' + ','.join(parts) + ')'\n"
            "                    dig = hashlib.sha256(raw_sig.encode('utf-8')).hexdigest()[:24]\n"
            "                    lst = call_sigs.setdefault(fn, [])\n"
            "                    if len(lst) < 32:\n"
            "                        lst.append(dig)\n"
            "sys.setprofile(_prof)\n"
            "try:\n"
            "    runpy.run_path(script, run_name='__main__')\n"
            "finally:\n"
            "    sys.settrace(None)\n"
            "    sys.setprofile(None)\n"
            "    observed = [test for line in sorted(reached) for test in checks[line]]\n"
            "    suite = [test for line in sorted(checks) for test in checks[line]]\n"
            "    if sys.exc_info()[0] is None and len(observed) != len(suite): suite = []\n"
            "    loaded = {}\n"
            "    for mname, mod in list(sys.modules.items()):\n"
            "        mf = getattr(mod, '__file__', None)\n"
            "        if isinstance(mf, str) and mf:\n"
            "            rp = os.path.realpath(mf)\n"
            "            if rp.startswith(tools_dir + os.sep) or rp.startswith(ws_dir + os.sep):\n"
            "                loaded[mname] = rp\n"
            "    try:\n"
            "        with open(trace_out, 'w', encoding='utf-8') as f:\n"
            "            json.dump({'loaded': loaded, 'called': called, 'call_sigs': call_sigs, 'observed': suite if observed else [], 'observed_module': watch in executed}, f)\n"
            "    except Exception:\n"
            "        pass\n"
        )
        exec_cmd = [sandbox_bin, "-p", sb_profile, exe, "-c", runner_code, str(trace_file), tools_real, ws_real, script_arg_str] + [str(a) for a in argv[2:]]

    try:
        proc = subprocess.run(
            exec_cmd,
            cwd=str(base / "workspace"),
            env=clean_env,
            shell=False,
            text=True,
            capture_output=True,
            timeout=min(float(timeout), 15.0),
            preexec_fn=_apply_rlimits,
        )
        stdout = _sanitize_text(proc.stdout, 3000)
        stderr = _sanitize_text(proc.stderr, 3000)
        ok = proc.returncode == 0

        loaded_tools: list[dict] = []
        reused_tools: list[dict] = []
        tr = {}
        if trace_file is not None and trace_file.exists():
            try:
                tr = json.loads(trace_file.read_text(encoding="utf-8"))
            except Exception:
                tr = {}
            finally:
                try:
                    trace_file.unlink(missing_ok=True)
                except OSError:
                    pass
            loaded_map = tr.get("loaded") if isinstance(tr.get("loaded"), dict) else {}
            called_map = tr.get("called") if isinstance(tr.get("called"), dict) else {}
            sigs_map = tr.get("call_sigs") if isinstance(tr.get("call_sigs"), dict) else {}
            tools_root_str = str((base / "tools").resolve())
            for t in reg_tools:
                t_file = str(t.get("file", ""))
                t_stem = Path(t_file).stem
                if not t_stem:
                    continue
                actual_loaded_path = loaded_map.get(t_stem, "")
                if not actual_loaded_path:
                    continue
                loaded_from_tools = (actual_loaded_path.startswith(tools_root_str + os.sep)
                                     and actual_loaded_path == str(base / t_file))
                actual_sha = ""
                try:
                    actual_sha = hashlib.sha256(Path(actual_loaded_path).read_bytes()).hexdigest()[:16]
                except OSError:
                    pass
                reg_sha = str(t.get("source_sha256", ""))
                version_match = bool(actual_sha and reg_sha and actual_sha == reg_sha)
                call_count = int(called_map.get(actual_loaded_path, 0) or 0)
                call_sigs = [str(x) for x in (sigs_map.get(actual_loaded_path) or []) if isinstance(x, str)]
                if len(call_sigs) != call_count:
                    call_sigs = []  # partial traces cannot prove a change of input
                ws_shadow = (base / "workspace" / f"{t_stem}.py").exists()
                entry = {
                    "id": t.get("id", ""),
                    "import_name": t_stem,
                    "verified": bool(t.get("verified", False)),
                    "source_sha256": reg_sha,
                    "actual_sha256": actual_sha,
                    "version_match": version_match,
                    "loaded_from_tools": loaded_from_tools,
                    "workspace_shadow_exists": ws_shadow,
                    "call_count": call_count,
                    "invoked": call_count > 0,
                    "resolved_from": "tools_library" if loaded_from_tools else "workspace_shadow",
                }
                loaded_tools.append(entry)
                # Strict runtime reuse: loaded from tools/, verified, exact version match, ACTUALLY invoked, and script succeeded!
                if ok and loaded_from_tools and entry["verified"] and version_match and call_count > 0:
                    reused_tools.append(entry)
                    binding = _append_tool_reuse_ledger(
                        base,
                        tool_id=entry["id"],
                        tool_sha256=reg_sha,
                        script_rel_path=script_rel_path,
                        script_sha256=script_sha256,
                        run_argv=[str(a) for a in argv],
                        call_signatures=call_sigs,
                        output_sha256=hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest(),
                        call_count=call_count,
                        provenance=provenance,
                        decision_id=decision_id,
                        project_id=project_id,
                    )
                    entry.update(binding)
        display_lines = (stdout if ok else (stderr or stdout)).splitlines()[:6] or [f"exit code {proc.returncode}"]
        if tool_request:
            display_lines = ["检查工具用例" if req["candidate"] else "调用自制工具"]
        update_computer_live(
            mode="run",
            title="自制工具" if tool_request else f"沙箱运行 · {' '.join(argv[:2])}",
            lines=display_lines,
            status="运行通过 (exit 0 · Seatbelt)" if ok else f"报错 (exit {proc.returncode})",
            source="" if tool_request else " ".join(argv[:3]),
            root=base,
        )
        result_obj = {
            "ok": ok,
            "returncode": proc.returncode,
            "sandbox": "macos_seatbelt_enforced",
            "cwd_rel": "workspace/",
            "workspace_root": str(base.resolve()),
            "run_argv": [str(a) for a in argv],
            "script_rel_path": script_rel_path,
            "script_sha256": script_sha256,
            "stdout_sha256": hashlib.sha256(proc.stdout.encode()).hexdigest(),
            "observed_module": ({"path": str(watched.relative_to(ws_dir)), "sha256": watched_sha}
                                if watched and tr.get("observed_module") and watched.is_file()
                                and hashlib.sha256(watched.read_bytes()).hexdigest()[:16] == watched_sha else {}),
            "unreached_assert_digest": (_early_suite(raw_b, proc.stderr) if is_python_script
                                         and proc.returncode > 0 and not tr.get("observed") else ""),
            "assert_digest": (hashlib.sha256(repr(tr["observed"]).encode()).hexdigest()
                              if tr.get("observed") else ""),
            "candidate_tools": candidate_tools,
            "loaded_tools": loaded_tools,
            "reused_tools": reused_tools,
            "stdout": stdout,
            "stderr": stderr,
        }
        if not ok and ("FileNotFoundError" in stderr or "No such file or directory" in stderr):
            ws_files = workspace_list(base).get("files", [])[:15]
            res_files = [f"research/{p.name}" for p in sorted((base / "research").glob("*")) if p.is_file()][:10]
            result_obj["error_hint"] = {
                "cwd": "workspace/",
                "available_workspace_files": ws_files,
                "available_research_files": res_files,
                "suggestions": [
                    "检查文件名拼写或子目录前缀（脚本默认在 workspace/ 下运行，research/ 已直接映射可读）",
                    "可先用 read_workspace 核对文件是否存在再运行",
                ],
            }
        if tool_request and ok:
            lines = proc.stdout.splitlines()
            if lines and lines[-1].startswith("KQS_RESULT:"):
                result_obj["_tool_result"] = lines[-1].removeprefix("KQS_RESULT:")
        if generator_output and ok:
            # Transient channel only. Consumers remove this before persisting the run receipt.
            if len(proc.stdout.encode()) > 4 * 1024 * 1024:
                result_obj.update(ok=False, error="generator_output_exceeds_4MiB")
            elif SECRET_REDACT_RE.search(proc.stdout):
                result_obj.update(ok=False, error="generator_output_contains_sensitive_data")
            else:
                result_obj["_generator_output"] = proc.stdout
        return result_obj
    except subprocess.TimeoutExpired:
        update_computer_live("run", f"运行超时 · {prog}", ["Command timed out"], "timeout", " ".join(argv[:2]), root=base)
        return {"ok": False, "returncode": -1, "sandbox": "macos_seatbelt_enforced",
                "run_argv": list(argv), "script_rel_path": script_rel_path,
                "script_sha256": script_sha256, "stdout": "", "stderr": "Execution timed out"}
    except Exception as exc:
        return {"ok": False, "returncode": -1, "sandbox": "macos_seatbelt_enforced",
                "run_argv": list(argv), "script_rel_path": script_rel_path,
                "script_sha256": script_sha256, "stdout": "", "stderr": str(exc)}


def _append_tool_reuse_ledger(
    base: Path,
    *,
    tool_id: str,
    tool_sha256: str,
    script_rel_path: str,
    script_sha256: str,
    run_argv: list[str],
    call_signatures: list[str] | None = None,
    output_sha256: str,
    call_count: int,
    provenance: str = "unknown",
    decision_id: str = "",
    project_id: str = "",
) -> dict:
    """Append verified runtime tool reuse evidence to tools/reuse_ledger.jsonl.
    Input signature is bound STRICTLY to complete canonicalized runtime tool call argument digests (NO raw values, NO truncation!).
    Unknown provenance stays 'unknown' (NEVER defaults to 'real_autonomous')."""
    ledger = base / "tools" / "reuse_ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    clean_sigs = sorted({str(s) for s in (call_signatures or []) if isinstance(s, str) and s.strip()})
    if clean_sigs:
        input_sig = hashlib.sha256(
            json.dumps({"tool_sha": tool_sha256, "call_sigs": clean_sigs}, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        input_evidence = "captured_full_arg_digest"
    else:
        input_sig = ""
        input_evidence = "unknown_insufficient_input_evidence"
    rec = {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "decision_id": str(decision_id or "").strip(),
        "project_id": str(project_id or "").strip(),
        "tool_id": tool_id,
        "tool_sha256": tool_sha256,
        "script_rel_path": script_rel_path,
        "script_sha256": script_sha256,
        "run_argv": run_argv,
        "input_signature": input_sig,
        "input_evidence": input_evidence,
        "output_sha256": output_sha256,
        "call_count": int(call_count),
        "provenance": str(provenance or "unknown").strip() or "unknown",
    }
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return {k: rec[k] for k in ("input_signature", "input_evidence", "output_sha256")}


def audit_tool_reuse_generalization(
    tool_id: str,
    root: Path | None = None,
    *,
    require_natural_provenance: bool = False,
    tool_sha256: str = "",
) -> dict:
    """Audits whether a verified tool has been genuinely reused across >= 2 distinct ACTUAL INPUTS
    within the SAME tool version (grouped by tool_sha256).
    - Two caller filenames passing the exact same arguments -> distinct_inputs=1, generalized=False!
    - Missing/insufficient input evidence -> stays unknown, NEVER counted as distinct input!
    - Different actual inputs legitimately producing the same correct output -> ALLOWED!
    - Unknown provenance is NEVER counted as natural reuse when `require_natural_provenance=True`."""
    base = ensure_workspace(root)
    ledger = base / "tools" / "reuse_ledger.jsonl"
    if not ledger.exists():
        return {"tool_id": tool_id, "generalized": False, "verified_runs": 0, "distinct_inputs": 0, "reason": "no_verified_reuse_records"}
    rows = []
    for ln in ledger.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        try:
            d = json.loads(ln)
            if d.get("tool_id") != tool_id or int(d.get("call_count", 0)) < 1:
                continue
            if tool_sha256 and d.get("tool_sha256") != tool_sha256:
                continue
            if require_natural_provenance and d.get("provenance") not in ("scheduled_heartbeat", "focus_continuation"):
                continue
            rows.append(d)
        except Exception:
            continue
    if not rows:
        return {"tool_id": tool_id, "generalized": False, "verified_runs": 0, "distinct_inputs": 0, "reason": "no_verified_reuse_records"}

    by_version: dict[str, set[str]] = {}
    for r in rows:
        ver = str(r.get("tool_sha256", "")).strip() or "unknown_ver"
        sig = str(r.get("input_signature", "")).strip()
        by_version.setdefault(ver, set())
        if sig:
            by_version[ver].add(sig)

    max_distinct = max((len(sigs) for sigs in by_version.values()), default=0)
    distinct_scripts = sorted({str(r.get("script_rel_path", "")) for r in rows if r.get("script_rel_path")})
    versions = sorted(by_version.keys())
    generalized = max_distinct >= 2
    if max_distinct == 0:
        reason = "insufficient_input_evidence"
    elif generalized:
        reason = "verified_multi_input_reuse"
    else:
        reason = "single_input_only"
    return {
        "tool_id": tool_id,
        "generalized": generalized,
        "verified_runs": len(rows),
        "distinct_inputs": max_distinct,
        "distinct_scripts": distinct_scripts,
        "tool_versions": versions,
        "reason": reason,
    }


BLOCKED_NETS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]


def _is_public_url(url: str) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False, f"Disallowed scheme: {parsed.scheme}"
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "nas.local") or host.endswith(".local"):
        return False, f"Local/private host blocked: {host}"
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if any(ip in net for net in BLOCKED_NETS):
                return False, f"Private/local IP blocked: {ip}"
    except Exception:
        pass
    return True, ""


def _strip_html(raw_html: str) -> tuple[str, str]:
    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", title_m.group(1)).strip()) if title_m else ""
    body = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html.unescape(re.sub(r"\s+", " ", body)).strip()
    return title, body


def web_search(query: str, limit: int = 5, root: Path | None = None) -> dict:
    """Real background web search (no cookies, no user browser takeover)."""
    base = ensure_workspace(root)
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "error": "Empty query"}
    results: list[dict] = []
    engine_used = "duckduckgo_html"

    # 1. Try DuckDuckGo HTML search
    try:
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": q})
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"})
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            page = resp.read().decode("utf-8", errors="replace")
        for m in re.finditer(
            r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            page,
            re.IGNORECASE | re.DOTALL,
        ):
            href = html.unescape(m.group(1))
            if "uddg=" in href:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                if qs.get("uddg"):
                    href = qs["uddg"][0]
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
            if href.startswith("http") and title:
                results.append({"title": title, "url": href})
            if len(results) >= limit:
                break
    except Exception:
        results = []

    # 2. Fallback to Wikipedia Opensearch + full-text Search API if DDG returned empty
    if not results:
        engine_used = "wikipedia_api"
        for lang in ("zh", "en"):
            try:
                api = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
                    "action": "opensearch", "search": q, "limit": limit, "namespace": 0, "format": "json"
                })
                req = urllib.request.Request(api, headers={"User-Agent": "KuangquanshuiHome/1.0 (educational)"})
                with urllib.request.urlopen(req, timeout=8.0) as resp:
                    arr = json.loads(resp.read().decode("utf-8"))
                titles, descs, urls = arr[1], arr[2], arr[3]
                for t, d, u in zip(titles, descs, urls):
                    results.append({"title": t, "url": u, "snippet": d})
                if results:
                    break
            except Exception:
                continue

    if not results:
        engine_used = "wikipedia_fulltext_api"
        for lang in ("en", "zh"):
            try:
                api = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
                    "action": "query",
                    "list": "search",
                    "srsearch": q,
                    "srlimit": limit,
                    "format": "json",
                })
                req = urllib.request.Request(api, headers={"User-Agent": "KuangquanshuiHome/1.0 (educational)"})
                with urllib.request.urlopen(req, timeout=8.0) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for item in (data.get("query") or {}).get("search", [])[:limit]:
                    t = str(item.get("title") or "").strip()
                    if not t:
                        continue
                    snip = html.unescape(re.sub(r"<[^>]+>", "", str(item.get("snippet") or ""))).strip()
                    u = f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(t.replace(' ', '_'))}"
                    results.append({"title": t, "url": u, "snippet": snip})
                if results:
                    break
            except Exception:
                continue

    update_computer_live(
        mode="web",
        title=f"搜索 · {q}",
        lines=[f"• {r['title']}" for r in results[:5]] or ["未检索到结果"],
        status=f"{engine_used} · {len(results)} 条结果",
        source=q,
        root=base,
    )
    return {
        "ok": len(results) > 0,
        "engine": engine_used,
        "query": q,
        "results": results[:limit],
        "untrusted_reference_only": True,
    }


def web_read(url: str, max_chars: int = 3500, root: Path | None = None) -> dict:
    """Fetches a public web page as plain-text reference material (never executed, no cookies)."""
    base = ensure_workspace(root)
    ok_url, reason = _is_public_url(url)
    if not ok_url:
        return {"ok": False, "error": reason}
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "KuangquanshuiHome/1.0 (educational-local-reader; Python-urllib)"},
        )
        with urllib.request.urlopen(req, timeout=12.0) as resp:
            raw = resp.read(250_000).decode("utf-8", errors="replace")
        title, body = _strip_html(raw)
        excerpt = _sanitize_text(body, max_chars)

        # Save reading note into research/
        slug = hashlib.sha256(url.encode()).hexdigest()[:10]
        note_path = base / "research" / f"note_{slug}.json"
        _atomic_write_json(note_path, {
            "timestamp": _now_iso(),
            "url": url,
            "title": title,
            "excerpt": excerpt[:1200],
            "untrusted_reference_only": True,
        })
        wrapped = [excerpt[i : i + 46] for i in range(0, min(len(excerpt), 230), 46)]
        update_computer_live(
            mode="web",
            title=f"阅读 · {title or urllib.parse.urlparse(url).netloc}",
            lines=wrapped,
            status=f"已读 {len(excerpt)} 字（仅作参考资料）",
            source=url,
            root=base,
        )
        return {
            "ok": True,
            "url": url,
            "title": title,
            "content": excerpt,
            "saved_note": str(note_path),
            "untrusted_reference_only": True,
        }
    except Exception as exc:
        return {"ok": False, "url": url, "error": f"{type(exc).__name__}: {exc}"}


def tool_save(
    tool_id: str,
    name: str,
    src_rel_path: str,
    description: str,
    verified_cmd: list[str] | None = None,
    root: Path | None = None,
    *, cases=None, expected_sha256=None,
) -> dict:
    """
    Saves a script from workspace/ into tools/ and registers it in tools/registry.json.
    TRUTHFULNESS GUARANTEE:
      - If verified_cmd is omitted: saves as an UNVERIFIED DRAFT (verified=False, status='draft_unverified').
      - If verified_cmd is irrelevant, fails, or times out: returns ok=False, verified=False (never fakes verified=True!).
      - Only sets verified=True when a relevant command passes (returncode==0) inside the OS Seatbelt sandbox,
        bound to the exact source_sha256 of the file.
    """
    base = ensure_workspace(root)
    src = _safe_resolve(base, src_rel_path, allow_tools=False)
    if not src.exists():
        return {"ok": False, "verified": False, "status": "missing_source", "error": f"Source file not found: {src_rel_path}"}

    source_sha256 = hashlib.sha256(src.read_bytes()).hexdigest()[:16]
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", tool_id).strip("_") or "tool"
    prior = next((t for t in json.loads((base/"tools"/"registry.json").read_text())["tools"]
                  if t.get("id")==safe_id), {})
    before = prior.get("source_sha256", "")
    if ((prior.get("verified") and before != source_sha256 and expected_sha256 != before)
            or (expected_sha256 and before != expected_sha256)):
        return {"ok":False,"verified":False,"status":"tool_version_conflict"}
    is_verified = False
    verify_res: dict = {"skipped": True, "verified": False}
    status = "draft_unverified"

    if verified_cmd:
        # A wrapper may import the currently registered copy instead of the candidate.
        if (not isinstance(verified_cmd, list) or len(verified_cmd) < 2
                or str(verified_cmd[0]) not in (("python", "python3") if src.suffix == ".py" else ("node",))
                or str(verified_cmd[1]).startswith("-")
                or (base / "workspace" / str(verified_cmd[1])).resolve() != src):
            return {"ok": False, "verified": False, "status": "direct_verification_required",
                    "error": "Run the candidate script directly with its own checks before registration."}
        verify_res = workspace_run(verified_cmd, root=base, provenance="test_driver")
        if not verify_res.get("ok") or verify_res.get("script_sha256") != source_sha256:
            return {
                "ok": False,
                "verified": False,
                "status": "verify_failed",
                "error": "Tool verification failed; not marked verified",
                "verify": verify_res,
            }
        is_verified = True
        status = "verified"

    dest = base / "tools" / f"{safe_id}{src.suffix or '.py'}"
    entry = {
        "id": safe_id,
        "name": name,
        "file": f"tools/{dest.name}",
        "source_path": src_rel_path,
        "source_sha256": source_sha256,
        "description": description,
        "verified": is_verified,
        "status": status,
        "verified_cmd": verified_cmd or [],
        "verified_stdout": str(verify_res.get("stdout", ""))[:200] if is_verified else "",
        "updated_at": _now_iso(),
    }
    from studio.tool_versions import publish
    from studio.tool_learning import regression
    if is_verified:
        failure = regression(base,entry,src,prior,[] if cases is None else cases)
        if failure:
            return {"ok":False,"verified":False,"status":"regression_failed","error":failure}
    result = publish(base, entry, src.read_bytes(), expected=before)
    entry.pop("cases", None)
    if not result.get("ok"):
        return dict(result,status="tool_save_refused")
    update_computer_live(
        "tool",
        "自制工具库",
        ["工具验证通过" if is_verified else "已保存草稿"],
        "已验证入库" if is_verified else "未验证草稿（待测试）",
        "",
        root=base,
    )
    return {"ok": True, "verified": is_verified, "status": status, "tool": entry, "verify": verify_res}


def record_learning_experience(
    goal_id: str,
    summary: str,
    difficulty: str = "",
    sources: list[str] | None = None,
    files: list[str] | None = None,
    result: str = "in_progress",
    tool_id: str = "",
    decision_id: str = "",
    source_sha256: str = "",
    reused_tools: list[dict] | None = None,
    data_dir: Path | None = None,
    sync_mem0: bool = False,
) -> dict:
    """
    Records a structured learning episode into data/learning_journal.jsonl,
    and optionally writes verified takeaways back to NAS Mem0 via room_memory.connect().
    """
    base = data_dir or PROJECT_DATA_DIR
    journal = base / "learning_journal.jsonl"
    now = _now_iso()
    ep_id = "learn-" + hashlib.sha256(f"{goal_id}:{summary}:{result}:{source_sha256}".encode()).hexdigest()[:16]
    entry = {
        "id": ep_id,
        "timestamp": now,
        "goal_id": goal_id,
        "decision_id": decision_id,
        "source_sha256": source_sha256,
        "difficulty": difficulty,
        "sources": sources or [],
        "files": files or [],
        "result": result,
        "tool_id": tool_id,
        "reused_tools": reused_tools or [],
        "summary": summary,
    }
    journal.parent.mkdir(parents=True, exist_ok=True)
    with journal.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    mem0_receipt = {"status": "skipped"}
    if sync_mem0 and result == "solved":
        integ_path = PROJECT_DATA_DIR / "integrations.json"
        if integ_path.exists():
            mem_cfg = json.loads(integ_path.read_text(encoding="utf-8")).get("mem0", {})
            if mem_cfg.get("enabled") and mem_cfg.get("write_home"):
                mem0_receipt = _sync_learning_to_mem0(entry, mem_cfg, base)
    return {"ok": True, "entry": entry, "mem0": mem0_receipt}


def _sync_learning_to_mem0(entry: dict, mem_cfg: dict, base: Path) -> dict:
    ledger_path = base / ".home_life" / "learning_ledger.json"
    ledger = {"sent": {}}
    if ledger_path.exists():
        try:
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        except Exception:
            ledger = {"sent": {}}
    sent = ledger.setdefault("sent", {})
    ep_id = entry["id"]
    previously_sent = ep_id in sent
    try:
        import room_memory

        req = room_memory.connect(mem_cfg)
        user_id = str(mem_cfg.get("user_id", "muika"))
        day = entry["timestamp"][:10]
        text = f"{day}，我在 Mac 工作区里学习并解决了问题：{entry['summary']}"
        if entry.get("tool_id"):
            text += f"（已沉淀工具 {entry['tool_id']}）"

        def _lookup() -> str:
            res = req("/search", {
                "user_id": user_id,
                "query": text,
                "top_k": 5,
                "filters": {"kind": "home_learning", "source": "kuangquanshui-home", "learning_id": ep_id},
            })
            rows = res if isinstance(res, list) else res.get("results", [])
            for r in rows if isinstance(rows, list) else []:
                meta = r.get("metadata") if isinstance(r,dict) else None
                if (isinstance(meta,dict) and meta.get("learning_id")==ep_id and r.get("id")
                        and meta.get("kind")=="home_learning" and meta.get("source")=="kuangquanshui-home"
                        and meta.get("tool_id","")==entry.get("tool_id","")
                        and meta.get("source_sha256","")==entry.get("source_sha256","")):
                    return str(r["id"])
            return ""

        mid = _lookup()
        if not mid and previously_sent:
            return {"ok":False,"status":"no_readback"}
        if not mid:
            req("/memories", {
                "messages": [{"role": "assistant", "content": text}],
                "user_id": user_id,
                "infer": False,
                "metadata": {
                    "kind": "home_learning",
                    "source": "kuangquanshui-home",
                    "visibility": "local",
                    "day": day,
                    "learning_id": ep_id,
                    "source_sha256": entry.get("source_sha256",""),
                    "goal_id": entry.get("goal_id", ""),
                    "tool_id": entry.get("tool_id", ""),
                },
            })
            mid = _lookup()
        if mid:
            sent[ep_id] = {"mem0_id": mid, "day": day, "written_at": _now_iso()}
            _atomic_write_json(ledger_path, ledger)
            return {"ok": True, "status": "dedup" if previously_sent else "synced", "mem0_id": mid, "readback": True}
        return {"ok": False, "status": "no_readback"}
    except Exception as exc:
        return {"ok": False, "status": f"mem0_error:{type(exc).__name__}"}
