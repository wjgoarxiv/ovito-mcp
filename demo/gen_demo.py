"""Generate the demo frames from the REAL OVITO engine (same code paths the MCP tools use).

Two 24-frame orthographic OSPRay turntables of examples/sII_222_S2.gro, on a dark scene:
  struct/  — photorealistic CPK water molecules (the "OVITO renders it" scene)
  cages/   — cage WIREFRAME: each cage's member-O vertices AND its H-bond edges share one cage-type
             colour (5^12 cyan, 5^12 6^4 red), width-matched — the "cages identified" scene.
Plus data.json (cage counts / structure / confidence / F4-F3).

Edit OUT, run with the ovito venv, then copy struct/ cages/ data.json into demo/remotion/public/
and render the GIF (see demo/README.md).
"""

import json
import math
import os
import sys

import numpy as np
from ovito.data import Bonds, DataCollection, Particles, SimulationCell
from ovito.io import import_file
from ovito.modifiers import PythonScriptModifier
from ovito.pipeline import Pipeline, StaticSource
from ovito.vis import OSPRayRenderer, Viewport

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
from ovito_mcp.analysis.cage import classify_grade, identify_cages  # noqa: E402
from ovito_mcp.analysis.hbond import build_hbond_network  # noqa: E402
from ovito_mcp.analysis.order_params import calculate_f3, calculate_f4  # noqa: E402
from ovito_mcp.extract import extract_hydrate_inputs  # noqa: E402

GRO = os.path.join(REPO, "examples", "sII_222_S2.gro")
OUT = os.path.join(REPO, "demo", "assets_frames")  # local scratch; not committed
SIZE, N, BG = (512, 384), 24, (0.059, 0.09, 0.145)


def hexf(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


TC = {"5^12": hexf("06b6d4"), "5^12 6^2": hexf("8b5cf6"), "5^12 6^4": hexf("ef4444"), "5^12 6^8": hexf("3b82f6")}
FALL = hexf("9ca3af")


def cam(i):
    a = 2 * math.pi * i / N
    return (math.sin(a), math.cos(a), -0.35)


def ospray():
    r = OSPRayRenderer()
    r.denoising_enabled = True
    r.ambient_light_enabled = True
    r.ambient_brightness = 0.92
    r.direct_light_enabled = True
    r.direct_light_intensity = 1.12
    r.material_shininess = 15.0
    r.material_specular_brightness = 0.08
    return r


def spin(pipe, subdir):
    os.makedirs(os.path.join(OUT, subdir), exist_ok=True)
    pipe.add_to_scene()
    vp = Viewport(type=Viewport.Type.Ortho)
    for i in range(N):
        vp.camera_dir = cam(i)
        vp.zoom_all()
        vp.render_image(size=SIZE, filename=os.path.join(OUT, subdir, f"f{i:03d}.png"), frame=0, renderer=ospray(), background=BG)
    pipe.remove_from_scene()


def main():
    os.makedirs(OUT, exist_ok=True)
    data0 = import_file(GRO).compute()
    waters, _g, cell = extract_hydrate_inputs(data0, "A")
    cages = identify_cages(waters, cell, 0.36, 35.0)
    grade = classify_grade(cages["counts"])
    json.dump({"n_atoms": int(data0.particles.count), "n_waters": len(waters), "counts": cages["counts"],
               "structure": grade["structure"], "confidence": grade["confidence"],
               "F4": round(float(calculate_f4(waters, cell, 0.35)[0]), 3),
               "F3": round(float(calculate_f3(waters, cell, 0.35)), 4)},
              open(os.path.join(OUT, "data.json"), "w"), indent=1)

    # struct: photoreal CPK
    p = import_file(GRO)

    def cpk(fr, d):
        tp = d.particles_.particle_types_
        for t in list(tp.types):
            mt = tp.make_mutable(t)
            if mt.name == "O":
                mt.radius = 0.6
                mt.color = (0.85, 0.16, 0.13)
            elif mt.name == "H":
                mt.radius = 0.30
                mt.color = (0.93, 0.93, 0.96)

    p.modifiers.append(PythonScriptModifier(function=cpk))
    spin(p, "struct")

    # cages: colour-matched wireframe (vertices + H-bond edges per cage type)
    adj = build_hbond_network(waters, cell, 0.36, 35.0)
    pos, col, rad, topo, bcol = [], [], [], [], []
    for c in cages["cages"]:
        color = TC.get(c["type"], FALL)
        vs, vset, loc = c["vertices"], set(c["vertices"]), {}
        for v in vs:
            loc[v] = len(pos)
            pos.append(np.asarray(waters[v][0]) * 10.0)
            col.append(color)
            rad.append(0.34)
        for v in vs:
            for w in adj[v]:
                if w > v and w in vset:
                    topo.append([loc[v], loc[w]])
                    bcol.append(color)
    parts = Particles()
    parts.create_property("Position", data=np.asarray(pos))
    parts.create_property("Color", data=np.asarray(col))
    parts.create_property("Radius", data=np.asarray(rad))
    b = Bonds()
    b.create_property("Topology", data=np.asarray(topo, dtype=int))
    b.create_property("Color", data=np.asarray(bcol))
    parts.bonds = b
    b.vis.enabled = True
    b.vis.width = 0.16
    b.vis.use_particle_colors = False
    dc = DataCollection()
    dc.objects.append(parts)
    co = SimulationCell(pbc=(True, True, True))
    co[...] = np.asarray(data0.cell[...])
    co.vis.enabled = True
    co.vis.line_width = 0.6
    co.vis.rendering_color = (1.0, 0.85, 0.0)
    dc.objects.append(co)
    spin(Pipeline(source=StaticSource(data=dc)), "cages")
    print(f"done -> {OUT} (struct + cages, {N} frames each)")


if __name__ == "__main__":
    main()
