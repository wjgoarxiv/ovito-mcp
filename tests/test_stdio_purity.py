"""stdio purity gate: OVITO's C++/Qt core must never leak bytes onto fd 1 (the JSON-RPC channel).

Launch the server as a real subprocess over stdio, perform the MCP initialize handshake, and assert
the first stdout line parses as clean JSON-RPC. If the stdout guard failed, native chatter would
prefix the stream and json.loads would raise.
"""

import importlib.util
import json
import os
import subprocess
import sys
import threading

import pytest

# The server subprocess imports ovito on its own worker thread; don't import it here (thread-affine).
pytestmark = pytest.mark.skipif(importlib.util.find_spec("ovito") is None, reason="ovito not installed")


def _read_line(pipe, box):
    box["line"] = pipe.readline()


@pytest.mark.timeout(90)
def test_stdout_is_pure_jsonrpc():
    proc = subprocess.Popen(
        [sys.executable, "-m", "ovito_mcp"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=dict(os.environ),
    )
    init = {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "purity-test", "version": "0"}},
    }
    try:
        proc.stdin.write(json.dumps(init) + "\n")
        proc.stdin.flush()
        box: dict = {}
        t = threading.Thread(target=_read_line, args=(proc.stdout, box), daemon=True)
        t.start()
        t.join(timeout=75)
        line = box.get("line", "")
        assert line and line.strip(), f"no stdout response (server may have crashed); stderr tail: {proc.stderr.read()[-500:]!r}"
        msg = json.loads(line)  # raises if OVITO leaked non-JSON onto fd 1
        assert msg.get("jsonrpc") == "2.0"
        assert msg.get("id") == 1
        assert "result" in msg or "error" in msg
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
