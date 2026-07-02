"""Render-tool options: OSPRay/Tachyon renderers, Ortho/Perspective projections, and the
cage-overlay render all return valid inline PNGs. Requires ovito; skipped otherwise.
"""

import asyncio
import base64
import importlib.util
import os

import pytest

pytestmark = pytest.mark.skipif(importlib.util.find_spec("ovito") is None, reason="ovito not installed")

from fastmcp import Client  # noqa: E402

from ovito_mcp.server import mcp  # noqa: E402

SII = os.path.join(os.path.dirname(__file__), "..", "examples", "sII_222_S2.gro")

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _png_bytes(res):
    c = res.content[0]
    data = getattr(c, "data", None)
    if isinstance(data, str):
        data = base64.b64decode(data)
    return data


def test_render_options():
    asyncio.run(_run())


async def _run():
    async with Client(mcp) as c:
        s = getattr(await c.call_tool("create_session", {"path": SII}), "data")
        sid = s["session_id"]
        # default render_snapshot (ospray + ortho)
        img = _png_bytes(await c.call_tool("render_snapshot", {"session_id": sid, "width": 256, "height": 192}))
        assert img[:8] == PNG_MAGIC and len(img) > 2000
        # explicit tachyon + perspective
        img2 = _png_bytes(await c.call_tool("render_snapshot", {"session_id": sid, "width": 256, "height": 192,
                                                                "renderer": "tachyon", "projection": "perspective"}))
        assert img2[:8] == PNG_MAGIC
        # cage overlay render (ospray + ortho default)
        img3 = _png_bytes(await c.call_tool("render_cages", {"session_id": sid, "width": 256, "height": 192}))
        assert img3[:8] == PNG_MAGIC and len(img3) > 2000
        await c.call_tool("close_session", {"session_id": sid})
