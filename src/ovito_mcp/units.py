"""Length-unit handling for the hydrate seam.

OVITO stores positions in whatever unit the reader yields:
- GROMACS .gro/.xtc/.trr: OVITO converts nm -> Angstrom on import, so positions are Angstrom.
- LAMMPS real/metal units: Angstrom. nano: nm. lj/si: NOT Angstrom (reduced/metre).

LAMMPS files carry NO unit metadata, so we cannot infer it from file content. The caller declares
the unit at create_session (default "A"); hydrate tools refuse when the unit is unknown/unconvertible.
"""

from __future__ import annotations

# OVITO-internal length unit -> multiplier to nanometres.
_TO_NM = {
    "a": 0.1, "ang": 0.1, "angstrom": 0.1, "angstroms": 0.1,
    "real": 0.1, "metal": 0.1,  # LAMMPS real/metal are Angstrom
    "nm": 1.0, "nano": 1.0, "nanometer": 1.0, "nanometre": 1.0,
}


def scale_to_nm(length_unit: str | None) -> float | None:
    """Multiplier converting OVITO position values -> nm, or None if unknown/unconvertible."""
    return _TO_NM.get((length_unit or "a").strip().lower())
