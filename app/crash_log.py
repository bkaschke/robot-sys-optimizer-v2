"""Crash log (GitHub #9): the app closing with no message left nothing to go on.

``install(folder)`` opens ``logs/session-<time>.txt`` and points ``faulthandler`` at it (hard
crashes: access violations, aborts in native code, with every thread's Python stack), and records
uncaught Python errors there too (main thread, worker threads, Qt slots). A clean exit deletes an
empty session file. At the next start ``leftover(folder)`` finds a session file that was not cleaned
up (the app died) or holds errors, renames it ``crash-<time>.txt`` and returns its path so the window
can say where it is. Nothing is sent anywhere.
"""

from __future__ import annotations

import faulthandler
import sys
import threading
import time
import traceback
from pathlib import Path

KEEP = 20  # crash logs kept (oldest deleted)
_state: dict = {}


def logs_dir(root: Path) -> Path:
    return Path(root) / "logs"


def leftover(root: Path) -> Path | None:
    """The newest log of a session that crashed (renamed crash-*.txt), else None."""
    d = logs_dir(root)
    if not d.is_dir():
        return None
    found = None
    for f in sorted(d.glob("session-*.txt")):
        if f == _state.get("path"):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not text:
            f.unlink(missing_ok=True)
            continue
        dest = f.with_name(f.name.replace("session-", "crash-"))
        try:
            f.replace(dest)
        except OSError:
            dest = f
        found = dest
    crashes = sorted(d.glob("crash-*.txt"))
    for old in crashes[:-KEEP]:
        old.unlink(missing_ok=True)
    return found


def install(root: Path, on_error=None) -> Path:
    """Start logging into a new session file; ``on_error(path, text)`` is called (any thread) after
    an uncaught Python error was written."""
    d = logs_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"session-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    f = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - open for the whole session
    _state.update(path=path, file=f, on_error=on_error, errors=0)
    faulthandler.enable(file=f, all_threads=True)

    def write(kind: str, etype, value, tb) -> None:
        text = "".join(traceback.format_exception(etype, value, tb))
        f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {kind} ===\n{text}")
        f.flush()
        _state["errors"] += 1
        cb = _state.get("on_error")
        if cb is not None:
            try:
                cb(path, text)
            except Exception:  # noqa: BLE001 - the error report must not raise
                pass

    prev_hook = sys.excepthook

    def hook(etype, value, tb):
        write("uncaught error", etype, value, tb)
        if prev_hook not in (sys.__excepthook__, hook):
            prev_hook(etype, value, tb)
        else:
            sys.__excepthook__(etype, value, tb)

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        write(
            f"uncaught error in thread {getattr(args.thread, 'name', '?')}",
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
        )

    sys.excepthook = hook
    threading.excepthook = thread_hook
    return path


def close() -> None:
    """Clean exit: stop logging; an empty session file is deleted."""
    f, path = _state.get("file"), _state.get("path")
    if f is None:
        return
    try:
        faulthandler.disable()
    except Exception:  # noqa: BLE001
        pass
    f.close()
    if path is not None and _state.get("errors", 0) == 0:
        Path(path).unlink(missing_ok=True)
    _state.clear()
