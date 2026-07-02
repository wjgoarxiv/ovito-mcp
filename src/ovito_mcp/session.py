"""OVITOEngine -- a single dedicated worker thread that owns ALL OVITO access.

OVITO's global DataSet/Application and Pipeline objects are not documented thread-safe, and FastMCP
dispatches sync tools on a threadpool. So -- exactly like the sibling PyMOL server -- every OVITO
operation is marshalled onto one worker thread via a queue. Tools submit a callable ``fn(engine)``;
the engine holds the per-session pipelines in an LRU dict that is only ever touched on the worker
thread. ``import ovito`` happens lazily inside the worker (AFTER the stdout guard is installed).
"""

from __future__ import annotations

import queue
import threading
from collections import OrderedDict


class OVITOEngine:
    def __init__(self, max_sessions: int = 8):
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._start_error: BaseException | None = None
        self._sessions: "OrderedDict[str, dict]" = OrderedDict()
        self._counter = 0
        self.max_sessions = max_sessions

    # -- lifecycle -----------------------------------------------------------
    def start(self, timeout: float = 60.0) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="ovito-worker", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("OVITO worker thread did not become ready in time")
        if self._start_error is not None:
            raise RuntimeError(f"OVITO worker failed to start: {self._start_error!r}")

    def _loop(self) -> None:
        try:
            import ovito  # noqa: F401 -- import inside the worker, after protect_stdout()

            self._version = ovito.version_string
        except BaseException as e:  # pragma: no cover - startup failure path
            self._start_error = e
            self._ready.set()
            return

        self._ready.set()
        while True:
            item = self._q.get()
            if item is None:
                break
            fn, box = item
            try:
                box["result"] = fn(self)
            except BaseException as e:
                box["error"] = e
            finally:
                box["done"].set()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._q.put(None)
        self._thread.join(timeout=10)
        self._thread = None

    # -- dispatch ------------------------------------------------------------
    def call(self, fn, timeout: float = 300.0):
        """Run ``fn(engine)`` on the worker thread and return its result (re-raising errors)."""
        if self._thread is None:
            raise RuntimeError("OVITO engine is not started")
        box: dict = {"done": threading.Event()}
        self._q.put((fn, box))
        if not box["done"].wait(timeout):
            raise TimeoutError(f"OVITO operation exceeded {timeout:.0f}s")
        if "error" in box:
            raise box["error"]
        return box.get("result")

    # -- session registry (worker-thread only) -------------------------------
    def new_session(self, state: dict) -> str:
        """Register a session state dict, evicting the least-recently-used if over capacity."""
        self._counter += 1
        sid = f"s{self._counter}"
        self._sessions[sid] = state
        self._sessions.move_to_end(sid)
        while len(self._sessions) > self.max_sessions:
            old_sid, _ = self._sessions.popitem(last=False)
            import sys

            print(f"[ovito-mcp] evicted LRU session {old_sid} (max_sessions={self.max_sessions})", file=sys.stderr)
        return sid

    def get_session(self, sid: str) -> dict:
        from fastmcp.exceptions import ToolError

        if sid not in self._sessions:
            raise ToolError(f"Unknown session_id {sid!r}. Call create_session first; it may have been evicted.")
        self._sessions.move_to_end(sid)
        return self._sessions[sid]

    def drop_session(self, sid: str) -> bool:
        return self._sessions.pop(sid, None) is not None

    def list_session_ids(self) -> list[str]:
        return list(self._sessions.keys())
