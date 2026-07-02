# ovito-mcp Tool Reference (v0.1.0)

All tools take a `session_id` (from `create_session`) unless noted. Results are summaries / tables /
counts / inline images — never raw per-atom arrays. Lengths in native tools use the data's unit;
hydrate tools work in nm internally (the seam converts Å→nm; declare `length_unit` at session open).

## Session / IO
| Tool | Args | Returns |
|---|---|---|
| `create_session` | `path`, `length_unit="A"` | `session_id`, `n_frames`, `n_atoms`, `particle_types`, `cell`, `length_unit` |
| `get_trajectory_info` | `session_id` | frames, atoms, types, cell, pbc |
| `load_trajectory` | `session_id`, `traj_path` | attaches xtc/trr/dump; updated `n_frames` |
| `export_data` | `session_id`, `out_path`, `fmt="xyz"`, `frame=0` | written path |
| `list_sessions` | — | open session ids |
| `close_session` | `session_id` | `closed: bool` |

## Native analysis
| Tool | Key args | Returns |
|---|---|---|
| `compute_rdf` | `cutoff=5.0`, `bins=200`, `frame=0` | `r[]`, `g_r[]` table |
| `coordination_analysis` | `cutoff=3.5`, `frame=0` | mean/min/max/std coordination |
| `structure_identification` | `method=cna\|ptm\|diamond`, `frame=0` | per-structure counts + fractions |
| `cluster_analysis` | `cutoff=3.5`, `frame=0` | `n_clusters`, largest sizes |
| `select_expression` | `expression`, `frame=0` | `n_selected` / `n_atoms` |

## Rendering
Defaults: **`renderer='ospray'`** (photorealistic: AO + denoising; also `tachyon`/`opengl`),
**`projection='ortho'`** (also `perspective`), dark background, CPK atoms.
| Tool | Key args | Returns |
|---|---|---|
| `render_snapshot` | `frame=0`, `width=800`, `height=600`, `color_by=None`, `projection='ortho'`, `renderer='ospray'` | inline PNG |
| `render_cages` | `frame=0`, `method='trace'\|'htr'`, `renderer='ospray'`, `projection='ortho'`, `line_width=0.16` | inline PNG — cages as colour-coded wireframe polyhedra: member-O vertices + H-bond edges share the cage-type colour (5¹² cyan, 5¹²6⁴ red), inside a yellow box |
| `render_animation` | `start`, `end`, `fps=10`, `renderer='tachyon'`, `projection='ortho'` | absolute path to MP4 (GIF fallback) |

## Hydrate suite
| Tool | Key args | Returns |
|---|---|---|
| `order_parameters` | `frame=0`, `oo_cutoff_nm=0.35` | `F4`, `F3`, `hydrate_like`, `n_pairs`, `n_waters` |
| `hbond_network` | `frame=0`, `rcut_nm=0.36`, `angle_deg=35` | `n_hbonds`, `mean/max_coordination` |
| `identify_cages` | `frame=0`, `rcut_nm=0.36`, `angle_deg=35` | `cage_counts` (5¹²/5¹²6²/5¹²6⁴/…), `structure` |
| `classify_structure` | `frame=0`, … | `structure` (sI/sII/sH/mixed/unknown), `cage_counts` |
| `cage_occupancy` | `frame=0`, … | `total_cages`, `occupied`, `overall_occupancy`, `by_type` |

## Environment variables
| Var | Purpose |
|---|---|
| `OVITO_DATA_ROOT` | if set, confines all file paths to this directory (allowlist) |
| `OVITO_MCP_MAX_SESSIONS` | LRU session cap (default 8) |
| `OVITO_MCP_ALLOW_CODE_EXEC` | opt-in for a future arbitrary-code tool (off by default; no sandbox) |

## Reference values (sII test crystal, `examples/sII_222_S2.gro`)
`identify_cages` → `{5¹²: 128, 5¹²6⁴: 64}` → `sII`; `order_parameters` → F4≈0.965, F3≈0.003;
`hbond_network` → mean coordination ≈ 4.0.
