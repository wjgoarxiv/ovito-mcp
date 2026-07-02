"""Full-structure golden tests for the reused hydrate analysis layer.

Values are pinned from the ClavisCage engine and the reused Python port (see docs/GOLDEN_REFERENCES.md).
This is the Layer-2 (full-structure) gate; the subset F4 anchor is the Layer-1 (formula-parity) gate.
Pure analysis path — no OVITO required.
"""

import math
import os

from ovito_mcp.analysis.cage import classify_structure, identify_cages
from ovito_mcp.analysis.geometry import Cell
from ovito_mcp.analysis.gro import parse_gro
from ovito_mcp.analysis.order_params import calculate_f3, calculate_f4

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def _load(name):
    waters, guests, box = parse_gro(os.path.join(EX, name))
    return waters, guests, Cell.from_box(box)


def test_sII_full_structure_golden():
    waters, _guests, cell = _load("sII_222_S2.gro")
    assert len(waters) == 1088
    res = identify_cages(waters, cell, 0.36, 35.0)
    assert res["counts"].get("5^12") == 128
    assert res["counts"].get("5^12 6^4") == 64
    assert classify_structure(res["counts"]) == "sII"
    f4, _ = calculate_f4(waters, cell, 0.35)
    assert abs(f4 - 0.9649) < 0.01  # full-structure sII F4
    f3 = calculate_f3(waters, cell, 0.35)
    assert f3 <= 0.04  # hydrate-like


def test_sII_formula_parity_anchor():
    # Layer-1: F4 on the first 10 waters == cross-validated ClavisCage/F4SPC value.
    waters, _g, cell = _load("sII_222_S2.gro")
    f4s, _ = calculate_f4(waters[:10], cell, 0.35)
    assert math.isclose(f4s, 0.926698, abs_tol=1e-5)


def test_sI_full_structure_golden():
    waters, _guests, cell = _load("sI_222_S1.gro")
    assert len(waters) == 368
    res = identify_cages(waters, cell, 0.36, 35.0)
    assert res["counts"].get("5^12") == 16
    assert res["counts"].get("5^12 6^2") == 48
    assert classify_structure(res["counts"]) == "sI"
