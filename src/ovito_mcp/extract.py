"""The extraction seam: OVITO ``DataCollection`` -> (waters, guests, Cell) in nm.

This is the ONLY OVITO-specific hydrate code; everything downstream is the reused, parity-tested
``analysis/`` layer. Responsibilities:
  * convert positions from OVITO's length unit to nm (Angstrom x0.1 for GROMACS/LAMMPS-real);
  * group atoms into water (O, H1, H2) triplets by residue/molecule id;
  * pick guest centres (C of CO2/CH4-like residues);
  * build a ``Cell`` from OVITO's column-vector cell matrix via transpose (triclinic-correct).
"""

from __future__ import annotations

import numpy as np
from fastmcp.exceptions import ToolError

from .analysis.geometry import Cell
from .analysis.gro import WATER_RESNAMES, is_hydrogen, is_oxygen
from .units import scale_to_nm


def _name_array(particles, key: str, override: dict | None = None):
    """Per-particle list of string names for a typed OVITO property, or None if absent.

    ``override`` maps type-id -> name (used for LAMMPS ``Particle Type`` -> element).
    """
    if key not in particles:
        return None
    prop = particles[key]
    ids = np.asarray(prop[...])
    types = getattr(prop, "types", None)
    id2name = override or ({t.id: t.name for t in types} if types else None)

    if ids.dtype.kind in ("U", "S", "O"):
        return [v.decode() if isinstance(v, bytes) else str(v) for v in ids]

    if id2name is None:
        return [str(int(v)) for v in ids]
    return [id2name.get(int(v), str(int(v))) for v in ids]


def cell_from_data(data, scale: float) -> Cell:
    """Build a nm ``Cell`` from OVITO's 3x4 cell matrix (columns are vectors -> rows via transpose)."""
    M = np.asarray(data.cell[...], dtype=float)  # 3x4: cols 0-2 = a,b,c vectors; col 3 = origin
    return Cell(M[:, :3].T * scale)


def _scale_or_raise(length_unit: str) -> float:
    """Position->nm multiplier, or ``ToolError`` when the unit is unknown/unconvertible."""
    scale = scale_to_nm(length_unit)
    if scale is None:
        raise ToolError(
            f"Unknown length unit {length_unit!r}; hydrate tools require Angstrom or nm. "
            "Declare length_unit at create_session (e.g. 'A' for GROMACS/LAMMPS-real, 'nm' for LAMMPS-nano)."
        )
    return scale


def _positions_and_names(data, scale: float, lammps_type_map: dict | None):
    """Return ``(particles, pos_nm, atom_names, element_names, res_names)`` for one DataCollection."""
    p = data.particles
    pos = np.asarray(p.positions[...], dtype=float) * scale
    atom_names = _name_array(p, "Atom Name")
    element_names = _name_array(p, "Particle Type", lammps_type_map)
    res_names = _name_array(p, "Residue Type")
    return p, pos, atom_names, element_names, res_names


def _residue_ids(p):
    """Per-particle residue/molecule ids, or ``ToolError`` when neither grouping is present."""
    if "Residue Identifier" in p:
        return np.asarray(p["Residue Identifier"][...])
    if "Molecule Identifier" in p:
        return np.asarray(p["Molecule Identifier"][...])
    raise ToolError(
        "No Residue/Molecule Identifier present (common for bare LAMMPS dumps). Provide a topology "
        "(e.g. a LAMMPS data file or .gro) with molecule ids, or pass a lammps_type_map -- refusing "
        "rather than returning zero waters."
    )


def _group_waters(pos, atom_names, element_names, res_names, resid):
    """Group atoms into ``(O, H1, H2)`` triplets by residue id (positions already in nm)."""
    def _classify(i):
        if atom_names is not None:
            nm = atom_names[i]
            return ("O" if is_oxygen(nm) else ("H" if is_hydrogen(nm) else None))
        if element_names is not None:
            e = element_names[i].strip().upper()
            return ("O" if e.startswith("O") else ("H" if e.startswith("H") else None))
        return None

    groups: dict = {}
    for i in range(len(pos)):
        rn = res_names[i].strip().upper() if res_names is not None else "SOL"
        if rn not in WATER_RESNAMES:
            continue
        g = groups.setdefault(int(resid[i]), {"o": None, "h": []})
        kind = _classify(i)
        if kind == "O":
            g["o"] = tuple(pos[i])
        elif kind == "H" and len(g["h"]) < 2:
            g["h"].append(tuple(pos[i]))

    return [(g["o"], g["h"][0], g["h"][1]) for g in groups.values() if g["o"] is not None and len(g["h"]) >= 2]


def _select_guests(pos, atom_names, res_names, guest_resnames):
    """Pick guest centres: the C atom of any residue whose name contains a guest resname."""
    guests: list = []
    if res_names is not None and atom_names is not None:
        for i in range(len(pos)):
            up = res_names[i].strip().upper()
            if any(gr in up for gr in guest_resnames) and atom_names[i].strip().upper()[:1] == "C":
                guests.append((res_names[i], tuple(pos[i])))
    return guests


def extract_hydrate_inputs(
    data,
    length_unit: str = "A",
    guest_resnames: tuple[str, ...] = ("CO2", "CH4", "METH"),
    lammps_type_map: dict | None = None,
):
    """Return ``(waters, guests, cell)`` in nm from an OVITO ``DataCollection``.

    Raises ``ToolError`` (never a silent empty result) when the unit is unknown or when no
    residue/molecule grouping is available (e.g. a bare LAMMPS dump without molecule ids).
    """
    scale = _scale_or_raise(length_unit)
    p, pos, atom_names, element_names, res_names = _positions_and_names(data, scale, lammps_type_map)
    resid = _residue_ids(p)
    waters = _group_waters(pos, atom_names, element_names, res_names, resid)
    guests = _select_guests(pos, atom_names, res_names, guest_resnames)
    cell = cell_from_data(data, scale)
    return waters, guests, cell


def merge_guest_source(
    data_waters,
    data_guests,
    length_unit: str = "A",
    guest_resnames: tuple[str, ...] = ("CO2", "CH4", "METH"),
    lammps_type_map: dict | None = None,
):
    """Return ``(waters, guests, cell)`` in nm, with waters from ``data_waters`` and guests from a
    SECOND source ``data_guests`` (both must share ``data_waters``' cell / box).

    Use when the guest positions live in a separate file (e.g. waters and CO2 exported apart). The
    guest source may contain no waters -- only its guest residues are read, and no water grouping is
    attempted on it (so it needs no residue/molecule ids).
    """
    scale = _scale_or_raise(length_unit)

    pw, posw, an_w, en_w, rn_w = _positions_and_names(data_waters, scale, lammps_type_map)
    resid_w = _residue_ids(pw)
    waters = _group_waters(posw, an_w, en_w, rn_w, resid_w)

    _pg, posg, an_g, _en_g, rn_g = _positions_and_names(data_guests, scale, lammps_type_map)
    guests = _select_guests(posg, an_g, rn_g, guest_resnames)

    cell = cell_from_data(data_waters, scale)
    return waters, guests, cell
