"""Lane A tests: GRADE confidence (F1) + HTR primitive-ring mode (F2).

Pure analysis path (parse_gro -> Cell -> cage functions); no OVITO required.

- classify_grade reproduces the documented GRADE confidence goldens.
- identify_cages(primitive_only=False) (TRACE) stays byte-identical to today's goldens.
- identify_cages(primitive_only=True) (HTR) counts are pinned to the PORT's own output
  (not the Rust HTR numbers) so the primitive-ring path is regression-guarded.
"""

import math
import os

from ovito_mcp.analysis.cage import classify_grade, classify_structure, identify_cages
from ovito_mcp.analysis.geometry import Cell
from ovito_mcp.analysis.gro import parse_gro

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def _load(name):
    waters, guests, box = parse_gro(os.path.join(EX, name))
    return waters, guests, Cell.from_box(box)


# --- F1: GRADE confidence -------------------------------------------------

def test_classify_grade_sI():
    """sI fixture -> label sI, ideal n_51262/n_512 == 3 -> confidence 1.00."""
    waters, _g, cell = _load("sI_222_S1.gro")
    counts = identify_cages(waters, cell, 0.36, 35.0)["counts"]
    grade = classify_grade(counts)
    assert grade["structure"] == "sI"
    assert math.isclose(grade["confidence"], 1.00, abs_tol=0.01), grade


def test_classify_grade_sII():
    """Documented ClavisCage GRADE golden (128x 5^12, 60x 5^12 6^4) -> sII, conf 0.93.

    128/60 = 2.133 deviates from the ideal ratio 2, so the confidence formula yields
    ~0.933 -> 0.93. (The Python port perceives 64 large cages, which would give 1.00;
    this test pins the confidence *formula* against the authoritative GRADE value.)
    """
    counts = {"5^12": 128, "5^12 6^4": 60}
    grade = classify_grade(counts)
    assert grade["structure"] == "sII"
    assert math.isclose(grade["confidence"], 0.93, abs_tol=0.01), grade


# --- F2: TRACE default unchanged -----------------------------------------

def test_trace_default_sII_frozen():
    """identify_cages default (TRACE) must reproduce today's sII golden exactly."""
    waters, _g, cell = _load("sII_222_S2.gro")
    res = identify_cages(waters, cell, 0.36, 35.0)
    assert res["counts"] == {"5^12": 128, "5^12 6^4": 64}, res["counts"]
    assert classify_structure(res["counts"]) == "sII"


def test_trace_default_sI_frozen():
    """identify_cages default (TRACE) must reproduce today's sI golden exactly."""
    waters, _g, cell = _load("sI_222_S1.gro")
    res = identify_cages(waters, cell, 0.36, 35.0)
    assert res["counts"] == {"5^12": 16, "5^12 6^2": 48}, res["counts"]
    assert classify_structure(res["counts"]) == "sI"


# --- F2: HTR primitive-ring mode (port-pinned) ---------------------------

def test_htr_primitive_sII_pinned():
    """HTR (primitive_only=True) on sII: pin the PORT's own counts (not Rust HTR)."""
    waters, _g, cell = _load("sII_222_S2.gro")
    res = identify_cages(waters, cell, 0.36, 35.0, primitive_only=True)
    # Crystalline sII rings are already chordless -> HTR post-filter drops none.
    assert res["counts"] == {"5^12": 128, "5^12 6^4": 64}, res["counts"]


def test_htr_primitive_sI_pinned():
    """HTR (primitive_only=True) on sI: pin the PORT's own counts (not Rust HTR)."""
    waters, _g, cell = _load("sI_222_S1.gro")
    res = identify_cages(waters, cell, 0.36, 35.0, primitive_only=True)
    assert res["counts"] == {"5^12": 16, "5^12 6^2": 48}, res["counts"]
