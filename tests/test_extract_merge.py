"""Merged guest-source occupancy (F5): waters and guests loaded from two separate files.

Waters come from ``sI_222_S1.gro`` and CO2 guests from the guest-only ``sI_222_S1_guests.gro`` (no
waters). ``merge_guest_source`` combines them on the water box; a fully-occupied sI supercell gives
64 cages, all occupied. Requires ``ovito``; skipped otherwise.

Threading: ``ovito`` binds permanently to the first thread that imports it, so a process may use it
on EXACTLY ONE thread for its whole lifetime (a stop+restart on a fresh thread segfaults). The suite
already funnels all OVITO work through the server's single ``ENGINE`` worker thread; this test joins
that discipline -- it marshals the load onto that same worker via ``ENGINE.call`` and NEVER imports
ovito on the main thread (``find_spec`` gates availability without importing). It starts the shared
engine idempotently and does NOT stop it, leaving teardown to the server lifespan used by the e2e
test, so the two in-process ovito tests share one worker thread instead of spawning a second.
"""

import importlib.util
import os

import pytest

pytestmark = pytest.mark.skipif(importlib.util.find_spec("ovito") is None, reason="ovito not installed")

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def _merge_on_worker(_engine):
    # Runs on the ovito-worker thread -- the only place `import ovito` is allowed in this process.
    from ovito.io import import_file

    from ovito_mcp.analysis.cage import cage_occupancy
    from ovito_mcp.extract import merge_guest_source

    data_waters = import_file(os.path.join(EX, "sI_222_S1.gro")).compute(0)
    data_guests = import_file(os.path.join(EX, "sI_222_S1_guests.gro")).compute(0)

    waters, guests, cell = merge_guest_source(data_waters, data_guests)
    occ = cage_occupancy(waters, guests, cell)
    return len(waters), len(guests), occ


def test_merge_guest_source_sI_occupancy():
    from ovito_mcp.server import ENGINE  # module-level singleton; server.py imports no ovito at top

    ENGINE.start()  # idempotent: no-op if already running (e.g. reused across ovito tests)
    n_waters, n_guests, occ = ENGINE.call(_merge_on_worker)

    assert n_waters == 368  # sI 2x2x2 supercell
    assert n_guests == 64   # one CO2 per cage, taken from the SECOND (guest-only) source
    assert occ["total_cages"] == 64
    assert occ["occupied"] == 64  # 100% sI occupancy
