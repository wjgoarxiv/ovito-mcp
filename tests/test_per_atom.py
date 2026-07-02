"""Per-water F3/F4 order parameters (Lane B / feature F3).

Pure analysis path on examples/sII_222_S2.gro -- no OVITO required, so no ovito import here.

Scalar-vs-per-atom relationship
-------------------------------
F4: the scalar ``calculate_f4`` is PAIR-weighted -- ``sum(cos3phi) / n_pairs`` with each O-O
neighbor pair counted once. ``calculate_f4_per_atom`` is WATER-weighted -- per_atom[i] is the mean
of the same ``cos3phi`` terms over the pairs that touch water i (each pair feeds BOTH endpoints).
So mean(per_atom) is NOT the scalar in general; the exact invariant is the pair-weighted
reconstruction::

    f4_scalar == sum(per_atom[i] * degree[i]) / (2 * n_pairs)

(In a uniform-coordination crystal like sII every water has degree 4, so here mean(per_atom) also
happens to equal the scalar -- but the reconstruction is the definition that holds in general.)

F3: ``calculate_f3`` is the mean of the same local per-water value over waters that have at least
one neighbor triplet, so ``calculate_f3 == mean(per_atom over waters with a triplet)``. Each local
F3 is a mean of squared terms, hence always >= 0.
"""

import os

import numpy as np

from ovito_mcp.analysis.geometry import Cell, neighbor_pairs
from ovito_mcp.analysis.gro import parse_gro
from ovito_mcp.analysis.order_params import (
    calculate_f3,
    calculate_f3_per_atom,
    calculate_f4,
    calculate_f4_per_atom,
)

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
CUTOFF = 0.35


def _load():
    waters, _guests, box = parse_gro(os.path.join(EX, "sII_222_S2.gro"))
    return waters, Cell.from_box(box)


def test_per_atom_lengths_and_finite():
    waters, cell = _load()
    f4a = calculate_f4_per_atom(waters, cell, CUTOFF)
    f3a = calculate_f3_per_atom(waters, cell, CUTOFF)
    assert f4a.shape == (1088,)
    assert f3a.shape == (1088,)
    assert np.isfinite(f4a).all()
    assert np.isfinite(f3a).all()


def test_per_atom_f4_in_unit_range_and_hydrate_mean():
    waters, cell = _load()
    f4a = calculate_f4_per_atom(waters, cell, CUTOFF)
    assert f4a.min() >= -1.0 and f4a.max() <= 1.0
    # sII is a crystalline hydrate frame -> strongly positive local F4.
    assert 0.6 <= float(f4a.mean()) <= 1.0


def test_per_atom_f3_nonnegative():
    waters, cell = _load()
    f3a = calculate_f3_per_atom(waters, cell, CUTOFF)
    assert (f3a >= 0.0).all()


def test_f4_pair_weighted_reconstruction_matches_scalar():
    """The chosen relationship: scalar F4 == sum(per_atom * degree) / (2 * n_pairs)."""
    waters, cell = _load()
    f4a = calculate_f4_per_atom(waters, cell, CUTOFF)
    f4_scalar, n_pairs = calculate_f4(waters, cell, CUTOFF)

    o = np.array([w[0] for w in waters], dtype=float)
    degree = np.zeros(len(o), dtype=int)
    for i, j in neighbor_pairs(o, cell, CUTOFF):
        degree[i] += 1
        degree[j] += 1

    recon = float((f4a * degree).sum()) / (2 * n_pairs)
    assert abs(recon - f4_scalar) < 1e-9, (recon, f4_scalar)


def test_f3_scalar_is_mean_of_local_values():
    waters, cell = _load()
    f3a = calculate_f3_per_atom(waters, cell, CUTOFF)
    f3_scalar = calculate_f3(waters, cell, CUTOFF)
    # Waters with a triplet have a strictly positive local F3 here; their mean is the scalar.
    valid = f3a > 0.0
    assert abs(float(f3a[valid].mean()) - f3_scalar) < 1e-9
