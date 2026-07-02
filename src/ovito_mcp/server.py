"""FastMCP server for headless, in-process OVITO.

All OVITO access is marshalled onto the single worker thread in ``ENGINE`` (see session.py).
Logging goes to STDERR only; stdout is the JSON-RPC channel (and is redirected to devnull by
``stdio_guard`` before ``import ovito`` -- see __main__.py). Tools return summaries / tables /
counts / rendered images -- never raw per-atom arrays (LLM context discipline).
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from typing import Annotated

import numpy as np
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.utilities.types import Image
from pydantic import Field

from .extract import extract_hydrate_inputs, merge_guest_source
from .session import OVITOEngine

logging.basicConfig(level=logging.INFO, stream=sys.stderr)  # stderr, NEVER stdout
log = logging.getLogger("ovito-mcp")

ENGINE = OVITOEngine(max_sessions=int(os.environ.get("OVITO_MCP_MAX_SESSIONS", "8")))

# Opt-in arbitrary local Python execution (no sandbox, prompt-injectable via file contents). Off by default.
ALLOW_CODE_EXEC = os.environ.get("OVITO_MCP_ALLOW_CODE_EXEC", "").lower() in ("1", "true", "yes", "on")


@asynccontextmanager
async def lifespan(app):
    ENGINE.start()
    log.info("OVITO engine started (headless, worker thread)")
    try:
        yield {}
    finally:
        # The OVITO worker is a PROCESS-LIFETIME singleton: OVITO's Qt/C++ core cannot be
        # re-imported on a second thread (a stop+restart segfaults), so we deliberately do NOT
        # stop it here. It is a daemon thread and is reclaimed when the process exits. This lets
        # multiple in-process client sessions (and the test suite) safely share one worker thread.
        log.info("OVITO engine lifespan closed (worker persists until process exit)")


mcp = FastMCP(
    "ovito-mcp",
    instructions=(
        "Headless in-process OVITO for GROMACS/LAMMPS trajectory analysis, rendering, and "
        "clathrate-hydrate cage analysis. Open a file with create_session -> get a session_id, then "
        "run native analysis (RDF, coordination, structure ID, clusters), render snapshots (returned "
        "inline), and hydrate tools (F3/F4, H-bonds, cages, occupancy). Results are summaries/tables/"
        "images -- never raw atom arrays."
    ),
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# helpers (run ON the worker thread)
# ---------------------------------------------------------------------------
def _cell_summary(data) -> dict:
    M = np.asarray(data.cell[...], dtype=float)
    return {"vectors": M[:, :3].tolist(), "origin": M[:, 3].tolist(), "pbc": list(data.cell.pbc)}


def _compute(state: dict, frame: int):
    pipe = state["pipeline"]
    nf = state["n_frames"]
    if frame < 0 or frame >= nf:
        raise ToolError(f"frame {frame} out of range [0, {nf - 1}]")
    return pipe.compute(frame)


# ---------------------------------------------------------------------------
# Rendering helpers (shared; run ON the worker thread)
# ---------------------------------------------------------------------------
def _hex(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


_DARK_BG = _hex("0f172a")          # slate-900 (CLAVISCAGE dark scene)
_BOX_COLOR = (1.0, 0.85, 0.0)      # yellow simulation-cell wireframe

# CLAVISCAGE cage-type palette (bright markers), keyed by cage-type label.
_CAGE_COLORS = {
    "5^12": _hex("06b6d4"), "5^12 6^2": _hex("8b5cf6"), "5^12 6^3": _hex("f59e0b"),
    "5^12 6^4": _hex("ef4444"), "5^12 6^5": _hex("22c55e"), "5^12 6^6": _hex("ec4899"),
    "5^12 6^8": _hex("3b82f6"), "4^3 5^6 6^3": _hex("14b8a6"),
}
_CAGE_FALLBACK = _hex("9ca3af")

# CPK atom appearance: name -> (radius in data length unit, rgb 0..1).
_ATOM_CPK = {"O": (0.60, _hex("d32f2f")), "H": (0.30, _hex("eef0f5")),
             "C": (0.66, _hex("909090")), "N": (0.60, _hex("3050f8")), "S": (0.72, _hex("ffff30"))}


def _make_renderer(kind: str):
    """OSPRay (photorealistic, default) / Tachyon / OpenGL. OSPRay is tuned for AO + soft specular."""
    kind = (kind or "ospray").strip().lower()
    if kind == "tachyon":
        from ovito.vis import TachyonRenderer
        return TachyonRenderer()
    if kind == "opengl":
        from ovito.vis import OpenGLRenderer
        return OpenGLRenderer()
    from ovito.vis import OSPRayRenderer
    r = OSPRayRenderer()
    r.denoising_enabled = True
    r.ambient_light_enabled = True
    r.ambient_brightness = 0.92
    r.direct_light_enabled = True
    r.direct_light_intensity = 1.12
    r.material_shininess = 15.0
    r.material_specular_brightness = 0.08
    r.max_ray_recursion = 12
    return r


def _make_viewport(projection: str):
    """Ortho (default) or Perspective, angled for a 3D read; zoom-fitted to the scene."""
    from ovito.vis import Viewport
    if (projection or "ortho").strip().lower() == "perspective":
        vp = Viewport(type=Viewport.Type.Perspective, camera_dir=(-1, -1, -1))
    else:
        vp = Viewport(type=Viewport.Type.Ortho, camera_dir=(-1, -1, -0.6))
    vp.zoom_all()
    return vp


def _style_atoms_mod(dim: bool = False):
    """A PythonScriptModifier that applies CPK radii/colors (dim=True → faint gray O framework)."""
    from ovito.modifiers import PythonScriptModifier

    def _style(frame, data):
        tp = data.particles_.particle_types_
        for t in list(tp.types):
            mt = tp.make_mutable(t)
            if dim:
                if mt.name == "O":
                    mt.radius = 0.26
                    mt.color = (0.42, 0.47, 0.55)
            else:
                r, c = _ATOM_CPK.get(mt.name, (0.5, (0.6, 0.6, 0.6)))
                mt.radius = r
                mt.color = c

    return PythonScriptModifier(function=_style)


def _clear_scene():
    """Remove ALL pipelines from the global OVITO scene so a render shows only what it adds.

    Renders isolate to their own session; without this, every session's pipeline accumulates in the
    scene (and zoom_all/render would touch stale pipelines, e.g. one whose temp source was deleted).
    """
    import ovito

    for p in list(ovito.scene.pipelines):
        try:
            p.remove_from_scene()
        except Exception:
            pass


def _render_png(vp, width, height, frame, renderer, bg):
    path = tempfile.mktemp(suffix=".png")
    vp.render_image(size=(width, height), filename=path, frame=frame, renderer=renderer, background=bg)
    with open(path, "rb") as fh:
        data = fh.read()
    os.unlink(path)
    return data


# ---------------------------------------------------------------------------
# Session / IO
# ---------------------------------------------------------------------------
@mcp.tool
def create_session(
    path: Annotated[str, Field(description="Absolute path to a structure/trajectory file (.gro, LAMMPS dump/data, .xyz, .cif, .pdb, NetCDF).")],
    length_unit: Annotated[str, Field(description="OVITO-internal length unit for hydrate tools: 'A' (Angstrom; GROMACS auto-converts to this, LAMMPS real/metal) or 'nm' (LAMMPS nano).")] = "A",
) -> dict:
    """Open a file in a new OVITO pipeline session. Returns a session_id plus frame/atom/cell info."""
    from .safety import resolve_path

    p = resolve_path(path)

    def _create(engine):
        from ovito.io import import_file

        pipe = import_file(str(p))
        n_frames = int(pipe.source.num_frames)
        data0 = pipe.compute(0)
        state = {
            "pipeline": pipe, "source": str(p), "length_unit": length_unit,
            "n_frames": n_frames, "n_atoms": int(data0.particles.count),
            "in_scene": False, "guest_source": None,
        }
        sid = engine.new_session(state)
        types = []
        if "Particle Type" in data0.particles:
            types = [t.name for t in data0.particles["Particle Type"].types]
        return {
            "session_id": sid, "source": str(p), "n_frames": n_frames,
            "n_atoms": int(data0.particles.count), "particle_types": types,
            "length_unit": length_unit, "cell": _cell_summary(data0),
        }

    return ENGINE.call(_create)


@mcp.tool
def list_sessions() -> dict:
    """List open session ids."""
    return {"sessions": ENGINE.call(lambda e: e.list_session_ids())}


@mcp.tool
def close_session(session_id: Annotated[str, Field(description="Session to close.")]) -> dict:
    """Close a session and free its pipeline."""
    return {"closed": ENGINE.call(lambda e: e.drop_session(session_id))}


@mcp.tool
def get_trajectory_info(session_id: Annotated[str, Field(description="Session id.")]) -> dict:
    """Report frame count, atom count, particle types, and the periodic cell."""
    def _info(engine):
        st = engine.get_session(session_id)
        d = _compute(st, 0)
        types = [t.name for t in d.particles["Particle Type"].types] if "Particle Type" in d.particles else []
        return {
            "session_id": session_id, "source": st["source"], "n_frames": st["n_frames"],
            "n_atoms": int(d.particles.count), "particle_types": types,
            "length_unit": st["length_unit"], "cell": _cell_summary(d),
        }

    return ENGINE.call(_info)


@mcp.tool
def load_trajectory(
    session_id: Annotated[str, Field(description="Session (topology) to attach a trajectory to.")],
    traj_path: Annotated[str, Field(description="Trajectory file (GROMACS .xtc/.trr, LAMMPS dump, NetCDF).")],
) -> dict:
    """Attach a separate trajectory (xtc/trr/dump) to the session's topology via LoadTrajectoryModifier."""
    from .safety import resolve_path

    tp = resolve_path(traj_path)

    def _load(engine):
        from ovito.modifiers import LoadTrajectoryModifier

        st = engine.get_session(session_id)
        mod = LoadTrajectoryModifier()
        mod.source.load(str(tp))
        st["pipeline"].modifiers.append(mod)
        st["n_frames"] = int(st["pipeline"].source.num_frames)
        return {"session_id": session_id, "trajectory": str(tp), "n_frames": st["n_frames"]}

    return ENGINE.call(_load)


