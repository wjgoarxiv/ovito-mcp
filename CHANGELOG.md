# Changelog

## [0.2.0] — unreleased

Batch feature release. 28 tests green; v0.1.0 goldens intact (sII 128×5¹²+64×5¹²6⁴→sII, F4=0.9649,
H-bond mean coord 4.0). 23 MCP tools total.

### Added
- **GRADE confidence** — `classify_grade()`; `classify_structure` tool now returns a confidence score.
- **Per-atom F3/F4** — `calculate_f3/f4_per_atom`; `render_snapshot(color_by='F4'|'F3')` colors each
  water by its order parameter; `order_parameters_map` summary tool.
- **HTR primitive-ring mode** — `identify_cages(method='trace'|'htr')` (chordless post-filter).
- **`render_cages`** — cage-overlay render.
- **Merged guest-source occupancy** — `load_guests` + `merge_guest_source` so `cage_occupancy` can
  combine waters and guests from separate files.
- **Companion Claude skill** — `skill/SKILL.md`.
- **HTTP transport** — `OVITO_MCP_TRANSPORT=http` (stdio remains default).
- **Voronoi / Wigner-Seitz / animation** — `voronoi_analysis`, `wigner_seitz`, `render_animation`.
- **Demo** — `assets/demo.gif` (Remotion, 16:9) showing a real run; source under `demo/`.

### Changed
- **Rendering overhaul.** All render tools now default to the **OSPRay** photorealistic renderer
  (ambient occlusion + denoising + soft specular) and an **orthographic** projection on a dark scene
  with CPK atoms; `renderer` (`ospray`/`tachyon`/`opengl`) and `projection` (`ortho`/`perspective`)
  are selectable. OSPRay verified working headless on the arm64 wheel.
- **`render_cages` redesigned** to the ClavisCage aesthetic: each cage a colour-coded **wireframe
  polyhedron** — member-O vertices AND the H-bond edges between them share one cage-type colour
  (5¹² cyan, 5¹²6⁴ red, …), width-matched (`line_width`), inside a yellow simulation box.
- Demo GIF regenerated at **16:9** (1280×720) with a side-by-side info+render layout, using OSPRay frames.
- Lifespan keeps the OVITO worker thread alive for the process lifetime (OVITO's Qt core cannot be
  re-imported on a second thread; stop+restart segfaults). Enables multiple in-process sessions.

## [0.1.0] — unreleased

First working release: headless in-process OVITO MCP server (v0.1.0 cutline = P0–P3 + hydrate suite).

### Added
- **MCP server** on FastMCP (stdio), with a single OVITO worker-thread engine (`OVITOEngine`) and
  in-memory LRU sessions.
- **stdio guard** — redirects fd 1 → devnull before `import ovito` so the C++/Qt core cannot corrupt
  JSON-RPC (verified by `tests/test_stdio_purity.py`).
- **IO tools:** `create_session`, `get_trajectory_info`, `load_trajectory`, `export_data`,
  `list_sessions`, `close_session`.
- **Native-analysis tools:** `compute_rdf`, `coordination_analysis`, `structure_identification`
  (CNA/PTM/IdentifyDiamond), `cluster_analysis`, `select_expression`.
- **Rendering:** `render_snapshot` — headless Tachyon PNG returned inline.
- **Hydrate suite** (reused, parity-tested ClavisCage analysis layer via the extraction seam):
  `order_parameters` (F3/F4), `hbond_network`, `identify_cages`, `classify_structure`,
  `cage_occupancy`.
- **Tests:** reused parity (8), full-structure goldens sI/sII (3), MCP end-to-end (1), stdio purity (1).
- Branded README + cover, docs (plan, verified findings, porting spec, golden references, tools).

### Notes
- The `analysis/` hydrate layer is copied from the sibling `pymol-mcp` (keep the two in sync).
- `cage_occupancy` through OVITO requires waters+guests in one topology (or a merged source — a v0.2.0
  item for separate `.gro` guest files).

### Roadmap
- **v0.2.0:** GRADE confidence, per-atom F3/F4 coloring, HTR primitive-ring mode, cage-overlay renders,
  merged guest-source occupancy.
- **v0.3.0:** companion Claude skill, HTTP transport, Voronoi/Wigner-Seitz/animation tools.
