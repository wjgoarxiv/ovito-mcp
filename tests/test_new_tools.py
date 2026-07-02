"""Lane E e2e tests for the v0.2.0 tool wiring (F1-F5, F7, F8).

Driven through the real server with an in-memory FastMCP client (like tests/test_mcp_e2e.py).

Threading: `ovito` binds permanently to the first thread that imports it, and a stop+restart on a
fresh thread segfaults. The whole suite funnels OVITO work through the server's single ENGINE worker
thread; this test joins that discipline via the server lifespan (which no longer stops the engine, so
several in-process client sessions safely share one worker). We NEVER import ovito on the main thread
-- `importlib.util.find_spec` gates availability without importing (never pytest.importorskip).
"""

import asyncio
import importlib.util
import math
import os
import tempfile

import pytest

from fastmcp import Client  # no ovito import at module top

from ovito_mcp.analysis.cage import classify_grade  # pure-Python; safe on the main thread
from ovito_mcp.server import mcp

HAS_OVITO = importlib.util.find_spec("ovito") is not None

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
SII = os.path.join(EX, "sII_222_S2.gro")
SI = os.path.join(EX, "sI_222_S1.gro")
SI_GUESTS = os.path.join(EX, "sI_222_S1_guests.gro")


def _data(res):
    return getattr(res, "data", None) or getattr(res, "structured_content", None)


def _write_two_frame_xyz() -> str:
    """A synthetic 2-frame extended-XYZ source (for render_animation). Returns an absolute path."""
    fd, path = tempfile.mkstemp(suffix=".xyz")
    with os.fdopen(fd, "w") as fh:
        for shift in (0.0, 0.5):
            fh.write("2\n")
            fh.write('Lattice="10.0 0.0 0.0 0.0 10.0 0.0 0.0 0.0 10.0" Properties=species:S:1:pos:R:3\n')
            fh.write(f"C 1.0 1.0 1.0\nC {2.0 + shift} {2.0 + shift} {2.0 + shift}\n")
    return path