@mcp.tool
def export_data(
    session_id: Annotated[str, Field(description="Session id.")],
    out_path: Annotated[str, Field(description="Absolute output path.")],
    fmt: Annotated[str, Field(description="OVITO export format: 'xyz', 'lammps/data', 'lammps/dump', 'gsd/hoomd'.")] = "xyz",
    frame: Annotated[int, Field(description="Frame to export.", ge=0)] = 0,
) -> dict:
    """Export a frame to a file; returns the written path (artifact)."""
    def _export(engine):
        from ovito.io import export_file

        st = engine.get_session(session_id)
        cols = None
        if fmt == "xyz":
            cols = ["Particle Type", "Position.X", "Position.Y", "Position.Z"]
        kw = {"frame": frame}
        if cols:
            kw["columns"] = cols
        export_file(st["pipeline"], out_path, fmt, **kw)
        return {"session_id": session_id, "path": out_path, "format": fmt, "frame": frame}

    return ENGINE.call(_export)


# ---------------------------------------------------------------------------
# Native analysis (summaries only)
# ---------------------------------------------------------------------------
def _with_modifier(state, frame, mod):
    """Append a modifier, compute the frame, pop it, return the DataCollection."""
    pipe = state["pipeline"]
    pipe.modifiers.append(mod)
    try:
        return _compute(state, frame)
    finally:
        try:
            pipe.modifiers.remove(mod)
        except Exception:
            pass


