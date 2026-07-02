"""End-to-end MCP test: drive the real server (in-memory FastMCP client) through the OVITO pipeline
and the extraction seam. Requires the `ovito` module; skipped otherwise.
"""

import asyncio
import importlib.util
import os

import pytest

# NOTE: never import `ovito` on the main thread — its Qt core is thread-affine and the engine
# imports/uses it on its worker thread. find_spec locates without importing.
pytestmark = pytest.mark.skipif(importlib.util.find_spec("ovito") is None, reason="ovito not installed")

from fastmcp import Client  # noqa: E402

from ovito_mcp.server import mcp  # noqa: E402

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
SII = os.path.join(EX, "sII_222_S2.gro")


def _data(res):
    return getattr(res, "data", None) or getattr(res, "structured_content", None)


def test_full_pipeline_sII():
    asyncio.run(_run_full_pipeline_sII())


async def _run_full_pipeline_sII():
    async with Client(mcp) as c:
        s = _data(await c.call_tool("create_session", {"path": SII}))
        sid = s["session_id"]
        assert s["n_atoms"] == 3264
        assert set(s["particle_types"]) == {"H", "O"}

        info = _data(await c.call_tool("get_trajectory_info", {"session_id": sid}))
        assert info["cell"]["pbc"] == [True, True, True]

        rdf = _data(await c.call_tool("compute_rdf", {"session_id": sid, "cutoff": 5.0, "bins": 100}))
        assert len(rdf["r"]) == 100 and max(rdf["g_r"]) > 5  # sharp crystalline peak

        co = _data(await c.call_tool("coordination_analysis", {"session_id": sid, "cutoff": 3.5}))
        assert 10 <= co["mean"] <= 14

        op = _data(await c.call_tool("order_parameters", {"session_id": sid}))
        assert abs(op["F4"] - 0.9649) < 0.01 and op["hydrate_like"] is True

        hb = _data(await c.call_tool("hbond_network", {"session_id": sid}))
        assert abs(hb["mean_coordination"] - 4.0) < 0.2  # tetrahedral

        cg = _data(await c.call_tool("identify_cages", {"session_id": sid}))
        assert cg["cage_counts"].get("5^12") == 128
        assert cg["cage_counts"].get("5^12 6^4") == 64
        assert cg["structure"] == "sII"

        img = (await c.call_tool("render_snapshot", {"session_id": sid, "width": 240, "height": 180})).content[0]
        assert getattr(img, "data", None)  # inline PNG bytes/b64 present

        await c.call_tool("close_session", {"session_id": sid})