# --------------------------------------------------------------------------- #
# F7 -- HTTP transport dispatch (pure; no ovito, no real bind)
# --------------------------------------------------------------------------- #
def test_main_transport_dispatch(monkeypatch):
    """main() dispatches mcp.run() by OVITO_MCP_TRANSPORT; the stdout guard always runs first."""
    import ovito_mcp.server as srv
    import ovito_mcp.stdio_guard as sg
    from ovito_mcp.__main__ import main

    calls: list = []
    guard_ran: list = []
    monkeypatch.setattr(sg, "protect_stdout", lambda: guard_ran.append(True))
    monkeypatch.setattr(srv.mcp, "run", lambda *a, **k: calls.append((a, k)))

    # Default -> stdio: mcp.run() with no transport args.
    monkeypatch.delenv("OVITO_MCP_TRANSPORT", raising=False)
    main()
    assert guard_ran, "protect_stdout must run before mcp.run"
    assert calls[-1] == ((), {})

    # http -> mcp.run(transport='http', host=..., port=...).
    monkeypatch.setenv("OVITO_MCP_TRANSPORT", "http")
    monkeypatch.setenv("OVITO_MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("OVITO_MCP_PORT", "9137")
    main()
    _a, kw = calls[-1]
    assert kw["transport"] == "http"
    assert kw["host"] == "127.0.0.1"
    assert kw["port"] == 9137

    # http with defaults (no host/port env) -> 127.0.0.1:8000.
    monkeypatch.delenv("OVITO_MCP_HOST", raising=False)
    monkeypatch.delenv("OVITO_MCP_PORT", raising=False)
    main()
    _a, kw = calls[-1]
    assert kw["host"] == "127.0.0.1" and kw["port"] == 8000


# --------------------------------------------------------------------------- #
# F1 -- GRADE confidence formula golden (documented Rust 60-cage sII reference)
# --------------------------------------------------------------------------- #
def test_classify_grade_confidence_formula():
    """The documented GRADE golden {128x 5^12, 60x 5^12 6^4} -> sII, confidence 0.93."""
    grade = classify_grade({"5^12": 128, "5^12 6^4": 60})
    assert grade["structure"] == "sII"
    assert abs(grade["confidence"] - 0.93) < 0.01, grade


# --------------------------------------------------------------------------- #
# F1-F8 -- tool wiring end-to-end (requires ovito)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not HAS_OVITO, reason="ovito not installed")
def test_new_tools_e2e():
    asyncio.run(_run_new_tools_e2e())


async def _run_new_tools_e2e():
    async with Client(mcp) as c:
        # ---- sII structure session ----
        s = _data(await c.call_tool("create_session", {"path": SII}))
        sid = s["session_id"]

        # F1: classify_structure now also returns a GRADE confidence.
        cs = _data(await c.call_tool("classify_structure", {"session_id": sid}))
        assert cs["structure"] == "sII"
        # The Python port perceives 64 large cages (FROZEN golden) -> ideal 128/64==2 -> confidence 1.00.
        # (The documented 0.93 corresponds to the Rust engine's 60-cage count; the confidence *formula*
        # is pinned to 0.93 in test_classify_grade_confidence_formula above. Both are valid goldens.)
        assert abs(cs["confidence"] - 1.00) < 0.01, cs

        # F2: HTR (primitive-ring) method returns cages and reports which method it used.
        htr = _data(await c.call_tool("identify_cages", {"session_id": sid, "method": "htr"}))
        assert htr["method"] == "htr"
        assert htr["n_cages"] > 0 and htr["cage_counts"], htr

        # F3: per-water order-parameter map (summary only) has a finite mean in the unit range.
        opm = _data(await c.call_tool("order_parameters_map", {"session_id": sid, "kind": "f4"}))
        assert opm["property"] == "F4" and opm["n_waters"] == 1088
        assert math.isfinite(opm["mean"]) and -1.0 <= opm["min"] <= opm["max"] <= 1.0, opm

        # F3: render_snapshot(color_by='F4') returns an inline PNG.
        img = (await c.call_tool(
            "render_snapshot", {"session_id": sid, "width": 160, "height": 120, "color_by": "F4"}
        )).content[0]
        assert getattr(img, "data", None)

        # F4: cage-overlay render returns an inline PNG.
        rc = (await c.call_tool(
            "render_cages", {"session_id": sid, "width": 160, "height": 120}
        )).content[0]
        assert getattr(rc, "data", None)

        # F8: Voronoi summary (mean volume > 0) and self-reference Wigner-Seitz (0 vacancies).
        vor = _data(await c.call_tool("voronoi_analysis", {"session_id": sid}))
        assert vor["mean_volume"] > 0, vor
        ws = _data(await c.call_tool("wigner_seitz", {"session_id": sid, "ref_frame": 0}))
        assert ws["vacancy_count"] == 0, ws

        # ---- F5: merged guest-source occupancy on sI (waters + separate CO2 file) ----
        s2 = _data(await c.call_tool("create_session", {"path": SI}))
        sid2 = s2["session_id"]
        lg = _data(await c.call_tool("load_guests", {"session_id": sid2, "guest_path": SI_GUESTS}))
        assert lg["n_guest_atoms"] == 64, lg
        occ = _data(await c.call_tool("cage_occupancy", {"session_id": sid2}))
        assert occ["total_cages"] == 64 and occ["occupied"] == 64, occ  # 64/64 occupied
        assert occ["guest_source"] is not None

        # ---- F8: render_animation on a synthetic 2-frame source returns an existing file path ----
        two = _write_two_frame_xyz()
        try:
            s3 = _data(await c.call_tool("create_session", {"path": two}))
            assert s3["n_frames"] == 2
            anim = _data(await c.call_tool(
                "render_animation",
                {"session_id": s3["session_id"], "start": 0, "end": 1, "width": 128, "height": 96, "fps": 5},
            ))
            assert os.path.exists(anim["path"]) and os.path.getsize(anim["path"]) > 0, anim
            os.unlink(anim["path"])
        finally:
            os.unlink(two)

        await c.call_tool("close_session", {"session_id": sid})