@mcp.tool
def compute_rdf(
    session_id: Annotated[str, Field(description="Session id.")],
    cutoff: Annotated[float, Field(description="RDF cutoff (same length unit as the data).", gt=0)] = 5.0,
    bins: Annotated[int, Field(description="Number of RDF bins.", ge=4, le=2000)] = 200,
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
) -> dict:
    """Radial distribution function g(r) via CoordinationAnalysisModifier. Returns the (r, g) table."""
    def _rdf(engine):
        from ovito.modifiers import CoordinationAnalysisModifier

        st = engine.get_session(session_id)
        data = _with_modifier(st, frame, CoordinationAnalysisModifier(cutoff=cutoff, number_of_bins=bins))
        xy = np.asarray(data.tables["coordination-rdf"].xy())
        return {"cutoff": cutoff, "bins": bins, "frame": frame,
                "r": xy[:, 0].round(4).tolist(), "g_r": xy[:, 1].round(4).tolist()}

    return ENGINE.call(_rdf)


@mcp.tool
def coordination_analysis(
    session_id: Annotated[str, Field(description="Session id.")],
    cutoff: Annotated[float, Field(description="Neighbour cutoff (data length unit).", gt=0)] = 3.5,
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
) -> dict:
    """Per-atom coordination numbers, summarised (mean/min/max/std). No raw arrays returned."""
    def _coord(engine):
        from ovito.modifiers import CoordinationAnalysisModifier

        st = engine.get_session(session_id)
        data = _with_modifier(st, frame, CoordinationAnalysisModifier(cutoff=cutoff, number_of_bins=100))
        c = np.asarray(data.particles["Coordination"][...])
        return {"cutoff": cutoff, "frame": frame, "n_atoms": int(c.size),
                "mean": round(float(c.mean()), 3), "min": int(c.min()), "max": int(c.max()),
                "std": round(float(c.std()), 3)}

    return ENGINE.call(_coord)


@mcp.tool
def structure_identification(
    session_id: Annotated[str, Field(description="Session id.")],
    method: Annotated[str, Field(description="'cna' (common-neighbor), 'ptm' (polyhedral template matching), or 'diamond' (ice Ih/Ic).")] = "cna",
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
) -> dict:
    """Per-structure-type fractions (FCC/HCP/BCC/ice/…) via CNA, PTM, or IdentifyDiamond."""
    def _struct(engine):
        import ovito.modifiers as M

        st = engine.get_session(session_id)
        m = method.lower()
        if m == "cna":
            mod = M.CommonNeighborAnalysisModifier()
        elif m == "ptm":
            mod = M.PolyhedralTemplateMatchingModifier()
        elif m == "diamond":
            mod = M.IdentifyDiamondModifier()
        else:
            raise ToolError("method must be 'cna', 'ptm', or 'diamond'")
        data = _with_modifier(st, frame, mod)
        stype = data.particles["Structure Type"]
        ids = np.asarray(stype[...])
        id2name = {t.id: t.name for t in stype.types}
        total = int(ids.size)
        counts = {id2name.get(int(k), str(int(k))): int(v) for k, v in zip(*np.unique(ids, return_counts=True))}
        fractions = {k: round(v / total, 4) for k, v in counts.items()}
        return {"method": m, "frame": frame, "n_atoms": total, "counts": counts, "fractions": fractions}

    return ENGINE.call(_struct)


