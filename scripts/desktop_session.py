"""macOS login-session supervisor. No login item, artificial heartbeat or replay."""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import math
import os
from pathlib import Path
import plistlib
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LABEL = "local.kqs.home.desktop"
PORT = 17890
LOG = DATA / ".desktop_health.jsonl"


def log(kind, **fields):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(dict(at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                                event=kind, **fields)) + "\n")


def occupied():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def zombie_children(pid):
    # Count direct children only. Never read command lines or retain process lists.
    try:
        table = subprocess.check_output(
            ["/bin/ps", "-axo", "pid=,ppid=,stat="], timeout=4, text=True)
        seen_parent = False
        count = 0
        for row in table.splitlines():
            child, parent, status = row.split()
            seen_parent |= int(child) == pid
            if int(parent) == pid and status.startswith("Z"):
                count += 1
        return count if seen_parent else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def sample(pid):
    # Never persist room contents, prompts, memories or user data.
    result = {"pid": pid, "bridge": False}
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
            state = json.load(r)
        if type(state.get("room_pid")) is not int or state["room_pid"] != pid:
            return result
        result.update(bridge=state.get("home_live") is True, paused=state.get("autonomy_paused") is not False)
        for key in ("items", "fps", "nodes", "orphans", "draw_calls", "primitives", "video_kib"):
            value = state.get(key)
            if key == "fps" and type(value) is float and math.isfinite(value) and value >= 0:
                value = round(value)
            if type(value) is int and value >= 0:
                result[key] = value
        result["rss_kb"] = int(subprocess.check_output(
            ["/bin/ps", "-o", "rss=", "-p", str(pid)], timeout=4))
        fd_list = subprocess.check_output(
            ["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), "-Ff"], timeout=5)
        result["fds"] = sum(x.startswith(b"f") and x[1:].isdigit() for x in fd_list.splitlines())
        result["zombie_children"] = zombie_children(pid)
    except Exception as e:
        result["probe_error"] = type(e).__name__
    return result


def restart_delay(code, failures):
    # Normal menu quit, orderly termination and explicit force quit stay stopped.
    if code in (0, -signal.SIGINT, -signal.SIGTERM, -signal.SIGKILL) or failures >= 3:
        return None
    return 10 * 2 ** failures


def supervise(executable):
    with (DATA / ".desktop.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        stopping = False
        child = None

        def stop(*_):
            nonlocal stopping
            stopping = True
            if child is not None and child.poll() is None:
                child.terminate()

        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, stop)
        failures = 0
        while not stopping:
            if occupied():
                log("port_busy")
                return 0
            start = time.monotonic()
            child = subprocess.Popen([executable, "--path", str(ROOT)], cwd=ROOT)
            log("started", pid=child.pid)
            timeout = 12
            while child.poll() is None:
                try:
                    child.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    log("sample", **sample(child.pid))
                    timeout = 120
            if time.monotonic() - start >= 1800:
                failures = 0
            delay = None if stopping else restart_delay(child.returncode, failures)
            log("exit", pid=child.pid, returncode=child.returncode, retry_seconds=delay)
            if delay is None:
                return 0
            failures += 1
            for _ in range(delay):
                if stopping:
                    return 0
                time.sleep(1)
    return 0


def launch():
    if occupied():
        print("Desktop port in use. No additional process started.")
        return 0
    godot = shutil.which("godot")
    if not godot:
        raise SystemExit("Godot not found")
    domain = f"gui/{os.getuid()}"
    service = f"{domain}/{LABEL}"
    ctl = "/bin/launchctl"
    if subprocess.run([ctl, "print", service], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode == 0:
        # kickstart without -k never replaces a running service.
        return subprocess.call([ctl, "kickstart", service])
    job = DATA / ".desktop_session.plist"
    path = [str(Path(godot).parent)]
    if shutil.which("node"):
        path.append(str(Path(shutil.which("node")).parent))
    path += ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    props = dict(Label=LABEL, RunAtLoad=True, KeepAlive=False, WorkingDirectory=str(ROOT),
                 ProgramArguments=["/usr/bin/python3", "-B", str(Path(__file__).resolve()), "--watch", godot],
                 EnvironmentVariables={"PATH": ":".join(dict.fromkeys(path)), "HOME": str(Path.home()),
                                       "LANG": "en_US.UTF-8"})
    job.write_bytes(plistlib.dumps(props))
    return subprocess.call([ctl, "bootstrap", domain, str(job)])


if __name__ == "__main__":
    os.umask(0o077)
    DATA.mkdir(exist_ok=True)
    if len(sys.argv) == 3 and sys.argv[1] == "--watch":
        sys.exit(supervise(sys.argv[2]))
    sys.exit(launch())
