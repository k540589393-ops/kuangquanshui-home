"""Shared JSON snapshot writer. Replace a complete file only after flushing its contents."""
import json
import os
import tempfile
from pathlib import Path


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as tf:
            tmp = Path(tf.name)
            json.dump(data, tf, ensure_ascii=False, indent=2)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
        raise


def _reverse_lines(stream, block_size=65536):
    """Snapshot the end once. Reassemble records before decoding UTF-8."""
    end = stream.seek(0, os.SEEK_END)
    parts = []
    at_end = True
    while end:
        size = min(end, block_size)
        end -= size
        stream.seek(end)
        chunk = stream.read(size)
        if len(chunk) != size:
            # A concurrent truncate invalidates the offsets. Do not splice
            # together events belonging to different versions of the log.
            raise OSError("journal changed during read")
        rows = chunk.split(b"\n")
        if len(rows) > 1:
            parts.append(rows.pop())
            last = b"".join(reversed(parts))
            if last or not at_end:
                yield last
            at_end = False
            parts.clear()
            for i in range(len(rows) - 1, 0, -1):
                yield rows[i]
        parts.append(rows[0])
    if parts:
        yield b"".join(reversed(parts))


def recent_jsonl(path: Path, limit: int, *, count_blank=False, valid_only=False) -> list:
    """Read a chronological tail, preserving each caller's window semantics.

    Most ledgers count nonblank lines, including incomplete writes. The wake
    gate counts physical lines. The dialogue inbox counts valid messages.
    No read repairs, truncates or caches a resident file.
    """
    if limit <= 0:
        return []
    try:
        stream = path.open("rb")
    except FileNotFoundError:
        return []
    with stream:
        result = []
        remaining = limit
        for raw in _reverse_lines(stream):
            if not raw.strip():
                if not count_blank:
                    continue
            else:
                try:
                    line = raw.decode("utf-8").strip()
                    if not line and not count_blank:
                        continue
                    row = json.loads(line)
                    if isinstance(row, dict):
                        result.append(row)
                    elif valid_only:
                        continue
                except (ValueError, RecursionError):
                    if valid_only:
                        continue
            remaining -= 1
            if not remaining:
                break
        result.reverse()
        return result