@mcp.tool
def cluster_analysis(
    session_id: Annotated[str, Field(description="Session id.")],
    cutoff: Annotated[float, Field(description="Bond cutoff for connectivity (data length unit).", gt=0)] = 3.5,
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
) -> dict:
    """Connected-component clusters (count + largest sizes) via ClusterAnalysisModifier."""
    def _clu(engine):
        from ovito.modifiers import ClusterAnalysisModifier

        st = engine.get_session(session_id)
        data = _with_modifier(st, frame, ClusterAnalysisModifier(cutoff=cutoff, sort_by_size=True, compute_com=False))
        n = int(data.attributes.get("ClusterAnalysis.cluster_count", 0))
        sizes = []
        if "clusters" in data.tables:
            sizes = np.asarray(data.tables["clusters"]["Cluster Size"][...])[:10].tolist()
        return {"cutoff": cutoff, "frame": frame, "n_clusters": n, "largest_sizes": sizes}

    return ENGINE.call(_clu)


@mcp.tool
def select_expression(
    session_id: Annotated[str, Field(description="Session id.")],
    expression: Annotated[str, Field(description="OVITO Boolean expression, e.g. 'ParticleType==1 && Position.Z>10'.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
) -> dict:
    """Count particles matching an OVITO expression (ExpressionSelectionModifier)."""
    def _sel(engine):
        from ovito.modifiers import ExpressionSelectionModifier

        st = engine.get_session(session_id)
        data = _with_modifier(st, frame, ExpressionSelectionModifier(expression=expression))
        n = int(data.attributes.get("ExpressionSelection.count", 0))
        return {"expression": expression, "frame": frame, "n_selected": n, "n_atoms": int(data.particles.count)}

    return ENGINE.call(_sel)


# ---------------------------------------------------------------------------
# Rendering (inline PNG)
# ---------------------------------------------------------------------------
@mcp.tool
def render_snapshot(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    width: Annotated[int, Field(description="Image width in px.", ge=64, le=2048)] = 800,
    height: Annotated[int, Field(description="Image height in px.", ge=64, le=2048)] = 600,
    color_by: Annotated[str | None, Field(description="Optional per-particle property to color-code (e.g. 'Coordination', or 'F4'/'F3' for per-water order parameters).")] = None,
    projection: Annotated[str, Field(description="'ortho' (default) or 'perspective'.")] = "ortho",
    renderer: Annotated[str, Field(description="'ospray' (photorealistic, default), 'tachyon', or 'opengl'.")] = "ospray",
) -> Image:
    """Render a headless snapshot and return it inline as a PNG.

    Defaults to an **orthographic** view with the **OSPRay** photorealistic renderer (ambient
    occlusion + soft specular) on a dark background, atoms in CPK colors.

    ``color_by='F4'`` or ``'F3'`` first attaches a modifier that writes each water's order parameter
    onto its O atom, then color-codes it (range auto-adjusted). Other properties (e.g. 'Coordination')
    must already exist on the particles.
    """
    def _render(engine):
        from ovito.modifiers import ColorCodingModifier

        st = engine.get_session(session_id)
        _compute(st, frame)  # validate frame
        pipe = st["pipeline"]
        temp_mods: list = [_style_atoms_mod()]
        if color_by:
            if color_by in ("F4", "F3"):
                temp_mods.append(_order_param_modifier(st["length_unit"], 0.35, color_by.lower()))
            temp_mods.append(ColorCodingModifier(property=color_by))  # auto_adjust_range defaults to True
        for m in temp_mods:
            pipe.modifiers.append(m)
        _clear_scene()
        pipe.add_to_scene()
        try:
            vp = _make_viewport(projection)
            return _render_png(vp, width, height, frame, _make_renderer(renderer), _DARK_BG)
        finally:
            try:
                pipe.remove_from_scene()
            except Exception:
                pass
            for m in reversed(temp_mods):
                try:
                    pipe.modifiers.remove(m)
                except Exception:
                    pass

    return Image(data=ENGINE.call(_render, timeout=300), format="png")


# ---------------------------------------------------------------------------
# Hydrate suite (reused analysis/ layer via the extraction seam)
# ---------------------------------------------------------------------------
def _hydrate_inputs(engine, session_id, frame):
    st = engine.get_session(session_id)
    data = _compute(st, frame)
    waters, guests, cell = extract_hydrate_inputs(data, length_unit=st["length_unit"])
    return waters, guests, cell


def _waters_with_o_index(data, length_unit: str):
    """Group waters ``(O, H1, H2)`` exactly as ``extract_hydrate_inputs`` does, additionally
    returning each water's O-atom PARTICLE index (same order as the water list). Reuses the
    extraction seam's parsing internals so the water set/order stays identical to the goldens;
    the O indices let per-water order parameters be written back onto the right particles.
    """
    from .analysis.gro import WATER_RESNAMES, is_hydrogen, is_oxygen
    from .extract import _positions_and_names, _residue_ids, _scale_or_raise, cell_from_data

    scale = _scale_or_raise(length_unit)
    p, pos, atom_names, element_names, res_names = _positions_and_names(data, scale, None)
    resid = _residue_ids(p)

    def _kind(i):
        if atom_names is not None:
            nm = atom_names[i]
            return "O" if is_oxygen(nm) else ("H" if is_hydrogen(nm) else None)
        if element_names is not None:
            e = element_names[i].strip().upper()
            return "O" if e.startswith("O") else ("H" if e.startswith("H") else None)
        return None

    groups: dict = {}
    for i in range(len(pos)):
        rn = res_names[i].strip().upper() if res_names is not None else "SOL"
        if rn not in WATER_RESNAMES:
            continue
        g = groups.setdefault(int(resid[i]), {"o": None, "oidx": None, "h": []})
        k = _kind(i)
        if k == "O":
            g["o"] = tuple(pos[i])
            g["oidx"] = i
        elif k == "H" and len(g["h"]) < 2:
            g["h"].append(tuple(pos[i]))

    waters, o_index = [], []
    for g in groups.values():
        if g["o"] is not None and len(g["h"]) >= 2:
            waters.append((g["o"], g["h"][0], g["h"][1]))
            o_index.append(g["oidx"])
    return waters, o_index, cell_from_data(data, scale)


def _order_param_modifier(length_unit: str, cutoff_nm: float, kind: str):
    """Build a ``PythonScriptModifier`` that writes each water's F4/F3 order parameter onto its O
    atom as particle property ``'F4'``/``'F3'`` (0.0 on every non-water atom). ``kind`` is ``'f4'``
    or ``'f3'``. Runs ON the worker thread (imports ovito lazily when the modifier is built).
    """
    from ovito.modifiers import PythonScriptModifier

    from .analysis.order_params import calculate_f3_per_atom, calculate_f4_per_atom

    prop = "F4" if kind == "f4" else "F3"
    per_fn = calculate_f4_per_atom if kind == "f4" else calculate_f3_per_atom

    def modify(frame, data):
        waters, o_index, cell = _waters_with_o_index(data, length_unit)
        vals = np.zeros(data.particles.count, dtype=float)
        if waters:
            per = per_fn(waters, cell, cutoff_nm)
            for wi, oi in enumerate(o_index):
                vals[oi] = float(per[wi])
        data.particles_.create_property(prop, data=vals)

    return PythonScriptModifier(function=modify)


@mcp.tool
def order_parameters(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    oo_cutoff_nm: Annotated[float, Field(description="O-O neighbour cutoff in nm.", gt=0)] = 0.35,
) -> dict:
    """F3 and F4 water order parameters (clathrate diagnostics).

    F4 ~ 0.7-0.95 = hydrate, ~0 = liquid, ~ -0.4 = ice Ih. F3 <= 0.04 = hydrate-like.
    """
    def _op(engine):
        from .analysis.order_params import calculate_f3, calculate_f4

        waters, _guests, cell = _hydrate_inputs(engine, session_id, frame)
        if len(waters) < 2:
            raise ToolError(f"Need >=2 waters; found {len(waters)}. Check residue names / length_unit.")
        f4, npairs = calculate_f4(waters, cell, oo_cutoff_nm)
        f3 = calculate_f3(waters, cell, oo_cutoff_nm)
        return {"frame": frame, "n_waters": len(waters), "F4": round(float(f4), 4), "n_pairs": int(npairs),
                "F3": round(float(f3), 4), "hydrate_like": bool(f3 <= 0.04)}

    return ENGINE.call(_op, timeout=300)


@mcp.tool
def hbond_network(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    rcut_nm: Annotated[float, Field(description="O-O distance cutoff in nm.", gt=0)] = 0.36,
    angle_deg: Annotated[float, Field(description="Donor H-O...O angle cutoff in degrees.", gt=0)] = 35.0,
) -> dict:
    """Water hydrogen-bond network statistics (a good clathrate framework is ~4-coordinated)."""
    def _hb(engine):
        from .analysis.hbond import build_hbond_network

        waters, _g, cell = _hydrate_inputs(engine, session_id, frame)
        if not waters:
            raise ToolError("No water molecules found.")
        adj = build_hbond_network(waters, cell, rcut_nm, angle_deg)
        deg = [len(a) for a in adj]
        return {"frame": frame, "n_waters": len(waters), "n_hbonds": sum(deg) // 2,
                "mean_coordination": round(sum(deg) / len(deg), 3) if deg else 0.0,
                "max_coordination": max(deg) if deg else 0}

    return ENGINE.call(_hb, timeout=300)


@mcp.tool
def identify_cages(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    rcut_nm: Annotated[float, Field(description="H-bond O-O cutoff in nm.", gt=0)] = 0.36,
    angle_deg: Annotated[float, Field(description="H-bond donor angle cutoff in degrees.", gt=0)] = 35.0,
    method: Annotated[str, Field(description="'trace' (all topological rings, default) or 'htr' (primitive/chordless rings only).")] = "trace",
) -> dict:
    """Identify clathrate cages (5^12, 5^12 6^2, 5^12 6^4, ...) and classify the structure (sI/sII/sH).

    ``method='trace'`` (default) is byte-identical to before; ``method='htr'`` keeps only primitive
    (chordless) rings before cage assembly.
    """
    m = method.strip().lower()
    if m not in ("trace", "htr"):
        raise ToolError("method must be 'trace' or 'htr'")
    primitive_only = m == "htr"

    def _cages(engine):
        from .analysis.cage import identify_cages as _id, classify_structure

        waters, _g, cell = _hydrate_inputs(engine, session_id, frame)
        if len(waters) < 20:
            raise ToolError(f"Need >=20 waters for cage detection; found {len(waters)}.")
        res = _id(waters, cell, rcut_nm, angle_deg, primitive_only=primitive_only)
        counts = res["counts"]
        return {"frame": frame, "n_waters": len(waters), "method": m, "cage_counts": counts,
                "n_cages": int(sum(counts.values())), "structure": classify_structure(counts)}

    return ENGINE.call(_cages, timeout=600)


@mcp.tool
def classify_structure(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    rcut_nm: Annotated[float, Field(description="H-bond O-O cutoff in nm.", gt=0)] = 0.36,
    angle_deg: Annotated[float, Field(description="H-bond donor angle cutoff in degrees.", gt=0)] = 35.0,
) -> dict:
    """Classify the hydrate structure type (sI / sII / sH / mixed / unknown) from cage composition.

    Returns a GRADE-style ``confidence`` (0-1) measuring how closely the cage-type populations match
    the assigned structure's ideal stoichiometry.
    """
    def _cls(engine):
        from .analysis.cage import identify_cages as _id, classify_grade

        waters, _g, cell = _hydrate_inputs(engine, session_id, frame)
        if len(waters) < 20:
            raise ToolError(f"Need >=20 waters; found {len(waters)}.")
        res = _id(waters, cell, rcut_nm, angle_deg)
        grade = classify_grade(res["counts"])
        return {"frame": frame, "structure": grade["structure"], "confidence": grade["confidence"],
                "cage_counts": res["counts"]}

    return ENGINE.call(_cls, timeout=600)


@mcp.tool
def cage_occupancy(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    rcut_nm: Annotated[float, Field(description="H-bond O-O cutoff in nm.", gt=0)] = 0.36,
    angle_deg: Annotated[float, Field(description="H-bond donor angle cutoff in degrees.", gt=0)] = 35.0,
) -> dict:
    """Cage occupancy: assign guest molecules to cages and report filled/empty counts per cage type.

    If a separate guest source was attached with ``load_guests``, guests are taken from THAT source
    (merged onto the primary waters/box); otherwise guests come from the primary structure.
    """
    def _occ(engine):
        from .analysis.cage import cage_occupancy as _occf

        st = engine.get_session(session_id)
        gpipe = st.get("guest_pipeline")
        if gpipe is not None:
            data_w = _compute(st, frame)
            gframe = min(frame, int(gpipe.source.num_frames) - 1)
            data_g = gpipe.compute(gframe)
            waters, guests, cell = merge_guest_source(data_w, data_g, st["length_unit"])
            guest_source = st.get("guest_source")
        else:
            waters, guests, cell = _hydrate_inputs(engine, session_id, frame)
            guest_source = None
        if len(waters) < 20:
            raise ToolError(f"Need >=20 waters; found {len(waters)}.")
        if not guests:
            raise ToolError("No guest molecules found (expected CO2/CH4 residues). Occupancy needs guests.")
        result = _occf(waters, guests, cell, rcut=rcut_nm, theta=angle_deg)
        return {"frame": frame, "n_waters": len(waters), "n_guests": len(guests),
                "guest_source": guest_source, **result}

    return ENGINE.call(_occ, timeout=600)


@mcp.tool
def order_parameters_map(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    kind: Annotated[str, Field(description="'f4' or 'f3': which per-water order parameter to map.")] = "f4",
    oo_cutoff_nm: Annotated[float, Field(description="O-O neighbour cutoff in nm.", gt=0)] = 0.35,
) -> dict:
    """Attach the per-water F4/F3 order parameter as an O-atom particle property and return a
    distribution SUMMARY (min/max/mean/std over waters) -- never the per-atom array.

    Use ``render_snapshot(color_by='F4')`` to visualise the same property spatially.
    """
    k = kind.strip().lower()
    if k not in ("f4", "f3"):
        raise ToolError("kind must be 'f4' or 'f3'")

    prop_name = "F4" if k == "f4" else "F3"

    def _map(engine):
        st = engine.get_session(session_id)
        # Attach the per-water property to the particles, then summarise the O-atom (per-water)
        # values without leaking the raw array.
        out = _with_modifier(st, frame, _order_param_modifier(st["length_unit"], oo_cutoff_nm, k))
        waters, o_index, _cell = _waters_with_o_index(out, st["length_unit"])
        if len(waters) < 2:
            raise ToolError(f"Need >=2 waters; found {len(waters)}. Check residue names / length_unit.")
        vals = np.asarray(out.particles[prop_name][...], dtype=float)[o_index]
        return {"frame": frame, "kind": k, "property": prop_name, "n_waters": len(waters),
                "min": round(float(vals.min()), 4), "max": round(float(vals.max()), 4),
                "mean": round(float(vals.mean()), 4), "std": round(float(vals.std()), 4)}

    return ENGINE.call(_map, timeout=300)


@mcp.tool
def render_cages(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
    method: Annotated[str, Field(description="'trace' (default) or 'htr' (primitive rings) cage perception.")] = "trace",
    width: Annotated[int, Field(description="Image width in px.", ge=64, le=2048)] = 800,
    height: Annotated[int, Field(description="Image height in px.", ge=64, le=2048)] = 600,
    rcut_nm: Annotated[float, Field(description="H-bond O-O cutoff in nm.", gt=0)] = 0.36,
    angle_deg: Annotated[float, Field(description="H-bond donor angle cutoff in degrees.", gt=0)] = 35.0,
    renderer: Annotated[str, Field(description="'ospray' (photorealistic, default), 'tachyon', or 'opengl'.")] = "ospray",
    projection: Annotated[str, Field(description="'ortho' (default) or 'perspective'.")] = "ortho",
    line_width: Annotated[float, Field(description="Cage-edge (H-bond) line width, harmonised with the vertex spheres.", gt=0)] = 0.16,
) -> Image:
    """Render the identified clathrate cages as colour-coded WIREFRAME polyhedra: for each cage, its
    member water-O vertices AND the H-bond edges between them share one cage-type colour (5^12 cyan,
    5^12 6^2 violet, 5^12 6^4 red, …), inside a yellow simulation box on a dark background. Vertex
    spheres and edge lines are colour- and width-matched. OSPRay + orthographic by default. Inline PNG.
    """
    m = method.strip().lower()
    if m not in ("trace", "htr"):
        raise ToolError("method must be 'trace' or 'htr'")
    primitive_only = m == "htr"

    def _render(engine):
        from ovito.data import Bonds, DataCollection, Particles, SimulationCell
        from ovito.pipeline import Pipeline, StaticSource

        from .analysis.cage import identify_cages as _id
        from .analysis.hbond import build_hbond_network

        st = engine.get_session(session_id)
        data = _compute(st, frame)
        waters, _g, cell = extract_hydrate_inputs(data, length_unit=st["length_unit"])
        if len(waters) < 20:
            raise ToolError(f"Need >=20 waters for cage detection; found {len(waters)}.")
        cages = _id(waters, cell, rcut_nm, angle_deg, primitive_only=primitive_only)["cages"]
        if not cages:
            raise ToolError("No cages detected in this frame.")
        adj = build_hbond_network(waters, cell, rcut_nm, angle_deg)

        # Build a per-cage wireframe: each cage contributes its own vertices (member O atoms) and its
        # internal H-bond edges, ALL in that cage's type colour, so lines match the atoms. Shared
        # vertices are duplicated per cage (positions coincide). Positions Angstrom = nm x10.
        pos, col, rad, topo, bcol = [], [], [], [], []
        for c in cages:
            color = _CAGE_COLORS.get(c["type"], _CAGE_FALLBACK)
            verts = c["vertices"]
            vset = set(verts)
            local: dict = {}
            for v in verts:
                local[v] = len(pos)
                pos.append(np.asarray(waters[v][0], dtype=float) * 10.0)
                col.append(color)
                rad.append(0.34)
            for v in verts:
                for w in adj[v]:
                    if w > v and w in vset:
                        topo.append([local[v], local[w]])
                        bcol.append(color)

        parts = Particles()
        parts.create_property("Position", data=np.asarray(pos, dtype=float))
        parts.create_property("Color", data=np.asarray(col, dtype=float))
        parts.create_property("Radius", data=np.asarray(rad, dtype=float))
        bonds = Bonds()
        bonds.create_property("Topology", data=np.asarray(topo, dtype=int))
        bonds.create_property("Color", data=np.asarray(bcol, dtype=float))
        parts.bonds = bonds
        bonds.vis.enabled = True
        bonds.vis.width = float(line_width)
        bonds.vis.use_particle_colors = False  # honour the per-bond 'Color' property

        dc = DataCollection()
        dc.objects.append(parts)
        cellobj = SimulationCell(pbc=(True, True, True))
        cellobj[...] = np.asarray(data.cell[...])
        cellobj.vis.enabled = True
        cellobj.vis.line_width = 0.6
        cellobj.vis.rendering_color = _BOX_COLOR
        dc.objects.append(cellobj)

        overlay = Pipeline(source=StaticSource(data=dc))
        _clear_scene()
        overlay.add_to_scene()
        try:
            vp = _make_viewport(projection)
            return _render_png(vp, width, height, frame, _make_renderer(renderer), _DARK_BG)
        finally:
            try:
                overlay.remove_from_scene()
            except Exception:
                pass

    return Image(data=ENGINE.call(_render, timeout=600), format="png")


@mcp.tool
def load_guests(
    session_id: Annotated[str, Field(description="Session id whose primary source holds the waters.")],
    guest_path: Annotated[str, Field(description="Absolute path to a SECOND file holding guest molecules (e.g. a CO2-only .gro in the same box).")],
) -> dict:
    """Attach a separate guest source to the session. ``cage_occupancy`` then reads guests from this
    source (merged onto the primary waters/box) instead of the primary structure.
    """
    from .safety import resolve_path

    gp = resolve_path(guest_path)

    def _load(engine):
        from ovito.io import import_file

        st = engine.get_session(session_id)
        gpipe = import_file(str(gp))
        gdata = gpipe.compute(0)
        st["guest_pipeline"] = gpipe
        st["guest_source"] = str(gp)
        return {"session_id": session_id, "guest_source": str(gp),
                "n_frames": int(gpipe.source.num_frames), "n_guest_atoms": int(gdata.particles.count)}

    return ENGINE.call(_load)


@mcp.tool
def voronoi_analysis(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame index.", ge=0)] = 0,
) -> dict:
    """Voronoi tessellation summary via VoronoiAnalysisModifier: mean atomic (cell) volume, mean
    face count per cell, max cavity radius, and the largest Voronoi face order. Summary only.
    """
    def _vor(engine):
        from ovito.modifiers import VoronoiAnalysisModifier

        st = engine.get_session(session_id)
        data = _with_modifier(st, frame, VoronoiAnalysisModifier(compute_indices=False))
        vol = np.asarray(data.particles["Atomic Volume"][...], dtype=float)
        out = {"frame": frame, "n_atoms": int(vol.size),
               "mean_volume": round(float(vol.mean()), 4),
               "max_face_order": int(data.attributes.get("Voronoi.max_face_order", 0))}
        if "Coordination" in data.particles:
            out["mean_face_count"] = round(float(np.asarray(data.particles["Coordination"][...]).mean()), 3)
        if "Cavity Radius" in data.particles:
            out["max_cavity_radius"] = round(float(np.asarray(data.particles["Cavity Radius"][...]).max()), 4)
        return out

    return ENGINE.call(_vor, timeout=600)


@mcp.tool
def wigner_seitz(
    session_id: Annotated[str, Field(description="Session id.")],
    frame: Annotated[int, Field(description="Frame to analyse (displaced configuration).", ge=0)] = 0,
    ref_frame: Annotated[int, Field(description="Reference frame defining the ideal lattice sites.", ge=0)] = 0,
) -> dict:
    """Wigner-Seitz defect analysis vs a reference frame: vacancy and interstitial counts.

    A self-reference (``frame == ref_frame``) yields zero defects.
    """
    def _ws(engine):
        from ovito.modifiers import WignerSeitzAnalysisModifier

        st = engine.get_session(session_id)
        mod = WignerSeitzAnalysisModifier()
        mod.reference_frame = ref_frame
        data = _with_modifier(st, frame, mod)
        return {"frame": frame, "ref_frame": ref_frame,
                "vacancy_count": int(data.attributes.get("WignerSeitz.vacancy_count", 0)),
                "interstitial_count": int(data.attributes.get("WignerSeitz.interstitial_count", 0))}

    return ENGINE.call(_ws, timeout=600)


@mcp.tool
def render_animation(
    session_id: Annotated[str, Field(description="Session id.")],
    start: Annotated[int, Field(description="First frame (inclusive).", ge=0)] = 0,
    end: Annotated[int, Field(description="Last frame (inclusive).", ge=0)] = 0,
    width: Annotated[int, Field(description="Image width in px.", ge=64, le=2048)] = 640,
    height: Annotated[int, Field(description="Image height in px.", ge=64, le=2048)] = 480,
    fps: Annotated[int, Field(description="Frames per second of the encoded movie.", ge=1, le=60)] = 10,
    renderer: Annotated[str, Field(description="'tachyon' (fast, default for animation), 'ospray', or 'opengl'.")] = "tachyon",
    projection: Annotated[str, Field(description="'ortho' (default) or 'perspective'.")] = "ortho",
) -> dict:
    """Render frames [start, end] to a video (MP4, GIF fallback) written to a temp file. Returns the
    ABSOLUTE file path (NOT inline) plus format/frame metadata. CPK atoms on a dark background;
    orthographic by default.
    """
    def _anim(engine):
        st = engine.get_session(session_id)
        nf = st["n_frames"]
        if start < 0 or end < start or end >= nf:
            raise ToolError(f"frame range [{start}, {end}] out of [0, {nf - 1}]")
        _compute(st, start)  # validate + compute the first frame
        pipe = st["pipeline"]
        style = _style_atoms_mod()
        pipe.modifiers.append(style)
        _clear_scene()
        pipe.add_to_scene()
        vp = _make_viewport(projection)
        rndr = _make_renderer(renderer)
        last_err = None
        try:
            for ext in (".mp4", ".gif"):
                path = tempfile.mktemp(suffix=ext)
                try:
                    try:
                        vp.render_anim(filename=path, size=(width, height), fps=fps, range=(start, end), renderer=rndr, background=_DARK_BG)
                    except TypeError:
                        vp.render_anim(filename=path, size=(width, height), fps=fps, range=(start, end), renderer=rndr)
                    if os.path.exists(path) and os.path.getsize(path) > 0:
                        return {"path": path, "format": ext.lstrip("."), "start": start, "end": end,
                                "n_frames": end - start + 1, "fps": fps}
                except Exception as e:  # try the next container format
                    last_err = e
            raise ToolError(f"animation render failed (mp4 and gif): {last_err!r}")
        finally:
            try:
                pipe.remove_from_scene()
            except Exception:
                pass
            try:
                pipe.modifiers.remove(style)
            except Exception:
                pass

    return ENGINE.call(_anim, timeout=600)
